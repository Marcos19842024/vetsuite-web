# -*- coding: utf-8 -*-
"""Generador de ZIP mensual de contabilidad para Ingresos."""
from __future__ import annotations
import tempfile
import zipfile
from pathlib import Path

from ingresos import almacen
from ingresos.excel_web import generar_excel
from shared.fechas import MESES_CARPETA, MESES_ES, iso_a_ddmmyyyy


def generar_zip_mensual(anio: int, mes_idx: int, sucursal: str, registros: list[dict]) -> str:
    mes_es = MESES_ES[mes_idx - 1]
    mes_carpeta = MESES_CARPETA[mes_idx - 1]
    prefijo = f"Contabilidad {anio}/Contabilidad {mes_es}"

    tmp = tempfile.NamedTemporaryFile(prefix=f"contabilidad_{anio}_{mes_es}_", suffix=".zip", delete=False)
    tmp.close()

    with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED) as zf:
        for r in registros:
            fecha_carpeta = iso_a_ddmmyyyy(r.get("fecha"), separador="-") or "sin_fecha"
            no_factura = str(r.get("no_factura") or "").strip()
            if not no_factura:
                continue

            xml_p, pdf_p = almacen.buscar_archivos_factura(anio, mes_carpeta, sucursal, no_factura)
            if not xml_p and not pdf_p and r.get("folio_fiscal"):
                xml_p, pdf_p = almacen.buscar_archivos_factura(anio, mes_carpeta, sucursal, r["folio_fiscal"])

            for archivo in (xml_p, pdf_p):
                if archivo and archivo.exists():
                    zf.write(archivo, f"{prefijo}/Ingreso/Facturas {sucursal}/{fecha_carpeta}/{archivo.name}")

        if registros:
            xlsx_path = generar_excel(registros, titulo_hoja=f"{mes_es.capitalize()} {anio}")
            try:
                zf.write(xlsx_path, f"{prefijo}/Ingreso/Deposito/resumen_{sucursal.lower()}_{mes_es}_{anio}.xlsx")
            finally:
                Path(xlsx_path).unlink(missing_ok=True)

    return tmp.name