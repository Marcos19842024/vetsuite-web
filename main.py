# -*- coding: utf-8 -*-
"""Punto de entrada principal de VetSuite Web."""
from contextlib import asynccontextmanager
import getpass
import logging
import sqlite3

from dotenv import load_dotenv
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from core import permisos_ip
from routers import (
    admin_ips,
    config_gmail,
    convenios,
    corte_semanal,
    cuentas_por_cobrar,
    costos_servicios,
    egresos,
    ingresos,
    rechazados,
    recordatorios,
    servicios_externos,
    uploads,
    rh,
    finanzas_personales,
    inventarios
)
from shared.db import init_db
from shared.jobs_convenios import iniciar as iniciar_job_convenios
from shared.rutas import DB_FILE, JSON_DIR, ROOT, UPLOADS_DIR, asegurar_directorios
from shared.templates_shared import templates

log = logging.getLogger("vetsuite")
load_dotenv()

def _verificar_permisos_escritura() -> None:
    log.info("VetSuite arrancando como usuario: %s", getpass.getuser())
    for carpeta in (UPLOADS_DIR, JSON_DIR, ROOT):
        if not carpeta.exists():
            continue
        probe = carpeta / ".write_test"
        try:
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except Exception as e:
            log.error("Sin permiso de escritura en %s: %s", carpeta, e)

    try:
        conn = sqlite3.connect(DB_FILE)
        conn.execute("CREATE TABLE IF NOT EXISTS _write_test (x INTEGER)")
        conn.execute("DROP TABLE _write_test")
        conn.close()
    except Exception as e:
        log.error("Sin permiso de escritura en BD %s: %s", DB_FILE, e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    asegurar_directorios()
    _verificar_permisos_escritura()
    init_db()
    iniciar_job_convenios()
    yield


app = FastAPI(title="VetSuite Web", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    favicon_path = ROOT / "static" / "favicon.ico"
    if favicon_path.exists():
        return FileResponse(favicon_path, media_type="image/x-icon")
    return Response(status_code=404)


@app.middleware("http")
async def middleware_seguridad_y_cache(request: Request, call_next):
    path = request.url.path
    ip = request.client.host if request.client else ""

    if path == "/admin_ips" or path.startswith("/admin_ips/"):
        if not permisos_ip.es_admin(ip):
            return HTMLResponse("No autorizado", status_code=403)
    else:
        modulo = permisos_ip.modulo_de_path(path)
        if modulo and modulo not in permisos_ip.modulos_permitidos(ip):
            return RedirectResponse("/", status_code=303)

    response = await call_next(request)
    if response.headers.get("content-type", "").startswith("text/html"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


for router_modulo in (
    ingresos.router,
    egresos.router,
    corte_semanal.router,
    servicios_externos.router,
    recordatorios.router,
    convenios.router,
    cuentas_por_cobrar.router,
    costos_servicios.router,
    config_gmail.router,
    rechazados.router,
    uploads.router,
    admin_ips.router,
    rh.router,
    finanzas_personales.router,
    inventarios.router,
):
    app.include_router(router_modulo)


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    ip = request.client.host if request.client else ""
    permitidos = permisos_ip.modulos_permitidos(ip)

    if len(permitidos) == 1:
        return RedirectResponse(f"/{permitidos}", status_code=303)

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "sin_acceso": len(permitidos) == 0,
            "ip": ip,
        },
    )