# core/rh/db_rh.py
"""Consultas y consolidación de Recursos Humanos 100% en SQLite (vetsuite.db)."""
from __future__ import annotations
from datetime import date, timedelta
from shared.db import get_conn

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
            "puesto": e.get("puesto") or "",
            "area": e.get("area") or "",
            "estatus": estatus,
            "celdas": celdas,
        })

    return {
        "empleados": empleados,
        "resumen_horas": resumen_horas,
        "movimientos_horas": movimientos,
        "documentos": documentos,
        "dias_semana": dias_semana,
        "festivos_dias": sorted(festivos_dias),
        "filas_roles": filas_roles,
    }