# -*- coding: utf-8 -*-
from shared.whatsapp import construir_url_wa


def construir_url_whatsapp(telefono: str, mensaje: str = "") -> str:
    return construir_url_wa(telefono, mensaje)