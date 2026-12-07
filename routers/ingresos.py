# -*- coding: utf-8 -*-
"""Router del módulo Ingresos."""
from __future__ import annotations
import json
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from ingresos import almacen
from ingresos.correo_facturas import descargar_adjuntos_gmail
from ingresos.correo_utils import agrupar_facturas_descargadas
from ingresos.excel_web import generar_excel
from ingresos.lector_facturas import (
    agregar_producto_catalogo,
    agrupar_por_categoria,
    borrar_producto_catalogo,
    cargar_catalogo,
    cargar_excepciones_manuales,
    leer_xml_factura,
    procesar_factura,
    recargar_catalogo,
)
from ingresos.zip_generador import generar_zip_mensual
from shared import jobs
from shared.arbol import construir_arbol
from shared.db import borrar_todos_ingresos, get_conn
from shared.fechas import MESES_ES, anio_mes_carpeta, normalizar_fecha_iso
from shared.json_store import leer_json
from shared.rutas import GMAIL_CONFIG
from shared.templates_shared import templates
from shared.texto import normalizar_texto

router = APIRouter(prefix="/ingresos", tags=["ingresos"])

CATEGORIAS = [
    "U", "ACCESORIOS", "MEDICAMENTOS", "HIGIENE",
    "ESTETICA", "TRANSPORTE", "PENSION", "VACUNA", "CLINICA",
]

almacen.inicializar()


def _listar_sucursales(conn) -> list[str]:
    return [
        r["sucursal"]
        for r in conn.execute(
            "SELECT DISTINCT sucursal FROM ingresos WHERE sucursal <> '' ORDER BY sucursal"
        ).fetchall()
    ]


def _contar_rechazados() -> int:
    total = 0
    for base in (almacen.RECHAZADOS, almacen.SIN_PDF, almacen.DUPLICADOS):
        if base.exists():
            for f in base.rglob("*.error.txt"):
                total += 1
            for f in base.rglob("*.xml"):
                if not f.with_suffix(".error.txt").exists():
                    total += 1
    return total


def _construir_datos_json(datos: dict, agrupado: dict, detalle: dict) -> dict:
    datos_completos = dict(datos)
    mapa = {
        ("U", "importe"): "u_importe", ("U", "iva"): "u_iva",
        ("ACCESORIOS", "importe"): "ac_importe", ("ACCESORIOS", "iva"): "ac_iva",
        ("MEDICAMENTOS", "importe"): "med_importe", ("MEDICAMENTOS", "sin_iva"): "med_sin_iva", ("MEDICAMENTOS", "iva"): "med_iva",
        ("HIGIENE", "importe"): "hig_importe", ("HIGIENE", "sin_iva"): "hig_sin_iva", ("HIGIENE", "iva"): "hig_iva",
        ("HIGIENE", "sin_ieps_6"): "hig_sin_ieps_6", ("HIGIENE", "ieps_6"): "hig_ieps_6",
        ("HIGIENE", "sin_ieps_7"): "hig_sin_ieps_7", ("HIGIENE", "ieps_7"): "hig_ieps_7",
        ("ESTETICA", "importe"): "est_importe", ("ESTETICA", "iva"): "est_iva",
        ("TRANSPORTE", "importe"): "tra_importe", ("TRANSPORTE", "iva"): "tra_iva",
        ("PENSION", "importe"): "pen_importe", ("PENSION", "iva"): "pen_iva",
        ("VACUNA", "importe"): "vac_importe",
        ("CLINICA", "importe"): "cli_importe",
    }
    for cat, vals in agrupado.items():
        for campo, valor in vals.items():
            clave = mapa.get((cat, campo))
            if clave:
                datos_completos[clave] = valor
    for campo, expr_str in detalle.items():
        datos_completos[f"{campo}__expr"] = expr_str
    pagos = datos.get("pagos", {})
    for k in ("efectivo", "tc", "td", "cheque", "transfer", "vale"):
        datos_completos[k] = pagos.get(k, 0)
    return datos_completos


def _contexto_base(request: Request, conn, **extra) -> dict:
    cfg = leer_json(GMAIL_CONFIG, {})
    sucursales = _listar_sucursales(conn)
    ctx = {
        "request": request,
        "edit": None,
        "prefill": None,
        "productos": None,
        "avisos": [],
        "no_catalogados": [],
        "remisiones_con_problema": [],
        "filtros": {"desde": "", "hasta": "", "sucursal": ""},
        "sucursales": sucursales,
        "resumen": "",
        "gmail_configurado": bool(cfg.get("usuario") and cfg.get("password_app")),
        "cfg": cfg,
        "rechazados_count": _contar_rechazados(),
        "anio_actual": datetime.now().year,
        "mes_actual": datetime.now().month,
    }
    ctx.update(extra)
    return ctx


@router.get("", response_class=HTMLResponse)
def listar(request: Request, desde: str = "", hasta: str = "", sucursal: str = "", resumen: str = ""):
    sql = "SELECT * FROM ingresos WHERE 1=1"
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
    sql += " ORDER BY fecha ASC, id ASC"

    conn = get_conn()
    try:
        rows = conn.execute(sql, params).fetchall()
        total = sum(r["total"] for r in rows)
        ctx = _contexto_base(
            request, conn,
            rows=rows,
            total=total,
            filtros={"desde": desde, "hasta": hasta, "sucursal": sucursal},
            resumen=resumen,
        )
        return templates.TemplateResponse("ingresos.html", ctx)
    finally:
        conn.close()


@router.post("/nuevo")
def crear(
    fecha: str = Form(...), folio: str = Form(""), folio_fiscal: str = Form(""),
    cliente: str = Form(""), rfc: str = Form(""), total: float = Form(0),
    sucursal: str = Form(""), notas: str = Form(""),
):
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO ingresos (fecha, folio, folio_fiscal, cliente, rfc, total, sucursal, notas, datos_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)",
            (fecha, folio, folio_fiscal, cliente, rfc, total, sucursal, notas),
        )
        conn.commit()
    finally:
        conn.close()
    return RedirectResponse("/ingresos", status_code=303)


@router.get("/editar/{id}", response_class=HTMLResponse)
def editar_form(request: Request, id: int):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM ingresos WHERE id=?", (id,)).fetchone()
        rows = conn.execute("SELECT * FROM ingresos ORDER BY fecha ASC, id ASC").fetchall()
        ctx = _contexto_base(request, conn, rows=rows, total=sum(r["total"] for r in rows), edit=row)
        return templates.TemplateResponse("ingresos.html", ctx)
    finally:
        conn.close()


@router.post("/editar/{id}")
def editar(
    id: int, fecha: str = Form(...), folio: str = Form(""), folio_fiscal: str = Form(""),
    cliente: str = Form(""), rfc: str = Form(""), total: float = Form(0),
    sucursal: str = Form(""), notas: str = Form(""),
):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM ingresos WHERE id=?", (id,)).fetchone()
        sucursal_vieja = row["sucursal"] if row else ""
        conn.execute(
            "UPDATE ingresos SET fecha=?, folio=?, folio_fiscal=?, cliente=?, rfc=?, total=?, sucursal=?, notas=? WHERE id=?",
            (fecha, folio, folio_fiscal, cliente, rfc, total, sucursal, notas, id),
        )
        conn.commit()
    finally:
        conn.close()

    if row and sucursal and sucursal != sucursal_vieja:
        anio, mes = anio_mes_carpeta(fecha)
        nombre_base = str(folio or folio_fiscal or "").strip()
        if nombre_base:
            almacen.mover_entre_sucursales(anio, mes, sucursal_vieja or almacen.SIN_SUCURSAL, sucursal, nombre_base)

    return RedirectResponse("/ingresos", status_code=303)


@router.post("/borrar/{id}")
def borrar(id: int):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM ingresos WHERE id=?", (id,))
        conn.commit()
    finally:
        conn.close()
    return RedirectResponse("/ingresos", status_code=303)


@router.post("/subir", response_class=HTMLResponse)
async def subir(request: Request, xml: UploadFile = File(...), pdf: UploadFile = File(...)):
    tmpdir = Path(tempfile.mkdtemp(prefix="vetsuite_"))
    ruta_xml = tmpdir / (xml.filename or "factura.xml")
    ruta_pdf = tmpdir / (pdf.filename or "factura.pdf")

    try:
        with open(ruta_xml, "wb") as f:
            shutil.copyfileobj(xml.file, f)
        with open(ruta_pdf, "wb") as f:
            shutil.copyfileobj(pdf.file, f)

        datos = procesar_factura(str(ruta_xml), str(ruta_pdf))
        agrupado, detalle, avisos, no_catalogados = agrupar_por_categoria(datos)
        fecha_iso = normalizar_fecha_iso(datos.get("fecha"))

        productos = [
            {
                "remision": rem,
                "nombre": p.get("nombre", ""),
                "cantidad": p.get("cantidad", 0),
                "importe": p.get("importe_pdf", 0),
                "tipo": p.get("tipo_impuesto", ""),
                "tasa": p.get("tasa_num", 0),
            }
            for rem, prods in datos.get("productos_por_remision", {}).items()
            for p in prods
        ]

        datos_completos = _construir_datos_json(datos, agrupado, detalle)
        prefill = {
            "fecha": fecha_iso,
            "folio": datos.get("no_factura", ""),
            "folio_fiscal": datos.get("folio_fiscal", ""),
            "cliente": datos.get("nombre", ""),
            "rfc": datos.get("rfc", ""),
            "total": datos.get("total", 0),
            "sucursal": almacen.serie_a_sucursal(datos.get("serie")),
            "notas": datos.get("qvet", ""),
            "datos_json": json.dumps(datos_completos, ensure_ascii=False, default=str),
        }

        conn = get_conn()
        try:
            rows = conn.execute("SELECT * FROM ingresos ORDER BY fecha ASC, id ASC").fetchall()
            ctx = _contexto_base(
                request, conn,
                rows=rows,
                total=sum(r["total"] for r in rows),
                prefill=prefill,
                productos=productos,
                avisos=avisos,
                no_catalogados=no_catalogados,
                remisiones_con_problema=datos.get("remisiones_con_problema", []),
            )
            return templates.TemplateResponse("ingresos.html", ctx)
        finally:
            conn.close()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


@router.post("/guardar-con-datos")
def guardar_con_datos(
    fecha: str = Form(...), folio: str = Form(""), folio_fiscal: str = Form(""),
    cliente: str = Form(""), rfc: str = Form(""), total: float = Form(0),
    sucursal: str = Form(""), notas: str = Form(""), datos_json: str = Form(""),
):
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO ingresos (fecha, folio, folio_fiscal, cliente, rfc, total, sucursal, notas, datos_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (fecha, folio, folio_fiscal, cliente, rfc, total, sucursal, notas, datos_json),
        )
        conn.commit()
    finally:
        conn.close()
    return RedirectResponse("/ingresos", status_code=303)


def _procesar_descarga(job_id: str, modo: str, valor_n: str, desde: str, hasta: str) -> None:
    try:
        jobs.actualizar_job(job_id, estado="corriendo", progreso=1)
        cfg = leer_json(GMAIL_CONFIG, {})
        if not (cfg.get("usuario") and cfg.get("password_app") and cfg.get("etiqueta")):
            jobs.actualizar_job(job_id, estado="error", terminado=datetime.now().isoformat())
            jobs.agregar_mensaje(job_id, "Configuración de Gmail incompleta")
            return

        solo_no_leidos = modo == "no_leidos"
        fecha_desde, fecha_hasta = None, None
        if modo == "rango":
            fecha_desde, fecha_hasta = desde or None, hasta or None
        elif modo == "ultimos":
            n = int(valor_n) if str(valor_n).isdigit() else 10
            fecha_desde = (datetime.now() - timedelta(days=n)).strftime("%Y-%m-%d")

        carpeta_tmp = almacen.TEMPORALES / job_id
        carpeta_tmp.mkdir(parents=True, exist_ok=True)

        descargados, errores, info = descargar_adjuntos_gmail(
            usuario=cfg["usuario"],
            password_app=cfg["password_app"],
            etiqueta=cfg["etiqueta"],
            filtro_remitente=cfg.get("filtro_remitente") or None,
            solo_no_leidos=solo_no_leidos,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            usar_cache=True,
            carpeta_destino=carpeta_tmp,
            callback_log=lambda m: jobs.agregar_mensaje(job_id, m),
            callback_progreso=lambda t: jobs.agregar_mensaje(job_id, t),
        )

        grupos = agrupar_facturas_descargadas(carpeta_tmp, info.get("archivos_por_correo", {}))
        jobs.actualizar_job(job_id, progreso=50)
        jobs.agregar_mensaje(job_id, f"Facturas agrupadas: {len(grupos)}")

        conn = get_conn()
        importadas = duplicadas = sin_pdf = 0
        parse_errors, todos_avisos, todos_no_cat = [], [], []
        vistos_av, vistos_nc = set(), set()
        qvet_por_archivo = info.get("qvet_por_archivo", {})

        try:
            for i, g in enumerate(grupos.values(), 1):
                jobs.actualizar_job(job_id, progreso=50 + int((i / max(len(grupos), 1)) * 45))
                xml_path, pdf_path = g.get("xml"), g.get("pdf")
                if not xml_path:
                    sin_pdf += 1
                    continue

                try:
                    datos_cab = leer_xml_factura(str(xml_path))
                except Exception:
                    datos_cab = {}

                fecha_iso = normalizar_fecha_iso(datos_cab.get("fecha"))
                anio, mes = anio_mes_carpeta(fecha_iso)

                qvet_asunto = qvet_por_archivo.get(Path(xml_path).name, "")
                serie = qvet_asunto.split("/") if "/" in qvet_asunto else (datos_cab.get("serie") or "")
                sucursal = almacen.serie_a_sucursal(serie)

                if not pdf_path:
                    sin_pdf += 1
                    almacen.mover_a_sin_pdf(xml_path, anio, mes)
                    continue

                uuid = g.get("uuid", "")
                if uuid:
                    existe = conn.execute(
                        "SELECT id, datos_json FROM ingresos WHERE folio_fiscal = ?", (uuid,)
                    ).fetchone()
                    if existe:
                        if (existe["datos_json"] or "").strip():
                            duplicadas += 1
                            almacen.mover_a_duplicado(xml_path, pdf_path, anio, mes)
                        else:
                            folio_dest = datos_cab.get("folio") or datos_cab.get("no_factura", "")
                            almacen.mover_y_renombrar(xml_path, pdf_path, anio, mes, sucursal, folio_dest)
                        continue

                try:
                    datos = procesar_factura(str(xml_path), str(pdf_path))
                    agrupado, detalle, avisos, no_cat = agrupar_por_categoria(datos)

                    for a in avisos:
                        k = (a["categoria_actual"], normalizar_texto(a["producto"]))
                        if k not in vistos_av:
                            vistos_av.add(k)
                            todos_avisos.append(a)
                    for n in no_cat:
                        k = normalizar_texto(n["producto"])
                        if k not in vistos_nc:
                            vistos_nc.add(k)
                            todos_no_cat.append(n)

                    datos_completos = _construir_datos_json(datos, agrupado, detalle)
                    conn.execute(
                        "INSERT INTO ingresos (fecha, folio, folio_fiscal, cliente, rfc, total, sucursal, notas, datos_json) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            fecha_iso, datos.get("no_factura", ""), datos.get("folio_fiscal", ""),
                            datos.get("nombre", ""), datos.get("rfc", ""), datos.get("total", 0),
                            sucursal, datos.get("qvet", ""),
                            json.dumps(datos_completos, ensure_ascii=False, default=str),
                        ),
                    )
                    almacen.mover_y_renombrar(xml_path, pdf_path, anio, mes, sucursal, datos.get("no_factura", ""))
                    importadas += 1
                except Exception as e:
                    parse_errors.append(f"{xml_path.name}: {e}")
                    almacen.mover_a_rechazado(xml_path, pdf_path, anio, mes, str(e))
                    jobs.agregar_mensaje(job_id, f"Error parseando {xml_path.name}: {e}")

            conn.commit()
        finally:
            conn.close()
            shutil.rmtree(carpeta_tmp, ignore_errors=True)

        resumen = (
            f"Importadas: {importadas} | Duplicadas: {duplicadas} | "
            f"Sin PDF: {sin_pdf} | Errores: {len(errores) + len(parse_errors)}"
        )
        jobs.actualizar_job(
            job_id,
            estado="ok",
            progreso=100,
            resultado={
                "importadas": importadas,
                "duplicadas": duplicadas,
                "sin_pdf": sin_pdf,
                "avisos": todos_avisos,
                "no_catalogados": todos_no_cat,
                "resumen": resumen,
            },
            terminado=datetime.now().isoformat(),
        )
        jobs.agregar_mensaje(job_id, resumen)
    except Exception as e:
        jobs.actualizar_job(job_id, estado="error", terminado=datetime.now().isoformat())
        jobs.agregar_mensaje(job_id, f"Error fatal: {e}")


@router.post("/descargar-gmail")
def descargar_gmail(
    background_tasks: BackgroundTasks,
    modo: str = Form("no_leidos"),
    valor_n: str = Form("10"),
    desde: str = Form(""),
    hasta: str = Form(""),
):
    jobs.limpiar_jobs_viejos()
    job_id = jobs.crear_job()
    background_tasks.add_task(_procesar_descarga, job_id, modo, valor_n, desde, hasta)
    return JSONResponse({"job_id": job_id})


@router.get("/estado-descarga/{job_id}")
def estado_descarga(job_id: str):
    job = jobs.obtener_job(job_id)
    if not job:
        return JSONResponse({"error": "Job no encontrado"}, status_code=404)
    return JSONResponse(job)


@router.post("/revisar-todo")
def revisar_todo():
    conn = get_conn()
    try:
        pendientes = conn.execute(
            "SELECT id, fecha, folio, folio_fiscal, sucursal FROM ingresos WHERE datos_json IS NULL OR datos_json = ''"
        ).fetchall()
        actualizados = sin_archivos = errores = 0

        for p in pendientes:
            anio, mes = anio_mes_carpeta(p["fecha"])
            sucursal = p["sucursal"] or almacen.SIN_SUCURSAL
            xml_p, pdf_p = almacen.buscar_archivos_factura(anio, mes, sucursal, str(p["folio"] or "").strip())
            if not xml_p and not pdf_p and p["folio_fiscal"]:
                xml_p, pdf_p = almacen.buscar_archivos_factura(anio, mes, sucursal, p["folio_fiscal"])
            if not (xml_p and pdf_p):
                sin_archivos += 1
                continue
            try:
                datos = procesar_factura(str(xml_p), str(pdf_p))
                agrupado, detalle, _, _ = agrupar_por_categoria(datos)
                datos_completos = _construir_datos_json(datos, agrupado, detalle)
                conn.execute(
                    "UPDATE ingresos SET datos_json=? WHERE id=?",
                    (json.dumps(datos_completos, ensure_ascii=False, default=str), p["id"]),
                )
                actualizados += 1
            except Exception:
                errores += 1
        conn.commit()
    finally:
        conn.close()

    return RedirectResponse(
        f"/ingresos?resumen=Revisados: {actualizados} | Sin archivos: {sin_archivos} | Errores: {errores}",
        status_code=303,
    )


@router.get("/arbol")
def arbol_ingresos():
    conn = get_conn()
    try:
        rows = conn.execute("SELECT fecha, sucursal, total FROM ingresos ORDER BY fecha").fetchall()
    finally:
        conn.close()

    arbol = construir_arbol(
        rows,
        extractor_ruta=lambda r: [r["fecha"][:4], r["fecha"][5:7], r["sucursal"] or "_sin_sucursal"]
        if len(r["fecha"] or "") >= 7 else None,
    )
    return JSONResponse(arbol, headers={"Cache-Control": "no-store"})


@router.get("/reclasificar", response_class=HTMLResponse)
def reclasificar_form(request: Request, mensaje: str = ""):
    conn = get_conn()
    try:
        rows = conn.execute("SELECT datos_json FROM ingresos WHERE datos_json IS NOT NULL").fetchall()
    finally:
        conn.close()

    exc_manuales = cargar_excepciones_manuales()
    ya_catalogados = set(exc_manuales.keys()) | set(cargar_catalogo().keys())
    no_catalogados = {}

    for r in rows:
        try:
            dj = json.loads(r["datos_json"])
        except Exception:
            continue
        for prods in dj.get("productos_por_remision", {}).values():
            for p in prods:
                nombre = (p.get("nombre") or "").strip()
                clave = normalizar_texto(nombre)
                if clave and clave not in ya_catalogados and clave not in no_catalogados:
                    no_catalogados[clave] = {"producto": nombre, "producto_norm": clave, "categoria_actual": "U"}

    return templates.TemplateResponse(
        "reclasificar.html",
        {
            "request": request,
            "pendientes": list(no_catalogados.values()),
            "catalogo": [{"producto": k, "categoria": v} for k, v in sorted(exc_manuales.items())],
            "categorias": CATEGORIAS,
            "mensaje": mensaje,
        },
    )


@router.post("/reclasificar/guardar-async")
async def reclasificar_guardar_async(request: Request):
    form = await request.form()
    productos = {k.split("_", 1)[1]: str(v) for k, v in form.items() if k.startswith("producto_")}
    categorias = {k.split("_", 1)[1]: str(v) for k, v in form.items() if k.startswith("categoria_")}

    guardados = 0
    for idx, prod in productos.items():
        clave = normalizar_texto(prod)
        cat = categorias.get(idx, "U")
        if clave and agregar_producto_catalogo(clave, cat):
            guardados += 1
    recargar_catalogo()
    return RedirectResponse(f"/ingresos/reclasificar?mensaje={guardados} productos guardados", status_code=303)


@router.get("/excel")
def excel(desde: str = "", hasta: str = "", sucursal: str = ""):
    sql = "SELECT * FROM ingresos WHERE datos_json IS NOT NULL AND datos_json <> ''"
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
    sql += " ORDER BY fecha ASC, id ASC"

    conn = get_conn()
    try:
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    registros = []
    for r in rows:
        try:
            registros.append(json.loads(r["datos_json"]))
        except Exception:
            continue

    if not registros:
        return RedirectResponse("/ingresos?resumen=No hay facturas procesadas para el rango", status_code=303)

    path = generar_excel(registros, titulo_hoja=f"{desde} a {hasta}" if desde and hasta else "Ingresos")
    return FileResponse(
        path,
        filename=f"ingresos_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@router.get("/zip")
def zip_mensual(anio: int, mes: int, sucursal: str):
    if sucursal not in almacen.SUCURSALES_VALIDAS or not (1 <= mes <= 12):
        return RedirectResponse("/ingresos?resumen=Parámetros inválidos para ZIP", status_code=303)

    mes_str = f"{anio}-{mes:02d}"
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM ingresos WHERE fecha LIKE ? AND sucursal = ? AND datos_json IS NOT NULL AND datos_json <> '' ORDER BY fecha ASC, id ASC",
            (f"{mes_str}%", sucursal),
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return RedirectResponse(f"/ingresos?resumen=No hay facturas para {sucursal} {mes_str}", status_code=303)

    registros = [json.loads(r["datos_json"]) for r in rows if r["datos_json"]]
    path = generar_zip_mensual(anio, mes, sucursal, registros)
    return FileResponse(path, filename=f"contabilidad_{anio}_{MESES_ES[mes - 1]}_{sucursal.lower()}.zip", media_type="application/zip")


@router.post("/reset")
def reset_ingresos_completo():
    stats = almacen.reset_ingresos()
    eliminados_bd = borrar_todos_ingresos()
    resumen = f"Reset completado: {eliminados_bd} registros y {stats['archivos_borrados']} archivos eliminados"
    return RedirectResponse(f"/ingresos?resumen={resumen}", status_code=303)


@router.get("/catalogo", response_class=HTMLResponse)
def ver_catalogo(request: Request, q: str = "", categoria: str = ""):
    base = cargar_catalogo()
    manuales = cargar_excepciones_manuales()
    items = {k: {"producto_norm": k, "categoria": v, "origen": "base"} for k, v in base.items()}
    for k, v in manuales.items():
        items[k] = {"producto_norm": k, "categoria": v, "origen": "manual"}

    lista = sorted(items.values(), key=lambda x: x["producto_norm"])
    conteo = {c: 0 for c in CATEGORIAS}
    for v in items.values():
        conteo[v["categoria"]] = conteo.get(v["categoria"], 0) + 1

    return templates.TemplateResponse(
        "catalogo.html",
        {
            "request": request,
            "items": lista,
            "total": len(items),
            "total_base": len(base),
            "total_manual": len(manuales),
            "filtrados": len(lista),
            "categorias": CATEGORIAS,
            "conteo": conteo,
            "q": q,
            "categoria_activa": categoria,
        },
    )


@router.post("/catalogo/actualizar")
def actualizar_categoria(producto: str = Form(...), categoria: str = Form(...)):
    if categoria not in CATEGORIAS:
        return JSONResponse({"ok": False, "error": "Categoría inválida"}, status_code=400)
    ok, msg = agregar_producto_catalogo(producto, categoria)
    if ok:
        recargar_catalogo()
    return JSONResponse({"ok": ok, "msg": msg})


@router.post("/catalogo/agregar")
def agregar_catalogo(producto: str = Form(...), categoria: str = Form(...)):
    if not producto.strip() or categoria not in CATEGORIAS:
        return JSONResponse({"ok": False, "error": "Datos inválidos"}, status_code=400)
    ok, msg = agregar_producto_catalogo(producto, categoria)
    if ok:
        recargar_catalogo()
    return JSONResponse({"ok": ok, "msg": msg})


@router.post("/catalogo/eliminar")
def eliminar_override(producto: str = Form(...)):
    if borrar_producto_catalogo(producto):
        recargar_catalogo()
        return JSONResponse({"ok": True})
    return JSONResponse({"ok": False, "error": "No existe el override"}, status_code=404)


@router.post("/reclasificar-sucursales")
def reclasificar_sucursales():
    conn = get_conn()
    try:
        pendientes = conn.execute(
            "SELECT id, fecha, folio, folio_fiscal FROM ingresos WHERE sucursal IS NULL OR sucursal = '' OR sucursal = '_sin_sucursal'"
        ).fetchall()
        actualizadas = errores = 0
        for p in pendientes:
            anio, mes = anio_mes_carpeta(p["fecha"])
            nombre_base = str(p["folio"] or p["folio_fiscal"] or "").strip()
            xml_p, _ = almacen.buscar_archivos_factura(anio, mes, "", nombre_base)
            if not xml_p and p["folio_fiscal"]:
                xml_p, _ = almacen.buscar_archivos_factura(anio, mes, "", p["folio_fiscal"])
            if not xml_p:
                errores += 1
                continue
            try:
                sucursal = almacen.serie_a_sucursal(leer_xml_factura(str(xml_p)).get("serie"))
                if sucursal:
                    conn.execute("UPDATE ingresos SET sucursal=? WHERE id=?", (sucursal, p["id"]))
                    actualizadas += 1
            except Exception:
                errores += 1
        conn.commit()
    finally:
        conn.close()
    return RedirectResponse(f"/ingresos?resumen=Reclasificadas: {actualizadas} | Errores: {errores}", status_code=303)


def _buscar_archivo(row, extension: str) -> Path | None:
    anio, mes = anio_mes_carpeta(row["fecha"])
    sucursal = row["sucursal"] or almacen.SIN_SUCURSAL
    nombre_base = str(row["folio"] or row["folio_fiscal"] or "").strip()

    for suc in (sucursal, *(almacen.SUCURSALES_VALIDAS | {almacen.SIN_SUCURSAL})):
        xml_p, pdf_p = almacen.buscar_archivos_factura(anio, mes, suc, nombre_base)
        if not (xml_p or pdf_p) and row["folio_fiscal"]:
            xml_p, pdf_p = almacen.buscar_archivos_factura(anio, mes, suc, row["folio_fiscal"])
        if xml_p or pdf_p:
            return xml_p if extension == ".xml" else pdf_p
    return None


@router.get("/ver-pdf/{id}")
def ver_pdf(id: int):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM ingresos WHERE id=?", (id,)).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(404, "Factura no encontrada")
    pdf_path = _buscar_archivo(row, ".pdf")
    if not pdf_path or not pdf_path.exists():
        raise HTTPException(404, "PDF no encontrado en disco")
    return FileResponse(pdf_path, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{pdf_path.name}"'})


@router.get("/ver-xml/{id}")
def ver_xml(id: int):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM ingresos WHERE id=?", (id,)).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(404, "Factura no encontrada")
    xml_path = _buscar_archivo(row, ".xml")
    if not xml_path or not xml_path.exists():
        raise HTTPException(404, "XML no encontrado en disco")
    return FileResponse(xml_path, media_type="application/xml", headers={"Content-Disposition": f'inline; filename="{xml_path.name}"'})


@router.post("/config-gmail")
def guardar_config_gmail(
    usuario: str = Form(""),
    password_app: str = Form(""),
    etiqueta: str = Form("INBOX"),
    filtro_remitente: str = Form(""),
):
    from shared.json_store import guardar_json
    cfg = leer_json(GMAIL_CONFIG, {})
    cfg["usuario"] = usuario.strip()
    if password_app.strip():
        cfg["password_app"] = password_app.strip()
    cfg["etiqueta"] = etiqueta.strip() or "INBOX"
    cfg["filtro_remitente"] = filtro_remitente.strip()
    guardar_json(GMAIL_CONFIG, cfg)
    return JSONResponse({"status": "ok"})