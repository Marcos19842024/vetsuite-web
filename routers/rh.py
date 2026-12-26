# -*- coding: utf-8 -*-
"""Router del módulo Recursos Humanos (100% SQLite local en vetsuite.db)."""
from __future__ import annotations
import datetime
import re
import unicodedata
from pathlib import Path
import os
from pathlib import Path
from google import genai
from google.genai import types

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

from core.rh.db_rh import obtener_datos_rh_local, cargar_config_rh, guardar_config_rh, obtener_datos_rh_local

from core.rh.pdf_informativo import PLANTILLAS_TEXTO, generar_pdf_borrador_rh, generar_pdf_reporte_rh
from shared.db import get_conn
from shared.fechas import rango_semana_legible, semana_actual
from shared.rutas import RH_DIR, RH_DOCS_DIR, UPLOADS_DIR
from shared.templates_shared import templates
router = APIRouter(prefix="/rh", tags=["recursos humanos"])

TIPOS_GENERALES = {"Comunicado General", "Circular", "Aviso", "Lineamiento"}

def _obtener_gemini_key() -> str:
    clave = os.getenv("GEMINI_API_KEY", "").strip()
    if clave:
        return clave
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if env_file.exists():
        for linea in env_file.read_text(encoding="utf-8").splitlines():
            linea = linea.strip()
            if linea.startswith("GEMINI_API_KEY="):
                return linea.split("=", 1)[1].strip().strip('"').strip("'")
    return ""

@router.post("/redactar-ia")
async def redactar_documento_ia(request: Request):
    data = await request.json()
    accion = (data.get("accion") or "redactar").strip()
    tipo_documento = (data.get("tipo_documento") or "Documento").strip()
    colaborador = (data.get("colaborador") or "el personal").strip()
    notas = (data.get("notas") or "").strip()
    texto_actual = (data.get("texto_actual") or "").strip()

    api_key = _obtener_gemini_key()
    if not api_key:
        raise HTTPException(
            500,
            "No se encontró GEMINI_API_KEY en el archivo .env de vetsuite_web.",
        )

    prompt_sistema = (
        "Eres el responsable de Recursos Humanos de una clínica veterinaria en San Francisco de Campeche, México "
        "(Clínica Veterinaria Baalak / Prado). Redactas y editas documentos laborales internos conforme a la "
        "Ley Federal del Trabajo vigente en México.\n\n"
        "Reglas estrictas:\n"
        "1. Devuelve ÚNICAMENTE el texto limpio del cuerpo del documento (sin saludos conversacionales, sin 'Aquí tienes...', "
        "sin bloques ``` ni asteriscos **).\n"
        "2. No incluyas encabezado de clínica ni bloques de firmas al final (el PDF ya los genera solo)."
    )

    if accion == "formal":
        if not texto_actual:
            raise HTTPException(400, "No hay texto en el documento para hacer más formal.")
        prompt_usuario = (
            f"Reescribe el siguiente {tipo_documento} dirigido a {colaborador} elevando su tono a un lenguaje "
            f"jurídico-laboral más formal y sólido conforme a la Ley Federal del Trabajo de México, conservando "
            f"todos los hechos y acuerdos:\n\n{texto_actual}"
        )
    elif accion == "breve":
        if not texto_actual:
            raise HTTPException(400, "No hay texto en el documento para resumir.")
        prompt_usuario = (
            f"Haz más breve, directo y conciso el siguiente {tipo_documento} dirigido a {colaborador}, "
            f"sin perder la formalidad ni omitir hechos, fechas o acuerdos clave:\n\n{texto_actual}"
        )
    elif accion == "ortografia":
        if not texto_actual:
            raise HTTPException(400, "No hay texto en el documento para revisar.")
        prompt_usuario = (
            f"Corrige únicamente la ortografía, puntuación, acentos y sintaxis del siguiente {tipo_documento}, "
            f"manteniendo su estructura y sentido original:\n\n{texto_actual}"
        )
    else:
        if not notas:
            raise HTTPException(400, "Escribe primero los hechos o puntos clave que quieres comunicar.")
        prompt_usuario = (
            f"Tipo de formato: {tipo_documento}\n"
            f"Dirigido a: {colaborador}\n"
            f"Redacta el cuerpo formal completo integrando estos hechos, fechas y acuerdos:\n{notas}"
        )

    try:
        client = genai.Client(api_key=api_key)
        resp = await client.aio.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt_usuario,
            config=types.GenerateContentConfig(
                system_instruction=prompt_sistema,
                temperature=0.3,
            ),
        )
        texto_generado = (resp.text or "").strip()
        if not texto_generado:
            raise HTTPException(500, "La IA devolvió una respuesta vacía.")
        return JSONResponse({"ok": True, "texto": texto_generado})
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Error Gemini: {e}")

def _limpiar_nombre_rh(texto: str) -> str:
    s = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-zA-Z0-9_-]", "_", s).strip("_") or "ARCHIVO"

def _carpeta_destino_rh(empleado: dict | None, tipo_documento: str) -> Path:
    if empleado is None or tipo_documento in TIPOS_GENERALES:
        RH_DOCS_DIR.mkdir(parents=True, exist_ok=True)
        return RH_DOCS_DIR
    num = _limpiar_nombre_rh(empleado.get("numero_empleado") or "SIN_ID")
    nom = _limpiar_nombre_rh(empleado.get("nombre_completo") or "EMPLEADO")
    carpeta = RH_DIR / f"{num}_{nom}"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta

@router.get("", response_class=HTMLResponse)
def index(request: Request, anio: int | None = None, semana: int | None = None):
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

def _asegurar_col_cuerpo(conn):
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(rh_documentos)").fetchall()]
    if "cuerpo_texto" not in cols:
        conn.execute("ALTER TABLE rh_documentos ADD COLUMN cuerpo_texto TEXT DEFAULT ''")
        conn.commit()

@router.get("/datos")
def datos_rh(anio: int | None = None, semana: int | None = None):
    if anio is None or semana is None:
        anio, semana = semana_actual()
    data = obtener_datos_rh_local(anio, semana)

    conn = get_conn()
    try:
        _asegurar_col_cuerpo(conn)
        filas_db = {
            r["id"]: dict(r)
            for r in conn.execute("SELECT id, cuerpo_texto, ruta_local, url_archivo FROM rh_documentos").fetchall()
        }
        for d in data.get("documentos", []):
            reg = filas_db.get(d["id"], {})
            d["cuerpo_texto"] = reg.get("cuerpo_texto") or ""

            ruta_loc = (reg.get("ruta_local") or "").replace("\\", "/").strip().lstrip("/")
            if ruta_loc.startswith("uploads/"):
                ruta_loc = ruta_loc[8:]

            if ruta_loc and (UPLOADS_DIR / ruta_loc).exists():
                d["url_ver"] = f"/uploads/ver/{ruta_loc}"
            else:
                url_raw = (d.get("url_ver") or reg.get("url_archivo") or "").replace("\\", "/").strip()
                if url_raw and not url_raw.startswith("/"):
                    url_raw = f"/{url_raw}"
                d["url_ver"] = url_raw
    finally:
        conn.close()

    data["ok"] = True
    data["anio"] = anio
    data["semana"] = semana
    data["rango_legible"] = rango_semana_legible(anio, semana)
    return JSONResponse(data, headers={"Cache-Control": "no-store"})

@router.post("/generar-documento")
def generar_documento_rh(
    doc_id: int = Form(0),
    tipo_documento: str = Form(...),
    modo_destino: str = Form("individual"),
    empleado_id: str = Form(""),
    alcance_comunicado: str = Form("TODO EL PERSONAL COLABORADOR"),
    destinatarios_ids: str = Form(""),
    cuerpo: str = Form(...),
):
    cuerpo_limpio = cuerpo.strip()
    if not cuerpo_limpio:
        raise HTTPException(400, "El contenido del documento no puede estar vacío.")

    conn = get_conn()
    try:
        _asegurar_col_cuerpo(conn)
        activos = [
            dict(r) for r in conn.execute(
                "SELECT * FROM rh_empleados WHERE UPPER(estatus) != 'BAJA' ORDER BY nombre_completo"
            ).fetchall()
        ]

        es_general = (modo_destino in ("general", "area")) or (tipo_documento in TIPOS_GENERALES and not empleado_id.strip())
        empleado = None
        lista_firmas = activos

        if modo_destino == "area":
            ids_sel = {int(x) for x in destinatarios_ids.split(",") if x.strip().isdigit()}
            if not ids_sel:
                raise HTTPException(400, "Selecciona al menos un colaborador para el documento por área.")
            lista_firmas = [e for e in activos if int(e["id"]) in ids_sel]
        elif not es_general:
            if not empleado_id.strip():
                raise HTTPException(400, "Selecciona un colaborador.")
            row = conn.execute("SELECT * FROM rh_empleados WHERE id=?", (int(empleado_id),)).fetchone()
            if not row:
                raise HTTPException(404, "Colaborador no encontrado.")
            empleado = dict(row)

        carpeta = _carpeta_destino_rh(empleado, tipo_documento)
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        nombre_pdf = f"BORRADOR_{_limpiar_nombre_rh(tipo_documento)}_{timestamp}.pdf"
        ruta_abs = carpeta / nombre_pdf

        generar_pdf_borrador_rh(
            ruta_destino=ruta_abs,
            empleado=empleado,
            tipo_documento=tipo_documento.strip(),
            cuerpo_texto=cuerpo_limpio,
            empleados_activos=lista_firmas,
            alcance_comunicado=alcance_comunicado,
        )

        ruta_rel = ruta_abs.relative_to(UPLOADS_DIR).as_posix()
        url_ver = f"/uploads/ver/{ruta_rel}"
        resumen = cuerpo_limpio[:140] + ("..." if len(cuerpo_limpio) > 140 else "")

        if doc_id and doc_id > 0:
            viejo = conn.execute("SELECT ruta_local FROM rh_documentos WHERE id=?", (doc_id,)).fetchone()
            if viejo and viejo["ruta_local"]:
                archivo_viejo = (UPLOADS_DIR / viejo["ruta_local"]).resolve()
                if str(archivo_viejo).startswith(str(RH_DIR.resolve())) and archivo_viejo.exists():
                    archivo_viejo.unlink(missing_ok=True)

            conn.execute(
                """UPDATE rh_documentos
                   SET empleado_id=?, tipo_documento=?, motivo_resumen=?, cuerpo_texto=?, ruta_local=?, url_archivo=?, firmado=0
                   WHERE id=?""",
                (None if es_general else empleado["id"], tipo_documento.strip(), resumen, cuerpo_limpio, ruta_rel, url_ver, doc_id), # type: ignore
            )
        else:
            conn.execute(
                """INSERT INTO rh_documentos
                   (empleado_id, tipo_documento, fecha_emision, motivo_resumen, cuerpo_texto, ruta_local, url_archivo, firmado)
                   VALUES (?,?,?,?,?,?,?,0)""",
                (
                    None if es_general else empleado["id"], # type: ignore
                    tipo_documento.strip(),
                    datetime.date.today().isoformat(),
                    resumen,
                    cuerpo_limpio,
                    ruta_rel,
                    url_ver,
                ),
            )
        conn.commit()
    finally:
        conn.close()

    return JSONResponse({"ok": True, "archivo": nombre_pdf, "url": url_ver})

@router.get("/pdf")
def ver_pdf_reporte_rh(vista: str = "horas", anio: int | None = None, semana: int | None = None, corte_hasta: str = ""):
    if anio is None or semana is None:
        anio, semana = semana_actual()
    data = obtener_datos_rh_local(anio, semana)
    data["anio"] = anio
    data["semana"] = semana
    data["rango_legible"] = rango_semana_legible(anio, semana)
    data["corte_hasta"] = corte_hasta.strip()[:10]

    buf = generar_pdf_reporte_rh(vista, data)
    if vista == "roles":
        nombre = f"RH_Roles_W{semana:02d}_{anio}.pdf"
    elif vista == "vacaciones":
        nombre = f"RH_Vacaciones_{corte_hasta or anio}.pdf"
    else:
        nombre = f"RH_Horas_Extras_{corte_hasta or anio}.pdf"

    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{nombre}"', "Cache-Control": "no-store"},
    )

@router.post("/empleados")
def guardar_empleado_rh(
    emp_id: int = Form(0),
    numero_empleado: str = Form(""),
    nombre_completo: str = Form(...),
    nombre_corto: str = Form(""),
    puesto: str = Form(""),
    area: str = Form(""),
    fecha_ingreso: str = Form(""),
    estatus: str = Form("ACTIVO"),
):
    nombre = nombre_completo.strip()
    if not nombre:
        raise HTTPException(400, "El nombre del colaborador es obligatorio.")
    corto = nombre_corto.strip()
    conn = get_conn()
    try:
        if emp_id and emp_id > 0:
            conn.execute(
                """UPDATE rh_empleados
                   SET numero_empleado=?, nombre_completo=?, nombre_corto=?, puesto=?, area=?, fecha_ingreso=?, estatus=?
                   WHERE id=?""",
                (numero_empleado.strip(), nombre, corto, puesto.strip(), area.strip(), fecha_ingreso.strip(), estatus.strip().upper(), emp_id),
            )
        else:
            conn.execute(
                """INSERT INTO rh_empleados (numero_empleado, nombre_completo, nombre_corto, puesto, area, fecha_ingreso, estatus)
                   VALUES (?,?,?,?,?,?,?)""",
                (numero_empleado.strip(), nombre, corto, puesto.strip(), area.strip(), fecha_ingreso.strip(), estatus.strip().upper()),
            )
        conn.commit()
    finally:
        conn.close()
    return JSONResponse({"ok": True})

@router.delete("/empleados/{emp_id}")
def eliminar_empleado_rh(emp_id: int):
    conn = get_conn()
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("DELETE FROM rh_empleados WHERE id=?", (emp_id,))
        conn.commit()
    finally:
        conn.close()
    return JSONResponse({"ok": True})

@router.post("/banco-horas")
def guardar_movimiento_horas(
    mov_id: int = Form(0),
    empleado_id: int = Form(...),
    fecha: str = Form(...),
    tipo: str = Form(...),
    horas: str = Form(...),
    motivo: str = Form(""),
):
    try:
        hrs_val = float(str(horas).replace(",", "").strip())
    except ValueError:
        hrs_val = 0.0
    if hrs_val <= 0:
        raise HTTPException(400, "La cantidad de horas debe ser mayor a 0.")

    conn = get_conn()
    try:
        if mov_id and mov_id > 0:
            conn.execute(
                "UPDATE rh_banco_horas SET empleado_id=?, fecha=?, tipo=?, horas=?, motivo=? WHERE id=?",
                (empleado_id, fecha.strip()[:10], tipo.strip(), round(hrs_val, 6), motivo.strip(), mov_id),
            )
        else:
            conn.execute(
                "INSERT INTO rh_banco_horas (empleado_id, fecha, tipo, horas, motivo) VALUES (?,?,?,?,?)",
                (empleado_id, fecha.strip()[:10], tipo.strip(), round(hrs_val, 6), motivo.strip()),
            )
        conn.commit()
    finally:
        conn.close()
    return JSONResponse({"ok": True})

@router.delete("/banco-horas/{mov_id}")
def eliminar_movimiento_horas(mov_id: int):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM rh_banco_horas WHERE id=?", (mov_id,))
        conn.commit()
    finally:
        conn.close()
    return JSONResponse({"ok": True})

@router.post("/subir-firmado")
async def subir_firmado_rh(
    doc_id: int = Form(...),
    archivo_firmado: UploadFile = File(...),
):
    if not archivo_firmado or not archivo_firmado.filename:
        raise HTTPException(400, "Debes seleccionar el archivo escaneado firmado.")

    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM rh_documentos WHERE id=?", (doc_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Documento no encontrado.")
        doc_reg = dict(row)
        tipo_doc = doc_reg["tipo_documento"]
        ruta_vieja = doc_reg.get("ruta_local") or ""

        empleado = None
        if doc_reg.get("empleado_id"):
            emp_row = conn.execute("SELECT * FROM rh_empleados WHERE id=?", (doc_reg["empleado_id"],)).fetchone()
            if emp_row:
                empleado = dict(emp_row)

        carpeta = _carpeta_destino_rh(empleado, tipo_doc)
        ext = Path(archivo_firmado.filename).suffix.lower() or ".pdf"
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        nombre_final = f"{_limpiar_nombre_rh(tipo_doc)}_FIRMADO_{timestamp}{ext}"
        ruta_abs_final = carpeta / nombre_final

        contenido = await archivo_firmado.read()
        ruta_abs_final.write_bytes(contenido)
        ruta_rel_final = ruta_abs_final.relative_to(UPLOADS_DIR).as_posix()
        url_final = f"/uploads/ver/{ruta_rel_final}"

        conn.execute(
            "UPDATE rh_documentos SET ruta_local=?, url_archivo=?, firmado=1 WHERE id=?",
            (ruta_rel_final, url_final, doc_id),
        )
        conn.commit()

        if ruta_vieja:
            cand = UPLOADS_DIR / ruta_vieja
            if cand.exists() and cand.is_file() and cand.resolve() != ruta_abs_final.resolve():
                cand.unlink(missing_ok=True)
    finally:
        conn.close()

    return JSONResponse({"ok": True, "url": url_final})

@router.delete("/documentos/{doc_id}")
def eliminar_documento_rh(doc_id: int):
    conn = get_conn()
    try:
        row = conn.execute("SELECT ruta_local FROM rh_documentos WHERE id=?", (doc_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Documento no encontrado")

        ruta_rel = (row["ruta_local"] or "").strip()
        if ruta_rel:
            archivo = (UPLOADS_DIR / ruta_rel).resolve()
            if str(archivo).startswith(str(RH_DIR.resolve())) and archivo.exists() and archivo.is_file():
                archivo.unlink(missing_ok=True)

        conn.execute("DELETE FROM rh_documentos WHERE id=?", (doc_id,))
        conn.commit()
    finally:
        conn.close()
    return JSONResponse({"ok": True})

@router.post("/roles/guardar")
def guardar_turno_rh(
    clave_puesto: str = Form(...),
    fecha: str = Form(...),
    emp_m: str = Form(""),
    horario_m: str = Form(""),
    emp_v: str = Form(""),
    horario_v: str = Form(""),
    es_festivo: int = Form(0),
):
    f_iso = fecha.strip()[:10]
    fest_val = 1 if es_festivo else 0
    prefijo_base = f"{clave_puesto}::".lower()
    h_m = horario_m.strip() or "08:00-16:00"
    h_v = horario_v.strip() or "14:00-22:00"

    conn = get_conn()
    try:
        # Limpiar cualquier turno previo de este puesto en esta fecha (conservando otros puestos si el empleado cubre dos)
        filas = conn.execute("SELECT id, turno FROM rh_roles WHERE fecha=?", (f_iso,)).fetchall()
        for r in filas:
            partes = [p.strip() for p in (r["turno"] or "").split("|") if p.strip()]
            restantes = [p for p in partes if not p.lower().startswith(prefijo_base) and p.lower() != clave_puesto.lower()]
            if not restantes:
                conn.execute("DELETE FROM rh_roles WHERE id=?", (r["id"],))
            elif len(restantes) != len(partes):
                conn.execute("UPDATE rh_roles SET turno=? WHERE id=?", (" | ".join(restantes), r["id"]))

        if emp_m.strip().isdigit():
            val_m = f"{clave_puesto}::M::{h_m}"
            conn.execute(
                """INSERT INTO rh_roles (empleado_id, fecha, turno, es_festivo)
                   VALUES (?,?,?,?)
                   ON CONFLICT(empleado_id, fecha) DO UPDATE SET
                     turno=CASE WHEN turno != '' THEN turno || ' | ' || excluded.turno ELSE excluded.turno END,
                     es_festivo=excluded.es_festivo""",
                (int(emp_m), f_iso, val_m, fest_val),
            )

        if emp_v.strip().isdigit():
            val_v = f"{clave_puesto}::V::{h_v}"
            conn.execute(
                """INSERT INTO rh_roles (empleado_id, fecha, turno, es_festivo)
                   VALUES (?,?,?,?)
                   ON CONFLICT(empleado_id, fecha) DO UPDATE SET
                     turno=CASE WHEN turno != '' THEN turno || ' | ' || excluded.turno ELSE excluded.turno END,
                     es_festivo=excluded.es_festivo""",
                (int(emp_v), f_iso, val_v, fest_val),
            )

        conn.commit()
    finally:
        conn.close()
    return JSONResponse({"ok": True})

@router.post("/vacaciones")
def guardar_vacaciones_rh(
    vac_id: int = Form(0),
    empleado_id: int = Form(...),
    fecha_inicio: str = Form(...),
    fecha_fin: str = Form(""),
    dias: str = Form("1"),
    tipo: str = Form("Vacaciones Tomadas"),
    notas: str = Form(""),
):
    try:
        dias_val = float(str(dias).replace(",", "").strip())
    except ValueError:
        dias_val = 0.0
    if dias_val == 0:
        raise HTTPException(400, "La cantidad de días debe ser distinta de 0.")

    f_ini = fecha_inicio.strip()[:10]
    f_fin = (fecha_fin or f_ini).strip()[:10]

    conn = get_conn()
    try:
        if vac_id and vac_id > 0:
            conn.execute(
                """UPDATE rh_vacaciones
                   SET empleado_id=?, fecha_inicio=?, fecha_fin=?, dias=?, tipo=?, notas=?
                   WHERE id=?""",
                (empleado_id, f_ini, f_fin, round(dias_val, 2), tipo.strip(), notas.strip(), vac_id),
            )
        else:
            conn.execute(
                """INSERT INTO rh_vacaciones (empleado_id, fecha_inicio, fecha_fin, dias, tipo, notas)
                   VALUES (?,?,?,?,?,?)""",
                (empleado_id, f_ini, f_fin, round(dias_val, 2), tipo.strip(), notas.strip()),
            )
        conn.commit()
    finally:
        conn.close()
    return JSONResponse({"ok": True})

@router.delete("/vacaciones/{vac_id}")
def eliminar_vacaciones_rh(vac_id: int):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM rh_vacaciones WHERE id=?", (vac_id,))
        conn.commit()
    finally:
        conn.close()
    return JSONResponse({"ok": True})

@router.post("/config-puestos")
async def guardar_puestos_rh(request: Request):
    payload = await request.json()
    cfg = cargar_config_rh()
    if "puestos" in payload and isinstance(payload["puestos"], dict):
        for sec in ("Baalak Central", "Baalak Prado", "Eventos"):
            if sec in payload["puestos"]:
                lista = [str(x).strip() for x in payload["puestos"][sec] if str(x).strip()]
                cfg["puestos"][sec] = lista
    if "mostrar_eventos" in payload:
        cfg["mostrar_eventos"] = bool(payload["mostrar_eventos"])
    guardar_config_rh(cfg)
    return JSONResponse({"ok": True, "config_rh": cfg})