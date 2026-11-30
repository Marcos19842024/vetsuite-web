# -*- coding: utf-8 -*-
"""Historial persistente de envíos de Recordatorios."""
from __future__ import annotations
from datetime import datetime
import hashlib

from core.rutas_recordatorios import HISTORIAL_FILE
from shared.json_store import guardar_json, leer_json


def _hash(mensaje: str) -> str:
    return hashlib.sha256((mensaje or "").encode("utf-8")).hexdigest()[:16]


def _cargar() -> dict:
    data = leer_json(HISTORIAL_FILE, {"envios": []})
    if not isinstance(data, dict) or not isinstance(data.get("envios"), list):
        return {"envios": []}
    return data


def _guardar(data: dict) -> bool:
    return guardar_json(HISTORIAL_FILE, data)


def ya_fue_enviado(telefono: str, tipo: str, mensaje: str) -> bool:
    h = _hash(mensaje)
    return any(
        e.get("telefono") == telefono and e.get("tipo") == tipo and e.get("hash") == h
        for e in _cargar()["envios"]
    )


def marcar_enviado(telefono: str, tipo: str, mensaje: str, nombre: str = "") -> bool:
    data = _cargar()
    h = _hash(mensaje)
    for e in data["envios"]:
        if e.get("telefono") == telefono and e.get("tipo") == tipo and e.get("hash") == h:
            return True
    data["envios"].append({
        "telefono": telefono,
        "tipo": tipo,
        "hash": h,
        "nombre": nombre,
        "enviado_en": datetime.now().isoformat(timespec="seconds"),
    })
    return _guardar(data)


def desmarcar_enviado(telefono: str, tipo: str) -> bool:
    data = _cargar()
    data["envios"] = [
        e for e in data["envios"]
        if not (e.get("telefono") == telefono and e.get("tipo") == tipo)
    ]
    return _guardar(data)


def listar_envios() -> list[dict]:
    return _cargar()["envios"]


def fue_enviado_alguna_vez(telefono: str, tipo: str) -> bool:
    return any(
        e.get("telefono") == telefono and e.get("tipo") == tipo
        for e in _cargar()["envios"]
    )