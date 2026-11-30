# -*- coding: utf-8 -*-
"""Configuración del módulo de Egresos usando shared.json_store."""
from __future__ import annotations
import os
from datetime import datetime
from shared.json_store import borrar_archivo, guardar_json, leer_json
from shared.rutas import (
    EGRESOS_CONFIG,
    OBSERVACIONES_EGRESOS,
    PROVEEDORES_SUCURSAL,
    PROVEEDORES_TC,
    SOLICITUD_SAT_ACTIVA,
)

CONFIG_EGRESOS_DEFAULT = {
    "rfc_receptor": "",
    "nombre_receptor": "",
    "certificado_cer": "",
    "certificado_key": "",
    "password_fiel": "",
    "ultima_descarga": "",
    "guardar_historial_sat": False,
}

OBSERVACIONES_DEFAULT = {
    "GASOLINA": ["gasolina", "combustible", "pemex", "gas"],
    "INTERNET": ["internet", "telmex", "megacable", "izzi"],
    "CELULAR": ["celular", "telcel", "movistar", "at&t"],
    "ESCUELA": ["escuela", "colegiatura", "educación"],
    "MEMBRESIA": ["membresía", "membresia", "suscripción", "amazon"],
    "GASTOS EN GENERAL": ["papelería", "limpieza", "ferretería", "medicamento", "alimento", "material"],
    "TRANSPORTE": ["transporte", "ado", "pasaje", "vuelo"],
    "HONORARIOS": ["honorarios", "consultoría", "asesoría"],
}


def cargar_config_egresos() -> dict:
    return leer_json(EGRESOS_CONFIG, CONFIG_EGRESOS_DEFAULT)


def guardar_config_egresos(cfg: dict) -> bool:
    return guardar_json(EGRESOS_CONFIG, cfg)


def cargar_proveedores_tc() -> dict:
    return leer_json(PROVEEDORES_TC, {})


def guardar_proveedores_tc(proveedores: dict) -> bool:
    return guardar_json(PROVEEDORES_TC, proveedores)


def cargar_proveedores_sucursal() -> dict:
    return leer_json(PROVEEDORES_SUCURSAL, {})


def guardar_proveedores_sucursal(proveedores: dict) -> bool:
    return guardar_json(PROVEEDORES_SUCURSAL, proveedores)


def cargar_observaciones() -> dict:
    return leer_json(OBSERVACIONES_EGRESOS, OBSERVACIONES_DEFAULT)


def guardar_observaciones(obs: dict) -> bool:
    return guardar_json(OBSERVACIONES_EGRESOS, obs)


def cargar_solicitud_activa() -> dict | None:
    return leer_json(SOLICITUD_SAT_ACTIVA, None)


def guardar_solicitud_activa(datos: dict) -> bool:
    return guardar_json(SOLICITUD_SAT_ACTIVA, datos)


def limpiar_solicitud_activa() -> bool:
    return borrar_archivo(SOLICITUD_SAT_ACTIVA)


def historial_sat_activo() -> bool:
    if os.getenv("VET_SUITE_HISTORIAL") == "1":
        return True
    return bool(cargar_config_egresos().get("guardar_historial_sat", False))


def activar_historial_sat(activar: bool = True) -> None:
    cfg = cargar_config_egresos()
    cfg["guardar_historial_sat"] = bool(activar)
    guardar_config_egresos(cfg)


def get_fiel() -> dict:
    cfg = cargar_config_egresos()
    return {
        "rfc": cfg.get("rfc_receptor", ""),
        "cer": cfg.get("certificado_cer", ""),
        "key": cfg.get("certificado_key", ""),
        "pwd": cfg.get("password_fiel", ""),
    }