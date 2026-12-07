# -*- coding: utf-8 -*-
"""Router del módulo Servicios Externos."""
from __future__ import annotations
from datetime import date

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import JSONResponse

from core.servicios_externos import config as cfg_mod
from shared.arbol import construir_arbol
from shared.db import get_conn
from shared.fechas import rango_semana_legible, semana_actual, semana_de_fecha
from shared.semanas import asegurar_semana, verificar_semana_abierta
from shared.templates_shared import templates

router = APIRouter(prefix="/servicios_externos", tags=["servicios externos"])


@router.get("")
def pagina(request: Request):
    return templates.TemplateResponse(
        "servicios_externos.html",
        {"request": request, "cfg": cfg_mod.cargar()},
    )


@router.get("/datos")
def datos(anio: int | None = None, semana: int | None = None):
    if not anio or not semana:
        anio, semana = semana_actual()

    conn = get_conn()
    try:
        sem = asegurar_semana(conn, "servicios_semanas", anio, semana)
        filas = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM servicios_externos WHERE fecha BETWEEN ? AND ? ORDER BY fecha ASC, id ASC",
                (sem["desde"], sem["hasta"]),
            ).fetchall()
        ]
    finally:
        conn.close()

    if sem["estado"] == "cerrada" and sem["cerrado_en"]:
        totales = {
            "pendiente": round(sem["total_pendiente"], 2),
            "pagado": round(sem["total_pagado"], 2),
            "total": round(sem["total_pagado"] + sem["total_pendiente"], 2),
            "n": sem["n_registros"],
        }
    else:
        pendiente = sum(f["total"] for f in filas if not (f["fecha_pago"] or "").strip())
        pagado = sum(f["total"] for f in filas if (f["fecha_pago"] or "").strip())
        totales = {
            "pendiente": round(pendiente, 2),
            "pagado": round(pagado, 2),
            "total": round(pendiente + pagado, 2),
            "n": len(filas),
        }

    return JSONResponse(
        {
            "filas": filas,
            "totales": totales,
            "semana": {
                "anio": anio,
                "semana": semana,
                "desde": sem["desde"],
                "hasta": sem["hasta"],
                "estado": sem["estado"],
                "rango_legible": rango_semana_legible(anio, semana),
                "cerrado_en": sem["cerrado_en"],
            },
        },
        headers={"Cache-Control": "no-store"},
    )


@router.post("/actualizar")
def actualizar(
    id: int = Form(0),
    concepto: str = Form(...),
    fecha: str = Form(...),
    cliente: str = Form(...),
    mascota: str = Form(""),
    recuperacion: str = Form("N/A"),
    fecha_entrega: str = Form(""),
    # Sección 2: Pago del cliente en clínica
    cliente_fecha_pago: str = Form(""),
    cliente_monto_pago: float = Form(0),
    cliente_tipo_pago: str = Form(""),
    remision: str = Form(""),
    factura: str = Form(""),
    medico_responsable: str = Form(""),
    # Sección 3: Datos externos (proveedor)
    total: float = Form(0),
    fecha_pago: str = Form(""),
    tipo_pago: str = Form(""),
    notas: str = Form(""),
):
    fecha_pago = (fecha_pago or "").strip()
    tipo_pago = (tipo_pago or "").strip()

    if tipo_pago.lower() == "pendiente":
        tipo_pago = ""
        fecha_pago = ""
    elif fecha_pago and not tipo_pago:
        raise HTTPException(400, "En Datos Externos: selecciona el Tipo de pago para marcar como pagado.")
    elif tipo_pago and not fecha_pago:
        raise HTTPException(400, "En Datos Externos: indica la Fecha de pago para marcar como pagado.")

    conn = get_conn()
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(servicios_externos)").fetchall()}
        for col, tipo_sql in (
            ("cliente_fecha_pago", "TEXT DEFAULT ''"),
            ("cliente_monto_pago", "REAL DEFAULT 0"),
            ("cliente_tipo_pago", "TEXT DEFAULT ''"),
            ("remision", "TEXT DEFAULT ''"),
            ("factura", "TEXT DEFAULT ''"),
            ("medico_responsable", "TEXT DEFAULT ''"),
        ):
            if col not in cols:
                conn.execute(f"ALTER TABLE servicios_externos ADD COLUMN {col} {tipo_sql}")

        verificar_semana_abierta(conn, "servicios_semanas", fecha)

        if id and id > 0:
            row_prev = conn.execute("SELECT fecha FROM servicios_externos WHERE id=?", (id,)).fetchone()
            if row_prev and row_prev["fecha"] != fecha:
                verificar_semana_abierta(conn, "servicios_semanas", row_prev["fecha"])
            conn.execute(
                """UPDATE servicios_externos
                   SET concepto=?, fecha=?, cliente=?, mascota=?,
                       recuperacion=?, fecha_entrega=?,
                       cliente_fecha_pago=?, cliente_monto_pago=?, cliente_tipo_pago=?,
                       remision=?, factura=?, medico_responsable=?,
                       total=?, fecha_pago=?, tipo_pago=?, notas=?,
                       actualizado_en=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (
                    concepto.strip(), fecha.strip(), cliente.strip(), mascota.strip(),
                    recuperacion.strip(), fecha_entrega.strip(),
                    cliente_fecha_pago.strip(), float(cliente_monto_pago or 0), cliente_tipo_pago.strip(),
                    remision.strip(), factura.strip(), medico_responsable.strip(),
                    float(total or 0), fecha_pago, tipo_pago, notas.strip(),
                    id,
                ),
            )
        else:
            conn.execute(
                """INSERT INTO servicios_externos
                   (concepto, fecha, cliente, mascota, recuperacion, fecha_entrega,
                    cliente_fecha_pago, cliente_monto_pago, cliente_tipo_pago,
                    remision, factura, medico_responsable,
                    total, fecha_pago, tipo_pago, notas)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    concepto.strip(), fecha.strip(), cliente.strip(), mascota.strip(),
                    recuperacion.strip(), fecha_entrega.strip(),
                    cliente_fecha_pago.strip(), float(cliente_monto_pago or 0), cliente_tipo_pago.strip(),
                    remision.strip(), factura.strip(), medico_responsable.strip(),
                    float(total or 0), fecha_pago, tipo_pago, notas.strip(),
                ),
            )

        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@router.post("/eliminar")
def eliminar(id: int = Form(...)):
    conn = get_conn()
    try:
        row = conn.execute("SELECT fecha FROM servicios_externos WHERE id=?", (id,)).fetchone()
        if not row:
            raise HTTPException(404, "Registro no encontrado")
        verificar_semana_abierta(conn, "servicios_semanas", row["fecha"])
        conn.execute("DELETE FROM servicios_externos WHERE id=?", (id,))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@router.post("/cerrar")
def cerrar(anio: int = Form(...), semana: int = Form(...)):
    conn = get_conn()
    try:
        sem = asegurar_semana(conn, "servicios_semanas", anio, semana)
        if sem["estado"] == "cerrada":
            raise HTTPException(409, "La semana ya está cerrada")

        filas = conn.execute(
            "SELECT total, fecha_pago FROM servicios_externos WHERE fecha BETWEEN ? AND ?",
            (sem["desde"], sem["hasta"]),
        ).fetchall()
        pendiente = sum(f["total"] for f in filas if not (f["fecha_pago"] or "").strip())
        pagado = sum(f["total"] for f in filas if (f["fecha_pago"] or "").strip())

        conn.execute(
            """UPDATE servicios_semanas
               SET estado='cerrada', cerrado_en=CURRENT_TIMESTAMP,
                   total_pendiente=?, total_pagado=?, n_registros=?
               WHERE anio=? AND semana=?""",
            (round(pendiente, 2), round(pagado, 2), len(filas), anio, semana),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "totales": {
            "pendiente": round(pendiente, 2),
            "pagado": round(pagado, 2),
            "total": round(pendiente + pagado, 2),
            "n": len(filas),
        },
    }


@router.post("/reabrir")
def reabrir(anio: int = Form(...), semana: int = Form(...)):
    conn = get_conn()
    try:
        asegurar_semana(conn, "servicios_semanas", anio, semana)
        conn.execute(
            """UPDATE servicios_semanas
               SET estado='abierta', cerrado_en=NULL,
                   total_pendiente=0, total_pagado=0, n_registros=0
               WHERE anio=? AND semana=?""",
            (anio, semana),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@router.get("/semanas")
def listar_semanas(anio: int | None = None):
    anio = anio or date.today().year
    conn = get_conn()
    try:
        filas = [
            dict(r)
            for r in conn.execute(
                "SELECT anio, semana, desde, hasta, estado, cerrado_en FROM servicios_semanas WHERE anio=? ORDER BY semana ASC",
                (anio,),
            ).fetchall()
        ]
    finally:
        conn.close()
    return JSONResponse({"anio": anio, "semanas": filas}, headers={"Cache-Control": "no-store"})


@router.get("/arbol")
def arbol():
    conn = get_conn()
    try:
        filas = conn.execute(
            "SELECT fecha, concepto, fecha_pago, total FROM servicios_externos WHERE fecha IS NOT NULL AND fecha != ''"
        ).fetchall()
    finally:
        conn.close()

    def _ruta(r):
        try:
            a, s = semana_de_fecha(r["fecha"])
            est = "pagado" if (r["fecha_pago"] or "").strip() else "pendiente"
            return [f"{a:04d}", r["fecha"][5:7], f"{s:02d}", r["concepto"] or "Sin concepto", est]
        except Exception:
            return None

    return JSONResponse(construir_arbol(filas, _ruta), headers={"Cache-Control": "no-store"})


@router.get("/config")
def get_config():
    return cfg_mod.cargar()


@router.post("/config/concepto")
def add_concepto(valor: str = Form(...)):
    return cfg_mod.agregar_concepto(valor)