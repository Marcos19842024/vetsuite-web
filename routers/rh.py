# -*- coding: utf-8 -*-
"""Router del módulo Recursos Humanos (conectado a Supabase)."""
from __future__ import annotations
import datetime
import io
import re
from pathlib import Path
from fastapi import APIRouter, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, FileResponse
from openpyxl import Workbook

from core.rh.supabase_rh import obtener_datos_rh
from shared.excel_styles import autoajustar_columnas, estilizar_encabezado
from shared.fechas import rango_semana_legible, semana_actual
from shared.templates_shared import templates
from core.rh.pdf_informativo import generar_pdf_informativo
from shared.rutas import RH_DOCS_DIR
from shared.supabase_client import get_supabase

router = APIRouter(prefix="/rh", tags=["recursos humanos"])

@router.get("", response_class=HTMLResponse)
async def index(request: Request, anio: int | None = None, semana: int | None = None):
    if anio is None or semana is None:
        anio, semana = semana_actual()
    return templates.TemplateResponse(
        "rh.html",
        {
            "request": request,
            "anio": anio,
            "semana": semana,
            "rango_legible": rango_semana_legible(anio, semana),
        },
    )


@router.get("/datos")
async def datos_rh(anio: int | None = None, semana: int | None = None):
    if anio is None or semana is None:
        anio, semana = semana_actual()
    try:
        data = await obtener_datos_rh(anio, semana)
        data["ok"] = True
        data["anio"] = anio
        data["semana"] = semana
        data["rango_legible"] = rango_semana_legible(anio, semana)
        return JSONResponse(data, headers={"Cache-Control": "no-store"})
    except Exception as e:
        return JSONResponse({"ok": False, "error": f"Error conectando a Supabase: {e}"}, status_code=500)


@router.get("/excel")
async def exportar_excel_rh(anio: int | None = None, semana: int | None = None):
    if anio is None or semana is None:
        anio, semana = semana_actual()
    data = await obtener_datos_rh(anio, semana)

    wb = Workbook()

    # Hoja 1: Saldos Banco de Horas
    ws1 = wb.active
    assert ws1 is not None
    ws1.title = "Saldos_Banco_Horas"
    ws1.append(["No. Empleado", "Colaborador", "Puesto", "Área", "Estatus", "Horas Acumuladas", "Horas Canjeadas", "Saldo Actual"])
    estilizar_encabezado(ws1)
    for r in data["resumen_horas"]:
        ws1.append([r["numero_empleado"], r["nombre"], r["puesto"], r["area"], r["estatus"], r["acumuladas"], r["canjeadas"], r["saldo"]])
    autoajustar_columnas(ws1)
    ws1.freeze_panes = "A2"

    # Hoja 2: Historial de Movimientos
    ws2 = wb.create_sheet("Movimientos_Horas")
    ws2.append(["Fecha", "No. Empleado", "Colaborador", "Área", "Tipo", "Horas", "Motivo"])
    estilizar_encabezado(ws2)
    for m in data["movimientos_horas"]:
        horas_signed = m["horas"] if m["signo"] > 0 else -m["horas"]
        ws2.append([m["fecha"], m["numero_empleado"], m["empleado_nombre"], m["area"], m["tipo"], horas_signed, m["motivo"]])
    autoajustar_columnas(ws2)
    ws2.freeze_panes = "A2"

    # Hoja 3: Documentos y Actas
    ws3 = wb.create_sheet("Documentos_Actas")
    ws3.append(["Fecha Emisión", "Tipo Documento", "Colaborador", "Puesto", "Área", "Resumen / Motivo", "Enlace PDF"])
    estilizar_encabezado(ws3)
    for d in data["documentos"]:
        ws3.append([d["fecha_emision"], d["tipo_documento"], d["empleado_nombre"], d["puesto"], d["area"], d["motivo_resumen"], d["url_storage"]])
    autoajustar_columnas(ws3)
    ws3.freeze_panes = "A2"

    # Hoja 4: Roles de Trabajo de la Semana
    ws4 = wb.create_sheet(f"Roles_W{semana:02d}")
    ws4.append(["No. Empleado", "Colaborador", "Área", "Puesto"] + data["dias_semana"])
    estilizar_encabezado(ws4)
    for f in data["filas_roles"]:
        ws4.append([f["numero_empleado"], f["nombre"], f["area"], f["puesto"]] + [c["turno"] for c in f["celdas"]])
    autoajustar_columnas(ws4)
    ws4.freeze_panes = "A2"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"Recursos_Humanos_{anio}_W{semana:02d}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/generar-informativo")
async def generar_informativo_endpoint(
    tipo_documento: str = Form("Comunicado"),
    titulo: str = Form(...),
    destinatario: str = Form("Todo el personal"),
    empleado_id: str = Form(""),
    fecha: str = Form(""),
    cuerpo: str = Form(...),
):
    titulo_limpio = titulo.strip()
    cuerpo_limpio = cuerpo.strip()
    if not titulo_limpio or not cuerpo_limpio:
        raise HTTPException(400, "El título y el texto del documento son obligatorios.")

    fecha_iso = (fecha or datetime.date.today().isoformat())[:10]
    slug = re.sub(r"[^\w\s\-]", "", titulo_limpio)
    slug = re.sub(r"\s+", "_", slug).strip("_")[:45] or "Documento"
    nombre_pdf = f"{fecha_iso}_{slug}.pdf"

    RH_DOCS_DIR.mkdir(parents=True, exist_ok=True)
    ruta_pdf = RH_DOCS_DIR / nombre_pdf
    contador = 1
    while ruta_pdf.exists():
        nombre_pdf = f"{fecha_iso}_{slug}_{contador}.pdf"
        ruta_pdf = RH_DOCS_DIR / nombre_pdf
        contador += 1

    generar_pdf_informativo(
        ruta_destino=ruta_pdf,
        tipo_documento=tipo_documento.strip() or "Comunicado",
        titulo=titulo_limpio,
        destinatario=destinatario.strip() or "Todo el personal",
        fecha_iso=fecha_iso,
        cuerpo=cuerpo_limpio,
    )

    ruta_rel = f"rh/documentos/{nombre_pdf}"
    url_visor = f"/uploads/ver/{ruta_rel}"

    try:
        sb = await get_supabase()
        registro = {
            "empleado_id": empleado_id.strip() or None,
            "tipo_documento": tipo_documento.strip() or "Comunicado",
            "fecha_emision": f"{fecha_iso}T12:00:00+00:00",
            "motivo_resumen": f"{titulo_limpio} — {cuerpo_limpio[:180]}",
            "ruta_local": ruta_rel,
            "url_supabase_storage": url_visor,
        }
        await sb.table("historial_documentos").insert(registro).execute()
    except Exception:
        pass

    return JSONResponse({
        "ok": True,
        "archivo": nombre_pdf,
        "url": url_visor,
    })