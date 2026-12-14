# -*- coding: utf-8 -*-
"""Router del módulo Recursos Humanos (conectado a Supabase)."""
from __future__ import annotations
import datetime
import io
import json
import re
import unicodedata
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

from core.rh.pdf_informativo import PLANTILLAS_TEXTO, generar_pdf_borrador_rh
from core.rh.supabase_rh import obtener_datos_rh
from core.rh.pdf_informativo import PLANTILLAS_TEXTO, generar_pdf_borrador_rh, generar_pdf_reporte_rh
from shared.fechas import rango_semana_legible, semana_actual
from shared.rutas import RH_DIR, RH_DOCS_DIR, UPLOADS_DIR
from shared.supabase_client import get_supabase
from shared.templates_shared import templates

router = APIRouter(prefix="/rh", tags=["recursos humanos"])


def _limpiar_nombre_rh(texto: str) -> str:
    s = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-zA-Z0-9_-]", "_", s).strip("_") or "ARCHIVO"


def _carpeta_destino_rh(empleado: dict | None, tipo_documento: str) -> Path:
    if empleado is None or tipo_documento == "Comunicado General":
        RH_DOCS_DIR.mkdir(parents=True, exist_ok=True)
        return RH_DOCS_DIR
    num = _limpiar_nombre_rh(empleado.get("numero_empleado") or "SIN_ID")
    nom = _limpiar_nombre_rh(empleado.get("nombre_completo") or "EMPLEADO")
    carpeta = RH_DIR / f"{num}_{nom}"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def _listar_borradores_rh() -> list[dict]:
    RH_DIR.mkdir(parents=True, exist_ok=True)
    borradores = []
    for meta_file in sorted(RH_DIR.rglob("BORRADOR_*.json"), reverse=True):
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            ruta_rel = meta.get("ruta_local") or ""
            if not ruta_rel or not (UPLOADS_DIR / ruta_rel).exists():
                continue
            borradores.append({
                "id": f"local::{ruta_rel}",
                "empleado_id": meta.get("empleado_id") or None,
                "numero_empleado": meta.get("numero_empleado") or "",
                "empleado_nombre": meta.get("empleado_nombre") or "Comunicado General",
                "puesto": meta.get("puesto") or "",
                "area": meta.get("area") or "",
                "tipo_documento": meta.get("tipo_documento") or "Documento",
                "fecha_emision": meta.get("fecha_emision") or "",
                "motivo_resumen": meta.get("motivo_resumen") or "",
                "esta_firmado": False,
                "url_ver": f"/uploads/ver/{ruta_rel}",
            })
        except Exception:
            continue
    return borradores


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
            "plantillas_texto": PLANTILLAS_TEXTO,
        },
    )


@router.get("/datos")
async def datos_rh(anio: int | None = None, semana: int | None = None):
    if anio is None or semana is None:
        anio, semana = semana_actual()
    try:
        data = await obtener_datos_rh(anio, semana)
        data["documentos"] = _listar_borradores_rh() + data.get("documentos", [])
        data["ok"] = True
        data["anio"] = anio
        data["semana"] = semana
        data["rango_legible"] = rango_semana_legible(anio, semana)
        return JSONResponse(data, headers={"Cache-Control": "no-store"})
    except Exception as e:
        return JSONResponse({"ok": False, "error": f"Error conectando a Supabase: {e}"}, status_code=500)


@router.get("/pdf")
async def ver_pdf_reporte_rh(vista: str = "horas", anio: int | None = None, semana: int | None = None):
    if anio is None or semana is None:
        anio, semana = semana_actual()
    data = await obtener_datos_rh(anio, semana)
    data["anio"] = anio
    data["semana"] = semana
    data["rango_legible"] = rango_semana_legible(anio, semana)

    buf = generar_pdf_reporte_rh(vista, data)
    nombre = f"RH_Roles_W{semana:02d}_{anio}.pdf" if vista == "roles" else f"RH_Banco_Horas_{anio}.pdf"
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{nombre}"', "Cache-Control": "no-store"},
    )


@router.post("/generar-documento")
async def generar_documento_rh(
    tipo_documento: str = Form(...),
    empleado_id: str = Form(""),
    alcance_comunicado: str = Form("TODO EL PERSONAL COLABORADOR"),
    cuerpo: str = Form(...),
):
    cuerpo_limpio = cuerpo.strip()
    if not cuerpo_limpio:
        raise HTTPException(400, "El contenido del documento no puede estar vacío.")

    sb = await get_supabase()
    res_emp = await sb.table("empleados").select("*").order("nombre_completo").execute()
    empleados = res_emp.data or []
    activos = [e for e in empleados if (e.get("estatus") or "ACTIVO").upper() == "ACTIVO"] # type: ignore

    es_comunicado = (tipo_documento == "Comunicado General") or not empleado_id.strip()
    empleado = None
    if not es_comunicado:
        empleado = next((e for e in empleados if str(e["id"]) == empleado_id.strip()), None) # type: ignore
        if not empleado:
            raise HTTPException(404, "Colaborador no encontrado.")

    carpeta = _carpeta_destino_rh(empleado, tipo_documento) # type: ignore
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    nombre_pdf = f"BORRADOR_{_limpiar_nombre_rh(tipo_documento)}_{timestamp}.pdf"
    ruta_abs = carpeta / nombre_pdf

    generar_pdf_borrador_rh(
        ruta_destino=ruta_abs,
        empleado=empleado, # type: ignore
        tipo_documento=tipo_documento.strip(),
        cuerpo_texto=cuerpo_limpio,
        empleados_activos=activos, # type: ignore
        alcance_comunicado=alcance_comunicado,
    )

    ruta_rel = ruta_abs.relative_to(UPLOADS_DIR).as_posix()

    ruta_abs.with_suffix(".json").write_text(
        json.dumps(
            {
                "empleado_id": None if es_comunicado else empleado["id"], # type: ignore
                "numero_empleado": "" if es_comunicado else (empleado.get("numero_empleado") or ""), # type: ignore
                "empleado_nombre": "Comunicado General" if es_comunicado else (empleado.get("nombre_completo") or ""), # type: ignore
                "puesto": "" if es_comunicado else (empleado.get("puesto") or ""), # type: ignore
                "area": "" if es_comunicado else (empleado.get("area") or ""), # type: ignore
                "tipo_documento": tipo_documento.strip(),
                "fecha_emision": datetime.date.today().isoformat(),
                "motivo_resumen": cuerpo_limpio[:120] + ("..." if len(cuerpo_limpio) > 120 else ""),
                "ruta_local": ruta_rel,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return JSONResponse({
        "ok": True,
        "archivo": nombre_pdf,
        "url": f"/uploads/ver/{ruta_rel}",
    })


@router.post("/subir-firmado")
async def subir_firmado_rh(
    doc_id: str = Form(...),
    archivo_firmado: UploadFile = File(...),
):
    if not archivo_firmado or not archivo_firmado.filename:
        raise HTTPException(400, "Debes seleccionar el archivo escaneado firmado.")

    sb = await get_supabase()
    es_borrador_local = doc_id.startswith("local::")
    meta_local_path = None
    ruta_vieja = ""

    if es_borrador_local:
        ruta_rel_borr = doc_id.split("local::", 1)[1]
        pdf_borr_abs = (UPLOADS_DIR / ruta_rel_borr).resolve()
        if not str(pdf_borr_abs).startswith(str(RH_DIR.resolve())):
            raise HTTPException(400, "Ruta de borrador inválida.")
        meta_local_path = pdf_borr_abs.with_suffix(".json")
        if not meta_local_path.exists():
            raise HTTPException(404, "Borrador local no encontrado.")
        doc_reg = json.loads(meta_local_path.read_text(encoding="utf-8"))
        ruta_vieja = ruta_rel_borr
    else:
        res_doc = await sb.table("historial_documentos").select("*").eq("id", doc_id).execute()
        if not res_doc.data:
            raise HTTPException(404, "Documento no encontrado en Supabase.")
        doc_reg = res_doc.data[0]
        ruta_vieja = doc_reg.get("ruta_local") or "" # type: ignore

    tipo_doc = doc_reg.get("tipo_documento") or "Documento" # type: ignore
    emp_id = doc_reg.get("empleado_id") # type: ignore
    motivo_resumen = doc_reg.get("motivo_resumen") or tipo_doc # type: ignore

    empleado = None
    if emp_id:
        res_emp = await sb.table("empleados").select("*").eq("id", emp_id).execute()
        if res_emp.data:
            empleado = res_emp.data[0]

    carpeta = _carpeta_destino_rh(empleado, tipo_doc) # type: ignore
    ext = Path(archivo_firmado.filename).suffix.lower() or ".pdf"
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    nombre_final = f"{_limpiar_nombre_rh(tipo_doc)}_FIRMADO_{timestamp}{ext}" # type: ignore
    ruta_abs_final = carpeta / nombre_final

    contenido = await archivo_firmado.read()
    ruta_abs_final.write_bytes(contenido)
    ruta_rel_final = ruta_abs_final.relative_to(UPLOADS_DIR).as_posix()
    url_final = f"/uploads/ver/{ruta_rel_final}"

    subcarpeta_nube = (
        "comunicados_generales"
        if (empleado is None or tipo_doc == "Comunicado General")
        else str(empleado.get("numero_empleado") or "sin_id") # type: ignore
    )
    mime = archivo_firmado.content_type or ("application/pdf" if ext == ".pdf" else "image/jpeg")
    for bucket in ("expedientes", "documentos-rh", "documentos"):
        try:
            storage_path = f"{subcarpeta_nube}/{nombre_final}"
            await sb.storage.from_(bucket).upload(
                storage_path,
                contenido,
                {"content-type": mime, "upsert": "true"},
            )
            pub = await sb.storage.from_(bucket).get_public_url(storage_path)
            if isinstance(pub, str) and pub.startswith("http"):
                url_final = pub
            elif isinstance(pub, dict) and pub.get("publicUrl"):
                url_final = pub["publicUrl"] # type: ignore
            break
        except Exception:
            continue

    if es_borrador_local:
        await sb.table("historial_documentos").insert({
            "empleado_id": emp_id or None,
            "tipo_documento": tipo_doc,
            "motivo_resumen": motivo_resumen,
            "ruta_local": ruta_rel_final,
            "url_supabase_storage": url_final,
        }).execute()
    else:
        await sb.table("historial_documentos").update({
            "ruta_local": ruta_rel_final,
            "url_supabase_storage": url_final,
        }).eq("id", doc_id).execute()

    if ruta_vieja:
        cand = Path(ruta_vieja) if Path(ruta_vieja).is_absolute() else (UPLOADS_DIR / ruta_vieja) # type: ignore
        if cand.exists() and cand.is_file() and cand.resolve() != ruta_abs_final.resolve():
            cand.unlink(missing_ok=True)
    if meta_local_path and meta_local_path.exists():
        meta_local_path.unlink(missing_ok=True)

    return JSONResponse({"ok": True, "url": url_final})