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
    recuperacion: str = Form(""),
    fecha_entrega: str = Form(""),
    total: float = Form(0),
    fecha_pago: str = Form(""),
    tipo_pago: str = Form(""),
    notas: str = Form(""),
):
    fecha_pago = (fecha_pago or "").strip()
    if not fecha_pago:
        tipo_pago = ""

    conn = get_conn()
    try:
        verificar_semana_abierta(conn, "servicios_semanas", fecha)

        if id:
            original = conn.execute("SELECT fecha FROM servicios_externos WHERE id=?", (id,)).fetchone()
            if original:
                verificar_semana_abierta(conn, "servicios_semanas", original["fecha"])

            conn.execute(
                """UPDATE servicios_externos
                   SET concepto=?, fecha=?, cliente=?, mascota=?, recuperacion=?,
                       fecha_entrega=?, total=?, fecha_pago=?, tipo_pago=?, notas=?,
                       actualizado_en=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (concepto, fecha, cliente, mascota, recuperacion, fecha_entrega, total, fecha_pago, tipo_pago, notas, id),
            )
        else:
            cur = conn.execute(
                """INSERT INTO servicios_externos
                   (concepto, fecha, cliente, mascota, recuperacion, fecha_entrega, total, fecha_pago, tipo_pago, notas)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (concepto, fecha, cliente, mascota, recuperacion, fecha_entrega, total, fecha_pago, tipo_pago, notas),
            )
            id = cur.lastrowid  # type: ignore
        conn.commit()
    finally:
        conn.close()

    return {"ok": True, "id": id}


@router.post("/marcar-pagado")
def marcar_pagado(id: int = Form(...), fecha_pago: str = Form(...), tipo_pago: str = Form(...)):
    conn = get_conn()
    try:
        row = conn.execute("SELECT fecha FROM servicios_externos WHERE id=?", (id,)).fetchone()
        if not row:
            raise HTTPException(404, "Registro no encontrado")
        verificar_semana_abierta(conn, "servicios_semanas", row["fecha"])
        conn.execute(
            "UPDATE servicios_externos SET fecha_pago=?, tipo_pago=?, actualizado_en=CURRENT_TIMESTAMP WHERE id=?",
            (fecha_pago, tipo_pago, id),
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