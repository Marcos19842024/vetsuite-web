# -*- coding: utf-8 -*-
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from core import permisos_ip
from shared.templates_shared import templates

router = APIRouter(prefix="/admin_ips", tags=["admin_ips"], dependencies=[Depends(permisos_ip.requiere_admin)])


@router.get("", response_class=HTMLResponse)
def vista_admin_ips(request: Request):
    cfg = permisos_ip.cargar()
    ip_actual = request.client.host if request.client else ""
    return templates.TemplateResponse(
        "admin_ips.html",
        {
            "request": request,
            "ips": cfg.get("ips", {}),
            "admin_ips": cfg.get("admin_ips", []),
            "modulos_disponibles": permisos_ip.MODULOS_DISPONIBLES,
            "nombres_modulos": permisos_ip.NOMBRES_MODULOS,
            "ip_actual": ip_actual,
        },
    )


@router.post("/guardar")
def guardar_ip(
    request: Request,
    ip: str = Form(...),
    nombre: str = Form(""),
    modulos: list[str] = Form([]),
):
    ip_limpia = ip.strip()
    ip_actual = request.client.host if request.client else ""
    if ip_limpia and ip_limpia not in ("127.0.0.1", ip_actual):
        cfg = permisos_ip.cargar()
        cfg["ips"][ip_limpia] = {
            "nombre": nombre.strip(),
            "modulos": [m for m in modulos if m in permisos_ip.MODULOS_DISPONIBLES],
        }
        permisos_ip.guardar(cfg)
    return RedirectResponse("/admin_ips", status_code=303)


@router.post("/eliminar")
def eliminar_ip(request: Request, ip: str = Form(...)):
    ip_limpia = ip.strip()
    ip_actual = request.client.host if request.client else ""
    cfg = permisos_ip.cargar()
    if ip_limpia in cfg["ips"] and ip_limpia not in ("127.0.0.1", ip_actual):
        del cfg["ips"][ip_limpia]
        permisos_ip.guardar(cfg)
    return RedirectResponse("/admin_ips", status_code=303)
