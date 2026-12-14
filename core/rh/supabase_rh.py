# core/rh/supabase_rh.py
"""Consultas y consolidación de datos de Recursos Humanos desde Supabase."""
from __future__ import annotations
from datetime import date, timedelta
from shared.supabase_client import get_supabase


def _signo_movimiento(tipo: str) -> int:
    """Devuelve -1 si el movimiento descuenta/canjea horas, +1 si acumula."""
    t = (tipo or "").strip().lower()
    if any(k in t for k in ("canje", "descuento", "pago", "resta", "salida", "uso", "tomada")):
        return -1
    return 1


async def obtener_datos_rh(anio: int, semana: int) -> dict:
    sb = await get_supabase()

    res_emp = await sb.table("empleados").select("*").order("nombre_completo").execute()
    empleados = res_emp.data or []
    mapa_emp = {e["id"]: e for e in empleados} # type: ignore

    res_bh = await sb.table("banco_horas").select("*").order("fecha", desc=True).execute()
    movimientos_raw = res_bh.data or []

    res_docs = await sb.table("historial_documentos").select("*").order("fecha_emision", desc=True).execute()
    docs_raw = res_docs.data or []

    # Rango lunes..domingo de la semana ISO solicitada
    lunes = date.fromisocalendar(anio, semana, 1)
    dias_semana = [(lunes + timedelta(days=i)).isoformat() for i in range(7)]

    res_roles = (
        await sb.table("roles_y_festivos")
        .select("*")
        .gte("fecha", dias_semana[0])
        .lte("fecha", dias_semana[6])
        .execute()
    )
    roles_raw = res_roles.data or []

    # --- 1. Consolidar Banco de Horas por empleado ---
    saldos_emp: dict[str, dict] = {}
    for e in empleados:
        saldos_emp[e["id"]] = { # type: ignore
            "empleado_id": e["id"], # type: ignore
            "numero_empleado": e.get("numero_empleado") or "", # type: ignore
            "nombre": e.get("nombre_completo") or "Sin nombre", # type: ignore
            "puesto": e.get("puesto") or "", # type: ignore
            "area": e.get("area") or "", # type: ignore
            "estatus": e.get("estatus") or "Activo", # type: ignore
            "acumuladas": 0.0,
            "canjeadas": 0.0,
            "saldo": 0.0,
        }

    movimientos = []
    for m in movimientos_raw:
        eid = m.get("empleado_id") # type: ignore
        emp = mapa_emp.get(eid, {})
        horas = float(m.get("horas") or 0) # type: ignore
        tipo = m.get("tipo") or "" # type: ignore
        signo = _signo_movimiento(tipo) # type: ignore

        if eid in saldos_emp:
            if signo > 0:
                saldos_emp[eid]["acumuladas"] = round(saldos_emp[eid]["acumuladas"] + horas, 2) # type: ignore
            else:
                saldos_emp[eid]["canjeadas"] = round(saldos_emp[eid]["canjeadas"] + horas, 2) # type: ignore
            saldos_emp[eid]["saldo"] = round(saldos_emp[eid]["acumuladas"] - saldos_emp[eid]["canjeadas"], 2) # type: ignore

        movimientos.append({
            "id": m.get("id"), # type: ignore
            "empleado_id": eid,
            "numero_empleado": emp.get("numero_empleado") or "", # type: ignore
            "empleado_nombre": emp.get("nombre_completo") or "Empleado no vinculado", # type: ignore
            "area": emp.get("area") or "", # type: ignore
            "fecha": m.get("fecha") or "", # type: ignore
            "tipo": tipo,
            "signo": signo,
            "horas": round(horas, 2),
            "motivo": m.get("motivo") or "", # type: ignore
        })

    resumen_horas = sorted(saldos_emp.values(), key=lambda x: x["nombre"])

    # --- 2. Consolidar Documentos / Actas / Comunicados ---
    documentos = []
    for d in docs_raw:
        eid = d.get("empleado_id") # type: ignore
        emp = mapa_emp.get(eid, {})
        fecha_raw = str(d.get("fecha_emision") or "") # type: ignore
        ruta_loc = (d.get("ruta_local") or "").strip() # type: ignore
        url_sb = (d.get("url_supabase_storage") or "").strip() # type: ignore
        esta_firmado = bool(url_sb)

        if url_sb.startswith("http") or url_sb.startswith("/"):
            url_ver = url_sb
        elif ruta_loc and not ruta_loc.startswith("/"):
            url_ver = f"/uploads/ver/{ruta_loc}"
        else:
            url_ver = ""

        documentos.append({
            "id": d.get("id"), # type: ignore
            "empleado_id": eid,
            "numero_empleado": emp.get("numero_empleado") or "", # type: ignore
            "empleado_nombre": emp.get("nombre_completo") or "Comunicado General", # type: ignore
            "puesto": emp.get("puesto") or "", # type: ignore
            "area": emp.get("area") or "", # type: ignore
            "tipo_documento": d.get("tipo_documento") or "Documento", # type: ignore
            "fecha_emision": fecha_raw[:10],
            "motivo_resumen": d.get("motivo_resumen") or "", # type: ignore
            "esta_firmado": esta_firmado,
            "url_ver": url_ver,
        })

    # --- 3. Consolidar Matriz Semanal de Roles y Festivos ---
    grid_roles: dict[tuple[str, str], dict] = {}
    festivos_dias: set[str] = set()
    for r in roles_raw:
        eid = r.get("empleado_id") # type: ignore
        f = str(r.get("fecha") or "")[:10] # type: ignore
        if r.get("es_festivo"): # type: ignore
            festivos_dias.add(f)
        if eid and f:
            grid_roles[(eid, f)] = { # type: ignore
                "turno": r.get("turno") or "", # type: ignore
                "es_festivo": bool(r.get("es_festivo")), # type: ignore
            }

    filas_roles = []
    for e in empleados:
        estatus = (e.get("estatus") or "Activo").strip().lower() # type: ignore
        # Mostramos activos o quienes tengan turno asignado esta semana
        tiene_turno = any((e["id"], f) in grid_roles for f in dias_semana) # type: ignore
        if estatus == "baja" and not tiene_turno:
            continue
        celdas = []
        for f in dias_semana:
            info = grid_roles.get((e["id"], f), {"turno": "", "es_festivo": f in festivos_dias}) # type: ignore
            celdas.append({"fecha": f, "turno": info["turno"], "es_festivo": info["es_festivo"]})
        filas_roles.append({
            "empleado_id": e["id"], # type: ignore
            "numero_empleado": e.get("numero_empleado") or "", # type: ignore
            "nombre": e.get("nombre_completo") or "", # type: ignore
            "puesto": e.get("puesto") or "", # type: ignore
            "area": e.get("area") or "", # type: ignore
            "estatus": e.get("estatus") or "Activo", # type: ignore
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