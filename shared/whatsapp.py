# -*- coding: utf-8 -*-
"""Motor unificado de teléfonos, plantillas y URLs de WhatsApp."""
from __future__ import annotations
import re
from urllib.parse import quote


def limpiar_telefono(valor: str | int | None, con_lada_mx: bool = True) -> str:
    """
    Extrae dígitos y normaliza números mexicanos (10 dígitos -> 52XXXXXXXXXX).
    Devuelve '' si no hay dígitos válidos.
    """
    if valor is None:
        return ""
    digitos = re.sub(r"\D", "", str(valor))
    if not digitos:
        return ""
    if digitos.startswith("00") and len(digitos) >= 12:
        digitos = digitos[-10:]
    if len(digitos) < 7 or len(digitos) > 15:
        return ""
    if con_lada_mx:
        if len(digitos) == 10:
            return "52" + digitos
        if len(digitos) == 13 and digitos.startswith("521"):
            return "52" + digitos[3:]
    else:
        if len(digitos) == 12 and digitos.startswith("52"):
            return digitos[2:]
    return digitos


def formatear_telefono_display(telefono: str | None) -> str:
    """'529811360489' -> '981 136 0489'."""
    tel = limpiar_telefono(telefono, con_lada_mx=False)
    if len(tel) == 10:
        return f"{tel[:3]} {tel[3:6]} {tel[6:]}"
    return tel or str(telefono or "").strip()


def renderizar_plantilla(plantilla: str, contexto: dict) -> str:
    """Sustituye {clave} por su valor en contexto (si no existe, deja '')."""
    if not plantilla:
        return ""

    def _reemplazo(match: re.Match) -> str:
        clave = match.group(1).strip()
        val = contexto.get(clave, "")
        return "" if val is None else str(val)

    return re.sub(r"\{(\w+)\}", _reemplazo, plantilla)


def construir_url_wa(telefono: str | None, mensaje: str = "") -> str:
    """Genera https://wa.me... listo para abrir."""
    tel = limpiar_telefono(telefono, con_lada_mx=True)
    if not tel:
        return ""
    base = f"https://wa.me/{tel}"
    return f"{base}?text={quote(mensaje, safe='')}" if mensaje else base