# core/rh/db_rh.py
"""Consultas y consolidación de Recursos Humanos 100% en SQLite (vetsuite.db)."""
from __future__ import annotations
from datetime import date, timedelta
from shared.db import get_conn

import json
from shared.rutas import RH_CONFIG

DEFAULT_RH_CONFIG = {
    "puestos": {
        "Baalak Central": ["Recepción", "Pensión", "MVZ. En turno"],
        "Baalak Prado": ["MVZ. En turno", "Recepción"],
        "Eventos": ["Stand Principal", "Atención / Ventas", "Apoyo Médico"],
    },
    "mostrar_eventos": False,
}

def cargar_config_rh() -> dict:
    if RH_CONFIG.exists():
        try:
            data = json.loads(RH_CONFIG.read_text(encoding="utf-8"))
            puestos = DEFAULT_RH_CONFIG["puestos"].copy()
            puestos.update(data.get("puestos") or {})
            return {
                "puestos": puestos,
                "mostrar_eventos": bool(data.get("mostrar_eventos", False)),
            }
        except Exception:
            pass
    guardar_config_rh(DEFAULT_RH_CONFIG)
    return DEFAULT_RH_CONFIG

def guardar_config_rh(cfg: dict) -> None:
    RH_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    RH_CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

def _signo_movimiento(tipo: str) -> int:
    t = (tipo or "").strip().lower()
    if any(k in t for k in ("canje", "descuento", "pago", "resta", "salida", "uso", "tomada", "-")):
        return -1
    return 1

def obtener_datos_rh_local(anio: int, semana: int) -> dict:
    conn = get_conn()
    try:
        empleados = [
            dict(r) for r in conn.execute(
                "SELECT * FROM rh_empleados ORDER BY nombre_completo COLLATE NOCASE ASC"
            ).fetchall()
        ]
        mapa_emp = {e["id"]: e for e in empleados}

        movimientos_raw = [
            dict(r) for r in conn.execute(
                "SELECT * FROM rh_banco_horas ORDER BY fecha DESC, id DESC"
            ).fetchall()
        ]

        docs_raw = [
            dict(r) for r in conn.execute(
                "SELECT * FROM rh_documentos ORDER BY fecha_emision DESC, id DESC"
            ).fetchall()
        ]

        lunes = date.fromisocalendar(anio, semana, 1)
        dias_semana = [(lunes + timedelta(days=i)).isoformat() for i in range(7)]

        roles_raw = [
            dict(r) for r in conn.execute(
                "SELECT * FROM rh_roles WHERE fecha >= ? AND fecha <= ?",
                (dias_semana[0], dias_semana[6]),
            ).fetchall()
        ]

        vac_raw = [
            dict(r) for r in conn.execute(
                "SELECT * FROM rh_vacaciones ORDER BY fecha_inicio DESC, id DESC"
            ).fetchall()
        ]
    finally:
        conn.close()

    # 1. Consolidar saldos por empleado
    saldos_emp: dict[int, dict] = {}
    for e in empleados:
        saldos_emp[e["id"]] = {
            "empleado_id": e["id"],
            "numero_empleado": e.get("numero_empleado") or "",
            "nombre": e.get("nombre_completo") or "Sin nombre",
            "puesto": e.get("puesto") or "",
            "area": e.get("area") or "",
            "estatus": e.get("estatus") or "ACTIVO",
            "acumuladas": 0.0,
            "canjeadas": 0.0,
            "saldo": 0.0,
        }

    movimientos = []
    for m in movimientos_raw:
        eid = m.get("empleado_id")
        emp = mapa_emp.get(eid, {})
        horas = float(m.get("horas") or 0)
        tipo = m.get("tipo") or ""
        signo = _signo_movimiento(tipo)

        if eid in saldos_emp:
            if signo > 0:
                saldos_emp[eid]["acumuladas"] = round(saldos_emp[eid]["acumuladas"] + horas, 2)
            else:
                saldos_emp[eid]["canjeadas"] = round(saldos_emp[eid]["canjeadas"] + horas, 2)
            saldos_emp[eid]["saldo"] = round(saldos_emp[eid]["acumuladas"] - saldos_emp[eid]["canjeadas"], 2)

        movimientos.append({
            "id": m["id"],
            "empleado_id": eid,
            "numero_empleado": emp.get("numero_empleado") or "",
            "empleado_nombre": emp.get("nombre_completo") or "Empleado",
            "area": emp.get("area") or "",
            "fecha": m.get("fecha") or "",
            "tipo": tipo,
            "signo": signo,
            "horas": round(horas, 2),
            "motivo": m.get("motivo") or "",
        })

    resumen_horas = sorted(saldos_emp.values(), key=lambda x: x["nombre"].lower())

    # 2. Consolidar documentos (todos en SQLite local)
    documentos = []
    for d in docs_raw:
        eid = d.get("empleado_id")
        emp = mapa_emp.get(eid, {})
        ruta_loc = (d.get("ruta_local") or "").strip()
        url_ver = d.get("url_archivo") or (f"/uploads/ver/{ruta_loc}" if ruta_loc else "")
        documentos.append({
            "id": d["id"],
            "empleado_id": eid,
            "numero_empleado": emp.get("numero_empleado") or "",
            "empleado_nombre": emp.get("nombre_completo") or "Comunicado General",
            "puesto": emp.get("puesto") or "",
            "area": emp.get("area") or "",
            "tipo_documento": d.get("tipo_documento") or "Documento",
            "fecha_emision": (d.get("fecha_emision") or "")[:10],
            "motivo_resumen": d.get("motivo_resumen") or "",
            "esta_firmado": bool(d.get("firmado")),
            "url_ver": url_ver,
        })

    # 3. Consolidar matriz semanal de roles
    grid_roles: dict[tuple[int, str], dict] = {}
    festivos_dias: set[str] = set()
    for r in roles_raw:
        eid = r.get("empleado_id")
        f = (r.get("fecha") or "")[:10]
        if r.get("es_festivo"):
            festivos_dias.add(f)
        if eid and f:
            grid_roles[(eid, f)] = {
                "turno": r.get("turno") or "",
                "es_festivo": bool(r.get("es_festivo")),
            }

    filas_roles = []
    for e in empleados:
        estatus = (e.get("estatus") or "ACTIVO").strip().upper()
        tiene_turno = any((e["id"], f) in grid_roles for f in dias_semana)
        if estatus == "BAJA" and not tiene_turno:
            continue
        celdas = [
            {
                "fecha": f,
                "turno": grid_roles.get((e["id"], f), {}).get("turno", ""),
                "es_festivo": grid_roles.get((e["id"], f), {}).get("es_festivo", f in festivos_dias),
            }
            for f in dias_semana
        ]
        filas_roles.append({
            "empleado_id": e["id"],
            "numero_empleado": e.get("numero_empleado") or "",
            "nombre": e.get("nombre_completo") or "",
            "nombre_corto": (e.get("nombre_corto") or "").strip(),
            "puesto": e.get("puesto") or "",
            "area": e.get("area") or "",
            "estatus": estatus,
            "celdas": celdas,
        })

    # 4. Consolidar Vacaciones por empleado
    vac_emp: dict[int, dict] = {}
    for e in empleados:
        anios_ant, dias_ley = _dias_vacaciones_lft(e.get("fecha_ingreso") or "")
        vac_emp[e["id"]] = {
            "empleado_id": e["id"],
            "numero_empleado": e.get("numero_empleado") or "",
            "nombre": e.get("nombre_completo") or "",
            "puesto": e.get("puesto") or "",
            "area": e.get("area") or "",
            "fecha_ingreso": (e.get("fecha_ingreso") or "")[:10],
            "estatus": e.get("estatus") or "ACTIVO",
            "anios_antiguedad": anios_ant,
            "dias_correspondientes": float(dias_ley),
            "dias_tomados": 0.0,
            "dias_restantes": float(dias_ley),
        }

    movimientos_vac = []
    for v in vac_raw:
        eid = v.get("empleado_id")
        emp = mapa_emp.get(eid, {})
        dias = float(v.get("dias") or 0)
        tipo = (v.get("tipo") or "Vacaciones Tomadas").strip()

        if eid in vac_emp:
            tipo_low = tipo.lower()
            if "saldo inicial" in tipo_low:
                vac_emp[eid]["dias_correspondientes"] = round(dias, 2)
            elif "ajuste" in tipo_low or "adicional" in tipo_low:
                vac_emp[eid]["dias_correspondientes"] = round(vac_emp[eid]["dias_correspondientes"] + dias, 2)
            else:
                vac_emp[eid]["dias_tomados"] = round(vac_emp[eid]["dias_tomados"] + dias, 2)
            vac_emp[eid]["dias_restantes"] = round(
                vac_emp[eid]["dias_correspondientes"] - vac_emp[eid]["dias_tomados"], 2
            )

        movimientos_vac.append({
            "id": v["id"],
            "empleado_id": eid,
            "empleado_nombre": emp.get("nombre_completo") or "Empleado",
            "area": emp.get("area") or "",
            "fecha_inicio": (v.get("fecha_inicio") or "")[:10],
            "fecha_fin": (v.get("fecha_fin") or "")[:10],
            "dias": round(dias, 2),
            "tipo": tipo,
            "notas": v.get("notas") or "",
        })

    resumen_vacaciones = sorted(vac_emp.values(), key=lambda x: x["nombre"].lower())

    return {
        "empleados": empleados,
        "resumen_horas": resumen_horas,
        "movimientos_horas": movimientos,
        "documentos": documentos,
        "dias_semana": dias_semana,
        "festivos_dias": sorted(festivos_dias),
        "filas_roles": filas_roles,
        "resumen_vacaciones": resumen_vacaciones,
        "movimientos_vacaciones": movimientos_vac,
        "config_rh": cargar_config_rh()
    }

def _dias_vacaciones_lft(fecha_ingreso_str: str, ref: date | None = None) -> tuple[int, int]:
    """Devuelve (años_antiguedad, dias_correspondientes_lft) según la Ley Federal del Trabajo vigente."""
    if not fecha_ingreso_str:
        return 0, 0
    try:
        ingreso = date.fromisoformat(str(fecha_ingreso_str)[:10])
    except ValueError:
        return 0, 0
    hoy = ref or date.today()
    anios = hoy.year - ingreso.year - ((hoy.month, hoy.day) < (ingreso.month, ingreso.day))
    if anios < 1:
        return 0, 0
    if anios == 1:
        return 1, 12
    if anios == 2:
        return 2, 14
    if anios == 3:
        return 3, 16
    if anios == 4:
        return 4, 18
    if anios == 5:
        return 5, 20
    # De 6 a 10 años: 22 días; aumenta 2 días por cada 5 años adicionales
    bloque = (anios - 6) // 5
    return anios, 22 + (bloque * 2)