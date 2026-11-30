# -*- coding: utf-8 -*-
"""Procesa los XML CFDI 4.0 descargados del SAT para Egresos."""
from __future__ import annotations
import xml.etree.ElementTree as ET
from pathlib import Path

from egresos.config_egresos import cargar_observaciones
from shared.fechas import iso_a_ddmmyyyy

NS = {
    "cfdi": "http://sat.gob.mx",
    "tfd": "http://sat.gob.mx",
}

MAPA_FORMA_PAGO = {
    "01": "Efectivo",
    "02": "Transferencia",
    "03": "Transferencia",
    "04": "TC",
    "28": "TD",
}

MAPA_USO_CFDI = {
    "G01": "ADQUISICION DE MERCANCIA",
    "G02": "DEVOLUCIONES",
    "G03": "GASTOS EN GENERAL",
    "I01": "CONSTRUCCIONES",
    "I02": "MOBILIARIO",
    "I03": "EQUIPO DE TRANSPORTE",
    "I04": "EQUIPO DE COMPUTO",
    "I08": "MAQUINARIA Y EQUIPO",
    "D01": "HONORARIOS MEDICOS",
    "D02": "GASTOS MEDICOS",
    "D03": "GASTOS FUNERALES",
    "D04": "DONATIVOS",
    "D05": "INTERESES HIPOTECARIOS",
    "D06": "APORTACIONES SAR",
    "D07": "SEGUROS MEDICOS",
    "D08": "TRANSPORTE ESCOLAR",
    "D09": "AHORRO",
    "D10": "COLEGIATURAS",
    "P01": "POR DEFINIR",
    "S01": "SIN EFECTOS FISCALES",
    "CP01": "COMPLEMENTO DE PAGO",
}


def leer_xml_egreso(ruta_xml: Path) -> dict | None:
    try:
        root = ET.parse(ruta_xml).getroot()
    except Exception as e:
        return {"error": str(e), "ruta": str(ruta_xml)}

    if root.get("TipoDeComprobante", "") != "I":
        return None

    tfd = root.find("cfdi:Complemento/tfd:TimbreFiscalDigital", NS)
    uuid = tfd.get("UUID", "") if tfd is not None else ""

    folio = (root.get("Folio") or "").strip()
    if not folio:
        folio = f"SIN_FOLIO-{uuid[:8].upper()}" if uuid else "SIN_FOLIO"

    emisor = root.find("cfdi:Emisor", NS)
    receptor = root.find("cfdi:Receptor", NS)

    iva = ieps = 0.0
    for imp in root.findall("cfdi:Impuestos/cfdi:Traslados/cfdi:Traslado", NS):
        importe = float(imp.get("Importe", 0) or 0)
        if imp.get("Impuesto") == "002":
            iva += importe
        elif imp.get("Impuesto") == "003":
            ieps += importe

    conceptos = [
        {"descripcion": c.get("Descripcion", ""), "importe": float(c.get("Importe", 0) or 0)}
        for c in root.findall("cfdi:Conceptos/cfdi:Concepto", NS)
    ]

    metodo_pago = (root.get("MetodoPago") or "PUE").strip().upper()
    forma_codigo = (root.get("FormaPago") or "01").strip()
    forma_texto = "PPD" if metodo_pago == "PPD" else MAPA_FORMA_PAGO.get(forma_codigo, "Efectivo")

    return {
        "serie": (root.get("Serie") or "").strip(),
        "folio": folio,
        "fecha": iso_a_ddmmyyyy(root.get("Fecha", "")),
        "subtotal": float(root.get("SubTotal", 0) or 0),
        "iva": round(iva, 2),
        "ieps": round(ieps, 2),
        "total": float(root.get("Total", 0) or 0),
        "metodo_pago": metodo_pago,
        "forma_pago": forma_codigo,
        "forma_pago_texto": forma_texto,
        "rfc_emisor": (emisor.get("Rfc", "") if emisor is not None else "").strip().upper(),
        "nombre_emisor": (emisor.get("Nombre", "") if emisor is not None else "").strip(),
        "uso_cfdi": (receptor.get("UsoCFDI", "") if receptor is not None else "").strip(),
        "uuid": uuid.strip().upper(),
        "conceptos": conceptos,
        "ruta_xml": str(ruta_xml),
    }


def obtener_observacion(uso_cfdi: str, conceptos: list[dict]) -> str:
    reglas = cargar_observaciones()
    for obs, palabras in reglas.items():
        for conc in conceptos:
            desc = (conc.get("descripcion") or "").lower()
            if any(p.lower() in desc for p in palabras):
                return obs
    return MAPA_USO_CFDI.get(uso_cfdi, "GASTOS EN GENERAL")


def procesar_carpeta(carpeta_xml: str | Path) -> list[dict]:
    carpeta = Path(carpeta_xml)
    if not carpeta.exists():
        return []
    facturas = []
    for ruta in sorted(carpeta.glob("*.xml")):
        res = leer_xml_egreso(ruta)
        if not res or "error" in res:
            continue
        res["observacion"] = obtener_observacion(res["uso_cfdi"], res["conceptos"])
        facturas.append(res)
    return facturas