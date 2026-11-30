# -*- coding: utf-8 -*-
from __future__ import annotations
from shared.whatsapp import construir_url_wa, renderizar_plantilla

PLACEHOLDERS_REQUERIDOS = {
    "promesa_seguimiento": ["promesa_fecha", "promesa_monto"],
}

def renderizar(plantilla: str, contexto: dict) -> str:
    return renderizar_plantilla(plantilla, contexto)

def construir_url(telefono: str, mensaje: str) -> str:
    return construir_url_wa(telefono, mensaje)

def construir_contexto(cliente: dict, albaranes: list[dict], extra: dict | None = None) -> dict:
    mascotas = list(dict.fromkeys((a.get("paciente") or "").strip() for a in albaranes if (a.get("paciente") or "").strip()))
    if len(mascotas) > 3:
        mascotas_txt = ", ".join(mascotas[:3]) + f" y {len(mascotas) - 3} más"
    else:
        mascotas_txt = ", ".join(mascotas) if mascotas else "sus mascotas"

    ctx = {
        "cliente": cliente.get("nombre", ""),
        "saldo": f"{float(cliente.get('saldo') or 0):,.2f}",
        "mascota": mascotas_txt,
        "dias": cliente.get("dias_antiguedad", 0),
        "n_albaranes": cliente.get("n_albaranes", 0),
    }
    if extra:
        ctx.update(extra)
    return ctx

def validar_placeholders(clave: str, contexto: dict) -> tuple[bool, list[str]]:
    faltantes = [
        req for req in PLACEHOLDERS_REQUERIDOS.get(clave, [])
        if contexto.get(req) is None or str(contexto.get(req)).strip() in ("", "0", "0.00")
    ]
    return (len(faltantes) == 0, faltantes)