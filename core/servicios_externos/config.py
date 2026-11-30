# -*- coding: utf-8 -*-
"""Configuración de conceptos y tipos de pago de Servicios Externos."""
from shared.json_store import guardar_json, leer_json
from shared.rutas import SERVICIOS_EXTERNOS_CONFIG

DEFAULTS = {
    "conceptos": ["Incineración", "Hemograma"],
    "tipos_pago": ["Efectivo", "Transfer.", "TD", "TC"],
}


def cargar() -> dict:
    cfg = leer_json(SERVICIOS_EXTERNOS_CONFIG, DEFAULTS)
    if not SERVICIOS_EXTERNOS_CONFIG.exists():
        guardar_json(SERVICIOS_EXTERNOS_CONFIG, cfg)
    return cfg


def agregar_concepto(valor: str) -> dict:
    cfg = cargar()
    valor = (valor or "").strip()
    if valor and valor not in cfg["conceptos"]:
        cfg["conceptos"].append(valor)
        guardar_json(SERVICIOS_EXTERNOS_CONFIG, cfg)
    return cfg