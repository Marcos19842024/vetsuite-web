from datetime import date, datetime
from fastapi import APIRouter, Request, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse
from shared.db import get_conn
from shared.templates_shared import templates
from core.finanzas_personales.importador import importar_hoja_deudas

router = APIRouter(prefix="/finanzas_personales", tags=["finanzas personales"])

@router.get("", response_class=HTMLResponse)
async def vista_finanzas_personales(request: Request):
    with get_conn() as conn:
        cfg = conn.execute("SELECT * FROM fp_config WHERE id = 1").fetchone()
        cuentas = conn.execute("""
            SELECT * FROM fp_cuentas 
            ORDER BY CASE estado WHEN 'activa' THEN 1 WHEN 'congelada' THEN 2 ELSE 3 END,
                     saldo_pendiente DESC
        """).fetchall()
        
        hoy = date.today().isoformat()
        proximas_cuotas = conn.execute("""
            SELECT q.*, c.nombre AS cuenta_nombre
            FROM fp_cuotas q
            JOIN fp_cuentas c ON c.id = q.cuenta_id
            WHERE q.pagado = 0 AND c.estado = 'activa'
            ORDER BY q.fecha_programada ASC
            LIMIT 120
        """).fetchall()

    total_activa = sum(c["saldo_pendiente"] for c in cuentas if c["estado"] == "activa")
    total_congelada = sum(c["saldo_pendiente"] for c in cuentas if c["estado"] == "congelada")
    total_tarjetas = sum(c["saldo_pendiente"] for c in cuentas if c["estado"] == "activa" and c["categoria"] == "tarjeta")
    total_extras = sum(c["saldo_pendiente"] for c in cuentas if c["estado"] == "activa" and c["categoria"] == "extra")

    # Agrupar calendario por viernes
    semanas_map = {}
    for q in proximas_cuotas:
        f = q["fecha_programada"]
        semanas_map.setdefault(f, {"fecha": f, "total": 0.0, "items": []})
        semanas_map[f]["total"] += q["monto"]
        semanas_map[f]["items"].append(dict(q))

    semanas = list(semanas_map.values())[:12]

    return templates.TemplateResponse("finanzas_personales.html", {
        "request": request,
        "activo": "finanzas_personales",
        "cfg": dict(cfg),
        "cuentas": [dict(c) for c in cuentas],
        "semanas": semanas,
        "resumen": {
            "total_activa": total_activa,
            "total_congelada": total_congelada,
            "total_tarjetas": total_tarjetas,
            "total_extras": total_extras,
        },
        "hoy": hoy
    })

@router.post("/cuentas")
async def guardar_cuenta(request: Request):
    data = await request.json()
    cuenta_id = data.get("id")
    nombre = (data.get("nombre") or "").strip()
    if not nombre:
        return JSONResponse({"ok": False, "error": "El nombre de la cuenta es obligatorio"}, status_code=400)

    campos = (
        nombre,
        data.get("categoria", "prestamo"),
        float(data.get("saldo_pendiente") or 0),
        float(data.get("cuota_referencia") or 0),
        data.get("frecuencia", "semanal"),
        data.get("dia_corte") or None,
        data.get("dia_vencimiento") or None,
        data.get("fecha_limite") or None,
        data.get("estado", "activa"),
        (data.get("notas") or "").strip(),
    )

    with get_conn() as conn:
        if cuenta_id:
            conn.execute("""
                UPDATE fp_cuentas
                SET nombre=?, categoria=?, saldo_pendiente=?, cuota_referencia=?,
                    frecuencia=?, dia_corte=?, dia_vencimiento=?, fecha_limite=?, estado=?, notas=?
                WHERE id=?
            """, (*campos, cuenta_id))
        else:
            conn.execute("""
                INSERT INTO fp_cuentas (
                    nombre, categoria, saldo_inicial, saldo_pendiente, cuota_referencia,
                    frecuencia, dia_corte, dia_vencimiento, fecha_limite, estado, notas
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (campos[0], campos[1], campos[2], *campos[2:]))
        conn.commit()
    return {"ok": True}

@router.post("/cuotas/{cuota_id}/toggle")
async def toggle_cuota(cuota_id: int, request: Request):
    with get_conn() as conn:
        cuota = conn.execute("SELECT * FROM fp_cuotas WHERE id = ?", (cuota_id,)).fetchone()
        if not cuota:
            return JSONResponse({"ok": False, "error": "Cuota no encontrada"}, status_code=404)

        nuevo_estado = 0 if cuota["pagado"] else 1
        fecha_pago = date.today().isoformat() if nuevo_estado == 1 else None
        delta = -cuota["monto"] if nuevo_estado == 1 else cuota["monto"]

        conn.execute("UPDATE fp_cuotas SET pagado = ?, fecha_pago = ? WHERE id = ?", (nuevo_estado, fecha_pago, cuota_id))
        conn.execute("""
            UPDATE fp_cuentas 
            SET saldo_pendiente = MAX(0, ROUND(saldo_pendiente + ?, 2))
            WHERE id = ?
        """, (delta, cuota["cuenta_id"]))
        conn.commit()
    return {"ok": True, "pagado": nuevo_estado}

@router.post("/abono")
async def registrar_abono_directo(request: Request):
    data = await request.json()
    cuenta_id = int(data.get("cuenta_id"))
    monto = float(data.get("monto") or 0)
    cuotas_cubiertas = int(data.get("cuotas_cubiertas") or 0)

    if monto <= 0:
        return JSONResponse({"ok": False, "error": "Monto inválido"}, status_code=400)

    with get_conn() as conn:
        conn.execute("""
            UPDATE fp_cuentas
            SET saldo_pendiente = MAX(0, ROUND(saldo_pendiente - ?, 2)),
                estado = CASE WHEN ROUND(saldo_pendiente - ?, 2) <= 0 THEN 'liquidada' ELSE estado END
            WHERE id = ?
        """, (monto, monto, cuenta_id))

        if cuotas_cubiertas > 0:
            pendientes = conn.execute("""
                SELECT id FROM fp_cuotas 
                WHERE cuenta_id = ? AND pagado = 0 
                ORDER BY fecha_programada ASC LIMIT ?
            """, (cuenta_id, cuotas_cubiertas)).fetchall()
            hoy = date.today().isoformat()
            for p in pendientes:
                conn.execute("UPDATE fp_cuotas SET pagado = 1, fecha_pago = ? WHERE id = ?", (hoy, p["id"]))
        conn.commit()
    return {"ok": True}

@router.post("/importar")
async def api_importar_fp(request: Request, archivo: UploadFile = File(...)):
    try:
        contenido = await archivo.read()
        res = importar_hoja_deudas(contenido, archivo.filename or "deudas.xlsx")
        return res
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)

@router.post("/config")
async def api_guardar_config_fp(request: Request):
    data = await request.json()
    presupuesto = float(data.get("presupuesto_semanal") or 2205.0)
    bono = float(data.get("bono_mensual") or 1500.0)
    semana_bono = int(data.get("semana_bono") or 1)
    with get_conn() as conn:
        conn.execute("""
            UPDATE fp_config
            SET presupuesto_semanal = ?, bono_mensual = ?, semana_bono = ?
            WHERE id = 1
        """, (presupuesto, bono, semana_bono))
        conn.commit()
    return {"ok": True}