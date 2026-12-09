# -*- coding: utf-8 -*-
"""Router del módulo Egresos."""
from __future__ import annotations
import shutil
import tempfile
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from core import sat_historial as hist
from egresos import manager as em
from egresos import sat_wrapper as sat
from egresos.excel_egresos import generar_excel_ppd, generar_excel_pue
from shared import jobs
from shared.arbol import construir_arbol
from shared.db import get_conn
from shared.fechas import MESES_CARPETA, MESES_ES, anio_mes_carpeta
from shared.rutas import EFIRMA_DIR
from shared.templates_shared import templates

router = APIRouter(prefix="/egresos", tags=["egresos"])

em.inicializar()

_jobs_sat_activos: dict[str, threading.Event] = {}
_jobs_lock = threading.Lock()
TIMEOUT_SAT_SEGUNDOS = 3600


def _listar_sucursales(conn) -> list[str]:
    return [
        r["sucursal"]
        for r in conn.execute(
            "SELECT DISTINCT sucursal FROM egresos WHERE sucursal <> '' ORDER BY sucursal"
        ).fetchall()
    ]


@router.get("", response_class=HTMLResponse)
def listar(
    request: Request,
    desde: str = "",
    hasta: str = "",
    sucursal: str = "",
    metodo: str = "",
    forma: str = "",
    resumen: str = "",
):
    sql = "SELECT * FROM egresos WHERE 1=1"
    params = []
    if desde:
        sql += " AND fecha >= ?"
        params.append(desde)
    if hasta:
        sql += " AND fecha <= ?"
        params.append(hasta)
    if sucursal:
        sql += " AND sucursal = ?"
        params.append(sucursal)
    if metodo:
        sql += " AND metodo_pago = ?"
        params.append(metodo)
    if forma:
        sql += " AND forma_pago = ?"
        params.append(forma)
    sql += " ORDER BY fecha ASC, id ASC"

    conn = get_conn()
    try:
        rows = conn.execute(sql, params).fetchall()
        sucursales = _listar_sucursales(conn)
    finally:
        conn.close()

    total = sum(r["total"] for r in rows)
    pue = [r for r in rows if (r["metodo_pago"] or "") != "PPD"]
    ppd = [r for r in rows if (r["metodo_pago"] or "") == "PPD"]

    cfg = sat.cargar_config()
    configurado = bool(
        cfg.get("rfc_receptor") and cfg.get("certificado_cer")
        and cfg.get("certificado_key") and cfg.get("password_fiel")
    )

    job_activo = None
    with _jobs_lock:
        for jid in _jobs_sat_activos:
            j = jobs.obtener_job(jid)
            if j and j.get("estado") not in ("ok", "error", "cancelado"):
                job_activo = j
                break

    return templates.TemplateResponse(
        "egresos.html",
        {
            "request": request,
            "rows": rows,
            "total": total,
            "total_pue": sum(r["total"] for r in pue),
            "total_ppd": sum(r["total"] for r in ppd),
            "n_pue": len(pue),
            "n_ppd": len(ppd),
            "sucursales": sucursales,
            "filtros": {"desde": desde, "hasta": hasta, "sucursal": sucursal, "metodo": metodo, "forma": forma},
            "resumen": resumen,
            "configurado": configurado,
            "cfg": cfg,
            "job_activo": job_activo,
            "solicitud_pendiente": sat.cargar_solicitud_activa(),
            "anio_actual": datetime.now().year,
            "mes_actual": datetime.now().month,
        },
    )


@router.post("/config")
def config_guardar(
    rfc_receptor: str = Form(""),
    password_fiel: str = Form(""),
    guardar_historial_sat: bool = Form(False),
    certificado_cer: UploadFile = File(None),
    certificado_key: UploadFile = File(None),
):
    cfg = sat.cargar_config()
    cfg["rfc_receptor"] = rfc_receptor.strip().upper()
    cfg["password_fiel"] = password_fiel.strip()
    cfg["guardar_historial_sat"] = bool(guardar_historial_sat)

    EFIRMA_DIR.mkdir(parents=True, exist_ok=True)
    if certificado_cer and certificado_cer.filename:
        ruta_cer = EFIRMA_DIR / "certificado.cer"
        with open(ruta_cer, "wb") as f:
            shutil.copyfileobj(certificado_cer.file, f)
        cfg["certificado_cer"] = str(ruta_cer)

    if certificado_key and certificado_key.filename:
        ruta_key = EFIRMA_DIR / "llave.key"
        with open(ruta_key, "wb") as f:
            shutil.copyfileobj(certificado_key.file, f)
        cfg["certificado_key"] = str(ruta_key)

    sat.guardar_config(cfg)
    return JSONResponse({"status": "ok"})


@router.post("/probar-fiel")
def probar_fiel_endpoint(
    rfc_receptor: str = Form(""),
    password_fiel: str = Form(""),
    certificado_cer: UploadFile = File(None),
    certificado_key: UploadFile = File(None),
):
    cfg = sat.cargar_config()
    cer_path = cfg.get("certificado_cer", "") or ""
    key_path = cfg.get("certificado_key", "") or ""
    EFIRMA_DIR.mkdir(parents=True, exist_ok=True)

    if certificado_cer and certificado_cer.filename:
        tmp_cer = EFIRMA_DIR / "temp_test.cer"
        with open(tmp_cer, "wb") as f:
            shutil.copyfileobj(certificado_cer.file, f)
        cer_path = str(tmp_cer)

    if certificado_key and certificado_key.filename:
        tmp_key = EFIRMA_DIR / "temp_test.key"
        with open(tmp_key, "wb") as f:
            shutil.copyfileobj(certificado_key.file, f)
        key_path = str(tmp_key)

    try:
        if not rfc_receptor.strip():
            return JSONResponse({"ok": False, "mensaje": "Falta el RFC"})
        if not cer_path or not Path(cer_path).exists():
            return JSONResponse({"ok": False, "mensaje": "Falta el archivo .cer"})
        if not key_path or not Path(key_path).exists():
            return JSONResponse({"ok": False, "mensaje": "Falta el archivo .key"})
        if not password_fiel.strip():
            return JSONResponse({"ok": False, "mensaje": "Falta la contraseña"})

        return JSONResponse(sat.probar_fiel(rfc_receptor.strip().upper(), cer_path, key_path, password_fiel.strip()))
    finally:
        if certificado_cer and certificado_cer.filename:
            Path(cer_path).unlink(missing_ok=True)
        if certificado_key and certificado_key.filename:
            Path(key_path).unlink(missing_ok=True)


def _job_solicitar_sat(job_id: str, fecha_inicio: str, fecha_fin: str, cancelar_evt: threading.Event) -> None:
    try:
        jobs.actualizar_job(job_id, estado="solicitando", progreso=5)
        jobs.agregar_mensaje(job_id, "Solicitando descarga al SAT...")

        fiel = sat.get_fiel()
        rfc, cer, key, pwd = fiel["rfc"], fiel["cer"], fiel["key"], fiel["pwd"]
        if not all([rfc, cer, key, pwd]):
            jobs.actualizar_job(job_id, estado="error", terminado=datetime.now().isoformat())
            jobs.agregar_mensaje(job_id, "Configuración de e.firma incompleta")
            return

        fi = datetime.strptime(fecha_inicio, "%Y-%m-%d")
        ff = datetime.strptime(fecha_fin, "%Y-%m-%d").replace(hour=23, minute=59, second=59)

        sat.guardar_solicitud_activa({
            "fecha_inicio": fecha_inicio,
            "fecha_fin": fecha_fin,
            "fecha_solicitud": datetime.now().isoformat(timespec="seconds"),
            "estado_solicitud": "solicitando",
        })

        resultado = sat.solicitar_descarga(rfc, cer, key, pwd, fi, ff)
        id_solicitud = resultado.get("id_solicitud", "")

        if str(resultado.get("cod_estatus", "")) == "5005" or "5005" in str(resultado.get("error", "")):
            prev = sat.cargar_solicitud_activa() or {}
            id_solicitud = prev.get("id_solicitud", "")

        if not id_solicitud:
            msg = resultado.get("error") or resultado.get("mensaje", "Sin id_solicitud")
            jobs.actualizar_job(job_id, estado="error", terminado=datetime.now().isoformat())
            jobs.agregar_mensaje(job_id, f"SAT rechazó: {msg}")
            sat.limpiar_solicitud_activa()
            return

        datos = sat.cargar_solicitud_activa() or {}
        datos.update({"id_solicitud": id_solicitud, "rfc": rfc, "estado_solicitud": "1"})
        sat.guardar_solicitud_activa(datos)

        jobs.actualizar_job(job_id, estado="verificando", progreso=15, id_solicitud=id_solicitud)
        jobs.agregar_mensaje(job_id, "Solicitud aceptada. Esperando SAT...")

        inicio = time.time()
        paquetes = []
        while True:
            if cancelar_evt.is_set():
                jobs.actualizar_job(job_id, estado="cancelado", terminado=datetime.now().isoformat())
                return
            if time.time() - inicio > TIMEOUT_SAT_SEGUNDOS:
                jobs.actualizar_job(job_id, estado="error", terminado=datetime.now().isoformat())
                jobs.agregar_mensaje(job_id, "Timeout (1 hora)")
                return

            time.sleep(30)
            res_v = sat.verificar_solicitud(rfc, cer, key, pwd, id_solicitud)
            estado_sat = str(res_v.get("estado", "?"))
            paquetes = res_v.get("paquetes", [])

            datos = sat.cargar_solicitud_activa() or {}
            datos.update({"estado_solicitud": estado_sat, "numero_cfdis": res_v.get("numero_cfdis", "0"), "paquetes": paquetes})
            sat.guardar_solicitud_activa(datos)

            jobs.actualizar_job(job_id, progreso=min(15 + int((time.time() - inicio) / 3600 * 50), 65))
            jobs.agregar_mensaje(job_id, f"SAT: estado {estado_sat} · {res_v.get('numero_cfdis', '0')} CFDIs")

            if estado_sat == "3":
                break
            if estado_sat in ("4", "5", "6"):
                jobs.actualizar_job(job_id, estado="error", terminado=datetime.now().isoformat())
                jobs.agregar_mensaje(job_id, f"Error SAT: {res_v.get('mensaje', '')}")
                sat.limpiar_solicitud_activa()
                return

        jobs.actualizar_job(job_id, estado="descargando", progreso=70)
        carpeta_tmp = em.TEMPORALES / job_id
        carpeta_tmp.mkdir(parents=True, exist_ok=True)
        sat.descargar_paquetes(rfc, cer, key, pwd, paquetes, carpeta_tmp, id_solicitud)

        jobs.actualizar_job(job_id, estado="procesando", progreso=80)
        facturas = sat.procesar_xmls(carpeta_tmp)
        res_ingesta = sat.ingestar_facturas_sat(
            facturas,
            on_log=lambda m: jobs.agregar_mensaje(job_id, m),
            mover_origen=True,
        )

        shutil.rmtree(carpeta_tmp, ignore_errors=True)
        sat.limpiar_solicitud_activa()

        jobs.actualizar_job(
            job_id, estado="ok", progreso=100,
            resultado={"resumen": res_ingesta["resumen"]},
            terminado=datetime.now().isoformat(),
        )
        jobs.agregar_mensaje(job_id, res_ingesta["resumen"])
    except Exception as e:
        jobs.actualizar_job(job_id, estado="error", terminado=datetime.now().isoformat())
        jobs.agregar_mensaje(job_id, f"Error fatal: {e}")


@router.post("/solicitar")
def solicitar(fecha_inicio: str = Form(...), fecha_fin: str = Form(...)):
    jobs.limpiar_jobs_viejos()
    job_id = jobs.crear_job()
    evt = threading.Event()
    with _jobs_lock:
        _jobs_sat_activos[job_id] = evt
    threading.Thread(
        target=_job_solicitar_sat,
        args=(job_id, fecha_inicio, fecha_fin, evt),
        daemon=True,
    ).start()
    return JSONResponse({"job_id": job_id})


@router.get("/estado-solicitud/{job_id}")
def estado_solicitud(job_id: str):
    job = jobs.obtener_job(job_id)
    if not job:
        return JSONResponse({"error": "No encontrado"}, status_code=404)
    return JSONResponse(job)


@router.post("/cancelar/{job_id}")
def cancelar_job(job_id: str):
    with _jobs_lock:
        ev = _jobs_sat_activos.get(job_id)
        if ev:
            ev.set()
    return JSONResponse({"status": "cancelado"})


@router.post("/retomar")
def retomar_solicitud():
    datos = sat.cargar_solicitud_activa()
    if not datos or not datos.get("fecha_inicio") or not datos.get("fecha_fin"):
        return JSONResponse({"error": "No hay solicitud activa válida"}, status_code=400)

    jobs.limpiar_jobs_viejos()
    job_id = jobs.crear_job()
    evt = threading.Event()
    with _jobs_lock:
        _jobs_sat_activos[job_id] = evt
    threading.Thread(
        target=_job_solicitar_sat,
        args=(job_id, datos["fecha_inicio"], datos["fecha_fin"], evt),
        daemon=True,
    ).start()
    return JSONResponse({"job_id": job_id})


@router.post("/subir")
async def subir_archivos_egresos(files: list[UploadFile] = File(...)):
    if not files:
        return RedirectResponse("/egresos?resumen=No se seleccionaron archivos", status_code=303)

    carpeta_tmp = Path(tempfile.mkdtemp(prefix="egresos_manual_"))
    guardados = 0
    try:
        for f in files:
            nombre = Path(f.filename or "").name
            if not nombre:
                continue
            if Path(nombre).suffix.lower() not in (".xml", ".pdf"):
                continue
            destino = carpeta_tmp / nombre
            with open(destino, "wb") as out:
                shutil.copyfileobj(f.file, out)
            if destino.suffix.lower() == ".xml":
                guardados += 1

        if guardados == 0:
            return RedirectResponse("/egresos?resumen=Debes seleccionar al menos un archivo .xml", status_code=303)

        facturas = sat.procesar_xmls(carpeta_tmp)
        res_ingesta = sat.ingestar_facturas_sat(facturas, mover_origen=True)
        resumen = res_ingesta.get("resumen", f"Procesados {guardados} XML(s)")
        return RedirectResponse(f"/egresos?resumen={resumen}", status_code=303)
    except Exception as e:
        return RedirectResponse(f"/egresos?resumen=Error al procesar archivos: {e}", status_code=303)
    finally:
        shutil.rmtree(carpeta_tmp, ignore_errors=True)


@router.post("/cambiar-sucursal/{uuid}")
def cambiar_sucursal(uuid: str, sucursal_nueva: str = Form(...)):
    if sucursal_nueva not in em.SUCURSALES:
        return JSONResponse({"error": "Sucursal inválida"}, status_code=400)

    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM egresos WHERE uuid = ?", (uuid,)).fetchone()
        if not row:
            return JSONResponse({"error": "Factura no encontrada"}, status_code=404)

        r = dict(row)
        suc_actual = r.get("sucursal") or "Baalak"
        if suc_actual == sucursal_nueva:
            return JSONResponse({"status": "sin_cambio"})

        anio, mes = anio_mes_carpeta(r.get("fecha"))
        metodo = r.get("metodo_pago") or "PUE"
        forma = "PPD" if metodo == "PPD" else (r.get("forma_pago") or "Efectivo")
        serie = (r.get("serie") or "").strip()
        folio = r.get("folio", "")
        nombre_xml = f"{em.nombre_base_cfdi(serie, folio)}.xml"

        xml_actual = em.carpeta_xml(anio, mes, suc_actual, metodo, forma) / nombre_xml
        if xml_actual.exists():
            ok, msg = em.mover_xml_a_sucursal(
                xml_actual, suc_actual, sucursal_nueva, metodo, forma, anio, mes, serie, folio
            )
            if not ok:
                return JSONResponse({"error": f"No se pudo mover XML: {msg}"}, status_code=500)

        conn.execute("UPDATE egresos SET sucursal = ? WHERE uuid = ?", (sucursal_nueva, uuid))
        conn.commit()
    finally:
        conn.close()

    rfc = (r.get("rfc") or "").strip().upper()
    if rfc:
        prov = sat.cargar_proveedores_sucursal()
        prov[rfc] = sucursal_nueva
        sat.guardar_proveedores_sucursal(prov)

    return JSONResponse({"status": "ok", "sucursal": sucursal_nueva})


@router.get("/arbol")
def arbol_egresos():
    conn = get_conn()
    try:
        rows = conn.execute("SELECT fecha, sucursal, metodo_pago, total FROM egresos ORDER BY fecha").fetchall()
    finally:
        conn.close()

    arbol = construir_arbol(
        rows,
        extractor_ruta=lambda r: [
            r["fecha"][:4],
            r["fecha"][5:7],
            r["sucursal"] or "_sin_sucursal",
            "PPD" if (r["metodo_pago"] or "").upper() == "PPD" else "PUE",
        ]
        if len(r["fecha"] or "") >= 7
        else None,
    )
    return JSONResponse(arbol, headers={"Cache-Control": "no-store"})


@router.get("/zip")
def zip_mensual(anio: int, mes: int, sucursal: str):
    if not (1 <= mes <= 12):
        return RedirectResponse("/egresos?resumen=Mes inválido", status_code=303)

    mes_es = MESES_ES[mes - 1]
    mes_carpeta = MESES_CARPETA[mes - 1]
    mes_str = f"{anio}-{mes:02d}"

    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM egresos WHERE fecha LIKE ? AND sucursal = ? ORDER BY fecha ASC",
            (f"{mes_str}%", sucursal),
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return RedirectResponse("/egresos?resumen=Sin facturas para descargar", status_code=303)

    registros = [dict(r) for r in rows]
    pue = [r for r in registros if (r.get("metodo_pago") or "") != "PPD"]
    ppd = [r for r in registros if (r.get("metodo_pago") or "") == "PPD"]

    tmp = tempfile.NamedTemporaryFile(prefix="egresos_", suffix=".zip", delete=False)
    tmp.close()
    prefijo = f"Contabilidad {anio}/Contabilidad {mes_es}/Egreso"

    with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED) as zf:
        for r in registros:
            metodo = r.get("metodo_pago") or "PUE"
            forma = "PPD" if metodo == "PPD" else (r.get("forma_pago") or "Efectivo")
            base = em.nombre_base_cfdi(r.get("serie", ""), r.get("folio", ""))

            for ext, fn_carpeta in ((".xml", em.carpeta_xml), (".pdf", em.carpeta_pdf)):
                archivo = fn_carpeta(anio, mes_carpeta, sucursal, metodo, forma) / f"{base}{ext}"
                if archivo.exists():
                    zf.write(archivo, f"{prefijo}/{sucursal}/{metodo}/{forma}/{base}{ext}")

        for lista, gen_fn, etiqueta in (
            (pue, generar_excel_pue, "PUE"),
            (ppd, generar_excel_ppd, "PPD"),
        ):
            if not lista:
                continue
            xlsx = tempfile.NamedTemporaryFile(prefix=f"{etiqueta.lower()}_", suffix=".xlsx", delete=False)
            xlsx.close()
            try:
                gen_fn(lista, xlsx.name, mes_es.capitalize(), anio)
                zf.write(xlsx.name, f"{prefijo}/Deposito_Egreso/RELACION FACTURAS {etiqueta} - {mes_es} {anio}.xlsx")
            finally:
                Path(xlsx.name).unlink(missing_ok=True)

    return FileResponse(tmp.name, filename=f"egresos_{anio}_{mes_es}_{sucursal.lower()}.zip", media_type="application/zip")


@router.get("/historial", response_class=HTMLResponse)
def historial(request: Request, mensaje: str = ""):
    snapshots = []
    for meta in hist.listar_snapshots():
        carpeta = Path(meta["_carpeta"])
        xmls_dir = carpeta / "xmls"
        snapshots.append({
            "carpeta": carpeta.name,
            "id_solicitud": meta.get("id_solicitud", ""),
            "fecha_inicio": meta.get("fecha_inicio", ""),
            "fecha_fin": meta.get("fecha_fin", ""),
            "estado_final": meta.get("estado_final", ""),
            "num_xmls": len(list(xmls_dir.glob("*.xml"))) if xmls_dir.exists() else 0,
        })
    return templates.TemplateResponse("egresos_historial.html", {"request": request, "snapshots": snapshots, "mensaje": mensaje})


@router.post("/historial/reprocesar/{carpeta}")
def reprocesar_historial(carpeta: str):
    xmls_dir = hist.ruta_xmls_de_snapshot(carpeta)
    if not xmls_dir:
        return RedirectResponse("/egresos/historial?mensaje=Snapshot o XMLs no encontrados", status_code=303)

    facturas = sat.procesar_xmls(xmls_dir)
    res = sat.ingestar_facturas_sat(facturas, mover_origen=False)
    return RedirectResponse(f"/egresos/historial?mensaje={res['resumen']}", status_code=303)


@router.post("/reset")
def reset_egresos():
    em.reset_archivos_egresos()
    conn = get_conn()
    try:
        n = conn.execute("SELECT COUNT(*) FROM egresos").fetchone()[0]
        conn.execute("DELETE FROM egresos")
        conn.commit()
    finally:
        conn.close()

    sat.limpiar_solicitud_activa()
    return RedirectResponse(f"/egresos?resumen=Reset: {n} registros eliminados", status_code=303)