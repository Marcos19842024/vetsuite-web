# -*- coding: utf-8 -*-
from shared.json_store import guardar_json, leer_json
from shared.rutas import CPC_CONFIG

_DEFAULT = {
    "institucionales": [],
    "semaforo": {"verde_max": 30, "amarillo_max": 60, "naranja_max": 90},
    "dias_por_vencer": 7,
    "plantillas_whatsapp": {},
    "plantilla_activa": "recordatorio_amable",
}

def cargar_config() -> dict:
    return leer_json(CPC_CONFIG, _DEFAULT)

def guardar_config(data: dict) -> bool:
    return guardar_json(CPC_CONFIG, data)