# -*- coding: utf-8 -*-
"""Normalización única de textos, encabezados y montos en todo VetSuite."""
from __future__ import annotations
import re
import unicodedata


def normalizar_texto(texto: str | None, quitar_puntos: bool = False) -> str:
    """Mayúsculas, sin acentos/diacríticos y espacios colapsados."""
    if not texto:
        return ""
    s = str(texto).strip().upper()
    s = "".join(
        c for c in unicodedata.normalize("NFD", s)
        if unicodedata.category(c) != "Mn"
    )
    if quitar_puntos:
        s = s.replace(".", "")
    return " ".join(s.split())


def limpiar_espacios(texto: str | None) -> str:
    if not texto:
        return ""
    return re.sub(r"\s+", " ", str(texto).strip())


def fmt_monto(valor: float | int | None) -> str:
    """Formatea un número como moneda MXN: '$1,234.50'."""
    try:
        v = float(valor or 0)
    except (ValueError, TypeError):
        v = 0.0
    return f"${v:,.2f}"