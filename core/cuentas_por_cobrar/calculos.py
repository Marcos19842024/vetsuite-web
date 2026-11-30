# -*- coding: utf-8 -*-
from __future__ import annotations
from datetime import date, datetime
from typing import Any

from core.cuentas_por_cobrar.config import cargar_config
from shared.fechas import normalizar_fecha_iso
from shared.texto import normalizar_texto
from shared.whatsapp import limpiar_telefono


def normalizar_nombre(s: str) -> str:
    return normalizar_texto(s, quitar_puntos=True)


def es_institucional(nombre: str) -> bool:
    cfg = cargar_config()
    lista = {normalizar_nombre(x) for x in cfg.get("institucionales", [])}
    return normalizar_nombre(nombre) in lista


def normalizar_fecha(v: Any) -> str:
    return normalizar_fecha_iso(v)


def dias_antiguedad(fecha_iso: str, hoy: date | None = None) -> int:
    if not fecha_iso:
        return 0
    hoy = hoy or date.today()
    try:
        f = datetime.strptime(fecha_iso, "%Y-%m-%d").date()
        return max(0, (hoy - f).days)
    except ValueError:
        return 0


def semaforo(dias: int, cfg: dict | None = None) -> str:
    cfg = cfg or cargar_config().get("semaforo", {})
    if dias <= cfg.get("verde_max", 30):
        return "verde"
    if dias <= cfg.get("amarillo_max", 60):
        return "amarillo"
    if dias <= cfg.get("naranja_max", 90):
        return "naranja"
    return "rojo"


def normalizar_telefono(v: str) -> str:
    return limpiar_telefono(v, con_lada_mx=False)