# -*- coding: utf-8 -*-
"""Wrapper web del SAT e ingesta unificada de XMLs de Egresos."""
from __future__ import annotations
from pathlib import Path
from typing import Callable

from egresos import manager as em
from egresos.config_egresos import (
    cargar_config_egresos as cargar_config,
    cargar_proveedores_sucursal,
    cargar_solicitud_activa,
    get_fiel,
    guardar_config_egresos as guardar_config,
    guardar_proveedores_sucursal,
    guardar_solicitud_activa,
    limpiar_solicitud_activa,
)
from shared.db import get_conn
from shared.fechas import anio_mes_carpeta, normalizar_fecha_iso


def probar_fiel(rfc: str, cer: str, key: str, pwd: str) -> dict:
    try:
        from sat.descarga import probar_fiel as _probar
        return _probar(cer, key, pwd)
    except Exception as e:
        return {"ok": False, "mensaje": f"Error: {e}"}


def solicitar_descarga(rfc: str, cer: str, key: str, pwd: str, fecha_inicio, fecha_fin) -> dict:
    try:
        from sat.descarga import solicitar_descarga as _solicitar
        return _solicitar(cer, key, pwd, rfc, fecha_inicio, fecha_fin)
    except Exception as e:
        return {"error": str(e)}


def verificar_solicitud(rfc: str, cer: str, key: str, pwd: str, id_solicitud: str) -> dict:
    try:
        from sat.descarga import verificar_solicitud as _verificar
        return _verificar(cer, key, pwd, rfc, id_solicitud)
    except Exception as e:
        return {"estado": "?", "mensaje": f"Error: {e}", "paquetes": [], "numero_cfdis": "0"}


def descargar_paquetes(rfc: str, cer: str, key: str, pwd: str, paquetes: list, carpeta_destino: Path, id_solicitud: str | None = None) -> list:
    try:
        from sat.descarga import descargar_paquetes as _descargar
        return _descargar(cer, key, pwd, rfc, paquetes, carpeta_destino=str(carpeta_destino), id_solicitud=id_solicitud)
    except Exception as e:
        print(f"[sat_wrapper] Error descargando paquetes: {e}")
        return []


def procesar_xmls(carpeta_xml: Path | str) -> list[dict]:
    try:
        from sat.procesar_xml import procesar_carpeta
        return procesar_carpeta(str(carpeta_xml))
    except Exception as e:
        print(f"[sat_wrapper] Error procesando XMLs: {e}")
        return []


def ingestar_facturas_sat(
    facturas: list[dict],
    on_log: Callable[[str], None] | None = None,
    mover_origen: bool = True,
) -> dict:
    """
    Deduplica por UUID, clasifica sucursal, mueve XML (o copia si es snapshot),
    genera PDF e inserta en SQLite.
    """
    conn = get_conn()
    prov = cargar_proveedores_sucursal()
    nuevas = duplicadas = pdfs_generados = errores = 0

    try:
        for f in facturas:
            try:
                uuid_f = (f.get("uuid") or "").strip().upper()
                if not uuid_f:
                    continue

                if conn.execute("SELECT 1 FROM egresos WHERE uuid = ?", (uuid_f,)).fetchone():
                    duplicadas += 1
                    continue

                rfc_emisor = (f.get("rfc_emisor") or "").strip().upper()
                sucursal = prov.get(rfc_emisor, "Baalak")
                fecha_iso = normalizar_fecha_iso(f.get("fecha"))
                anio, mes = anio_mes_carpeta(fecha_iso)

                metodo = f.get("metodo_pago", "PUE")
                forma = f.get("forma_pago_texto", "Efectivo")
                serie = f.get("serie", "")
                folio = f.get("folio", "")
                ruta_xml = Path(f.get("ruta_xml", ""))

                if ruta_xml.exists():
                    try:
                        if mover_origen:
                            xml_final = em.mover_xml_a_destino(ruta_xml, anio, mes, sucursal, metodo, forma, serie, folio)
                        else:
                            import shutil
                            dest_dir = em.carpeta_xml(anio, mes, sucursal, metodo, forma)
                            dest_dir.mkdir(parents=True, exist_ok=True)
                            nombre = f"{em.nombre_base_cfdi(serie, folio, ruta_xml.stem)}.xml"
                            xml_final = dest_dir / nombre
                            shutil.copy2(ruta_xml, xml_final)

                        if xml_final and xml_final.exists():
                            pdf_p = em.generar_pdf_desde_xml(xml_final, anio, mes, sucursal, metodo, forma, serie, folio)
                            if pdf_p:
                                pdfs_generados += 1
                    except Exception as e:
                        errores += 1
                        if on_log:
                            on_log(f"Error archivo {folio}: {e}")

                conn.execute(
                    "INSERT INTO egresos (fecha, folio, uuid, proveedor, rfc, total, sucursal, metodo_pago, forma_pago, notas, serie) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        fecha_iso, folio, uuid_f, f.get("nombre_emisor", ""),
                        rfc_emisor, f.get("total", 0), sucursal,
                        metodo, forma, f.get("observacion", ""), serie,
                    ),
                )
                nuevas += 1
            except Exception as e:
                errores += 1
                if on_log:
                    on_log(f"Error factura: {e}")

        conn.commit()
    finally:
        conn.close()

    resumen = f"Importadas: {nuevas} | Duplicadas: {duplicadas} | PDFs: {pdfs_generados} | Errores: {errores}"
    return {
        "nuevas": nuevas,
        "duplicadas": duplicadas,
        "pdfs": pdfs_generados,
        "errores": errores,
        "resumen": resumen,
    }