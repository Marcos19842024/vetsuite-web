# -*- coding: utf-8 -*-
"""Gestión de carpetas y archivos de facturas del módulo Ingresos."""
from __future__ import annotations
from pathlib import Path

from shared.archivos import (
    escribir_error_al_lado,
    limpiar_directorio,
    mover_con_sufijo,
    resolver_path_seguro,
)
from shared.fechas import MESES_CARPETA, MESES_ES, anio_mes_carpeta
from shared.rutas import INGRESOS_DIR, UPLOADS_DIR

TEMPORALES = INGRESOS_DIR / "temporales"
FACTURAS = INGRESOS_DIR / "facturas"
RECHAZADOS = INGRESOS_DIR / "rechazados"
SIN_PDF = INGRESOS_DIR / "sin_pdf"
DUPLICADOS = INGRESOS_DIR / "duplicados"
LOGS = INGRESOS_DIR / "logs"
CACHE_CORREOS = INGRESOS_DIR / "correos_procesados.json"

SERIE_A_SUCURSAL = {
    "S1": "Baalak",
    "PRADOS": "Prado",
    "PRADO": "Prado",
}
SUCURSALES_VALIDAS = {"Baalak", "Prado"}
SIN_SUCURSAL = "_sin_sucursal"


def inicializar() -> None:
    for carpeta in (TEMPORALES, FACTURAS, RECHAZADOS, SIN_PDF, DUPLICADOS, LOGS):
        carpeta.mkdir(parents=True, exist_ok=True)


def serie_a_sucursal(serie: str | None) -> str:
    if not serie:
        return ""
    s = str(serie).strip().upper()
    if "/" in s:
        s = s.split("/", 1)[0].strip()
    return SERIE_A_SUCURSAL.get(s, "")


def carpeta_factura(anio: int, mes_carpeta: str, sucursal: str) -> Path:
    suc = sucursal if sucursal in SUCURSALES_VALIDAS else SIN_SUCURSAL
    return FACTURAS / str(anio) / mes_carpeta / suc


def mover_a_rechazado(xml_path: Path | None, pdf_path: Path | None, anio: int, mes: str, error_msg: str = ""):
    destino = RECHAZADOS / str(anio) / mes
    xf = mover_con_sufijo(xml_path, destino)
    pf = mover_con_sufijo(pdf_path, destino)
    escribir_error_al_lado(xf or pf, error_msg)
    return xf, pf


def mover_a_sin_pdf(xml_path: Path | None, anio: int, mes: str) -> Path | None:
    return mover_con_sufijo(xml_path, SIN_PDF / str(anio) / mes)


def mover_a_duplicado(xml_path: Path | None, pdf_path: Path | None, anio: int, mes: str):
    destino = DUPLICADOS / str(anio) / mes
    return mover_con_sufijo(xml_path, destino), mover_con_sufijo(pdf_path, destino)


def mover_y_renombrar(xml_path: Path | None, pdf_path: Path | None, anio: int, mes: str, sucursal: str, folio: str):
    destino = carpeta_factura(anio, mes, sucursal)
    folio_limpio = str(folio or "").strip()
    if not folio_limpio:
        return mover_con_sufijo(xml_path, destino), mover_con_sufijo(pdf_path, destino)
    return (
        mover_con_sufijo(xml_path, destino, f"{folio_limpio}.xml"),
        mover_con_sufijo(pdf_path, destino, f"{folio_limpio}.pdf"),
    )


def mover_entre_sucursales(anio: int, mes: str, origen_suc: str, destino_suc: str, nombre_base: str) -> None:
    origen = carpeta_factura(anio, mes, origen_suc)
    destino = carpeta_factura(anio, mes, destino_suc)
    if not origen.exists():
        return
    for ext in (".xml", ".pdf"):
        arch = origen / f"{nombre_base}{ext}"
        if arch.exists():
            mover_con_sufijo(arch, destino)


def buscar_archivos_factura(anio: int, mes: str, sucursal: str, nombre_base: str) -> tuple[Path | None, Path | None]:
    carpeta = carpeta_factura(anio, mes, sucursal)
    if not carpeta.exists() or not nombre_base:
        return None, None
    xml_p, pdf_p = None, None
    for f in carpeta.iterdir():
        if f.is_file() and f.stem == nombre_base:
            if f.suffix.lower() == ".xml":
                xml_p = f
            elif f.suffix.lower() == ".pdf":
                pdf_p = f
    return xml_p, pdf_p


def reset_ingresos() -> dict:
    archivos = 0
    carpetas = 0
    for c in (FACTURAS, RECHAZADOS, SIN_PDF, DUPLICADOS, LOGS, TEMPORALES):
        a, d = limpiar_directorio(c, borrar_raiz=False)
        archivos += a
        carpetas += d
    cache_borrado = False
    if CACHE_CORREOS.exists():
        CACHE_CORREOS.unlink()
        cache_borrado = True
    return {"archivos_borrados": archivos, "carpetas_borradas": carpetas, "cache_borrado": cache_borrado}