# -*- coding: utf-8 -*-
"""Instancia única de Jinja2Templates con funciones y filtros globales."""
from fastapi.templating import Jinja2Templates
from core import permisos_ip
from shared.rutas import ROOT
from shared.texto import fmt_monto

templates = Jinja2Templates(directory=ROOT / "templates")

templates.env.globals["modulos_ip"] = lambda req: permisos_ip.modulos_permitidos(req.client.host)
templates.env.globals["es_admin_ip"] = lambda req: permisos_ip.es_admin(req.client.host)
templates.env.globals["nombres_modulos"] = permisos_ip.NOMBRES_MODULOS
templates.env.filters["moneda"] = fmt_monto