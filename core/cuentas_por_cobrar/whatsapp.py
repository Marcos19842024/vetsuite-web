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

def construir_estado_cuenta(cliente: dict, albaranes: list[dict], nombre_clinica: str = "Clínica Veterinaria Baalak") -> str:
    """Genera un estado de cuenta desglosado para clientes institucionales o colaboradores."""
    abiertos = [a for a in albaranes if float(a.get("deuda") or 0) > 0]
    lineas_alb = []
    for a in abiertos[:15]:
        fecha = a.get("fecha_albaran") or ""
        folio = a.get("num_albaran") or a.get("codigo_albaran") or "-"
        pac = (a.get("paciente") or "").strip()
        deuda = float(a.get("deuda") or 0)
        detalle_pac = f" ({pac})" if pac else ""
        lineas_alb.append(f"• {fecha} | Folio {folio}{detalle_pac}: ${deuda:,.2f}")

    if len(abiertos) > 15:
        lineas_alb.append(f"• ... y {len(abiertos) - 15} movimientos más.")

    bloque_movs = "\n".join(lineas_alb) if lineas_alb else "• Sin movimientos pendientes."
    nota_conv = (
        f"\nConvenio activo asociado: *{cliente['convenio_folio']}*"
        if cliente.get("es_convenio") and cliente.get("convenio_folio")
        else ""
    )

    return (
        f"Hola *{cliente.get('nombre', '')}*, le compartimos su *Estado de Cuenta* actualizado de *{nombre_clinica}*:{nota_conv}\n\n"
        f"*Detalle de movimientos pendientes ({len(abiertos)}):*\n"
        f"{bloque_movs}\n\n"
        f"Total facturado/cargado: ${float(cliente.get('monto_total') or 0):,.2f}\n"
        f"Abonado: ${float(cliente.get('monto_cobrado') or 0):,.2f}\n"
        f"*Saldo pendiente total: ${float(cliente.get('saldo') or 0):,.2f}*\n\n"
        f"Quedamos a sus órdenes para cualquier aclaración o comprobante de pago."
    )