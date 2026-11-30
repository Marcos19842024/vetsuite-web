# -*- coding: utf-8 -*-
"""Agrupa los pares XML + PDF descargados desde Gmail."""
from __future__ import annotations
import re
from pathlib import Path
from ingresos.lector_facturas import leer_xml_factura


def _datos_basicos_xml(xml_path: Path) -> dict | None:
    try:
        info = leer_xml_factura(str(xml_path))
        folio = str(info.get("folio") or "").strip()
        if folio.isdigit():
            folio = str(int(folio))
        return {
            "folio": folio,
            "serie": (info.get("serie") or "").strip(),
            "uuid": (info.get("folio_fiscal") or "").strip(),
        }
    except Exception:
        return None


def agrupar_facturas_descargadas(carpeta: Path, archivos_por_correo: dict | None = None) -> dict:
    grupos: dict = {}
    contador = 0

    if archivos_por_correo:
        for archivos in archivos_por_correo.values():
            xml_path = next((Path(r) for r in archivos if Path(r).exists() and Path(r).suffix.lower() == ".xml"), None)
            pdf_path = next((Path(r) for r in archivos if Path(r).exists() and Path(r).suffix.lower() == ".pdf"), None)
            if not xml_path:
                continue
            meta = _datos_basicos_xml(xml_path)
            if not meta:
                continue
            contador += 1
            grupos[contador] = {"xml": xml_path, "pdf": pdf_path, "no_factura": meta["folio"], **meta}
        return grupos

    for archivo in sorted(carpeta.glob("*.xml")):
        meta = _datos_basicos_xml(archivo)
        if not meta or not meta["folio"]:
            continue
        contador += 1
        grupos[f"grupo_{contador}"] = {"xml": archivo, "pdf": None, "no_factura": meta["folio"], **meta}

    for archivo in sorted(carpeta.glob("*.pdf")):
        nombre = archivo.stem
        m = re.search(r"_(\d+)$", nombre)
        no_factura = str(int(m.group(1))) if m else ""
        if not no_factura:
            digitos = re.findall(r"\d+", nombre)
            if digitos:
                no_factura = str(int(max(digitos, key=len)))
        if not no_factura:
            continue
        for grp in grupos.values():
            if grp.get("no_factura") == no_factura and grp.get("pdf") is None:
                grp["pdf"] = archivo
                break

    return grupos