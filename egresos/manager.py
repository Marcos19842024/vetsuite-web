# -*- coding: utf-8 -*-
"""Gestor de archivos XML/PDF del módulo Egresos."""
from __future__ import annotations
from pathlib import Path

from shared.archivos import (
    escribir_error_al_lado,
    limpiar_directorio,
    mover_con_sufijo,
    resolver_path_seguro,
)
from shared.fechas import MESES_CARPETA, MESES_ES, anio_mes_carpeta
from shared.rutas import EGRESOS_DIR

TEMPORALES = EGRESOS_DIR / "temporales"
XMLS = EGRESOS_DIR / "xml"
PDFS = EGRESOS_DIR / "pdf"
RECHAZADOS = EGRESOS_DIR / "rechazados"
LOGS = EGRESOS_DIR / "logs"

SUCURSALES = {"Baalak", "Animalia"}
METODOS = {"PUE", "PPD"}
FORMAS = {"Efectivo", "TC", "TD", "Transferencia", "PPD"}


def inicializar() -> None:
    for carpeta in (TEMPORALES, XMLS, PDFS, RECHAZADOS, LOGS):
        carpeta.mkdir(parents=True, exist_ok=True)


def _normalizar_ruta_vars(sucursal: str, metodo: str, forma: str) -> tuple[str, str, str]:
    suc = sucursal if sucursal in SUCURSALES else "Baalak"
    met = metodo if metodo in METODOS else "PUE"
    frm = "PPD" if met == "PPD" else (forma if forma in FORMAS else "Efectivo")
    return suc, met, frm


def carpeta_xml(anio: int, mes: str, sucursal: str, metodo: str, forma: str) -> Path:
    suc, met, frm = _normalizar_ruta_vars(sucursal, metodo, forma)
    return XMLS / str(anio) / mes / suc / met / frm


def carpeta_pdf(anio: int, mes: str, sucursal: str, metodo: str, forma: str) -> Path:
    suc, met, frm = _normalizar_ruta_vars(sucursal, metodo, forma)
    return PDFS / str(anio) / mes / suc / met / frm


def nombre_base_cfdi(serie: str = "", folio: str = "", fallback: str = "") -> str:
    f = (folio or fallback).strip()
    s = (serie or "").strip()
    return f"{s}-{f}" if s else f


def mover_xml_a_destino(xml_path: Path | str, anio: int, mes: str, sucursal: str, metodo: str, forma: str, serie: str = "", folio: str = "") -> Path | None:
    src = Path(xml_path)
    base = nombre_base_cfdi(serie, folio, src.stem)
    destino = carpeta_xml(anio, mes, sucursal, metodo, forma)
    return mover_con_sufijo(src, destino, f"{base}.xml")


def generar_pdf_desde_xml(xml_path: Path | str, anio: int, mes: str, sucursal: str, metodo: str, forma: str, serie: str = "", folio: str = "") -> Path | None:
    try:
        from cfdi_pdf import CFDIPDF

        src = Path(xml_path)
        destino = carpeta_pdf(anio, mes, sucursal, metodo, forma)
        destino.mkdir(parents=True, exist_ok=True)

        pdf_bytes, filename_orig = CFDIPDF(template="minimal").render_bytes(xml_path=str(src))
        nombre = f"{nombre_base_cfdi(serie, folio)}.pdf" if folio else filename_orig

        target = destino / nombre
        contador = 1
        while target.exists():
            target = destino / f"{Path(nombre).stem}_{contador}.pdf"
            contador += 1

        target.write_bytes(pdf_bytes)
        return target
    except Exception as e:
        print(f"[egresos] WARN generando PDF para {xml_path}: {e}")
        return None


def mover_xml_a_sucursal(xml_path: Path, suc_actual: str, suc_nueva: str, metodo: str, forma: str, anio: int, mes: str, serie: str = "", folio: str = "") -> tuple[bool, str]:
    if not xml_path.exists():
        return False, f"No existe el archivo: {xml_path}"

    base = nombre_base_cfdi(serie, folio, xml_path.stem)
    dest_xml = carpeta_xml(anio, mes, suc_nueva, metodo, forma)
    movido = mover_con_sufijo(xml_path, dest_xml, f"{base}.xml")
    if not movido:
        return False, "No se pudo mover el XML"

    pdf_origen = carpeta_pdf(anio, mes, suc_actual, metodo, forma) / f"{base}.pdf"
    if pdf_origen.exists():
        dest_pdf = carpeta_pdf(anio, mes, suc_nueva, metodo, forma)
        mover_con_sufijo(pdf_origen, dest_pdf, f"{base}.pdf")

    return True, str(movido)


def reset_archivos_egresos() -> None:
    for carpeta in (XMLS, PDFS, RECHAZADOS, LOGS, TEMPORALES):
        limpiar_directorio(carpeta, borrar_raiz=False)