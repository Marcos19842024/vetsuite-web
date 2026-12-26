# -*- coding: utf-8 -*-
"""Fuente única de verdad para las rutas de archivos y carpetas de VetSuite Web."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CERTS_DIR = ROOT / "certs"
SSL_CERT_FILE = CERTS_DIR / "cert.pem"
SSL_KEY_FILE = CERTS_DIR / "key.pem"

### Carpetas principales ###
JSON_DIR = ROOT / "json"
UPLOADS_DIR = ROOT / "uploads"
DB_FILE = ROOT / "vetsuite.db"

### Subcarpetas de uploads ###
INGRESOS_DIR = UPLOADS_DIR / "ingresos"
EGRESOS_DIR = UPLOADS_DIR / "egresos"
EGRESOS_CONTABILIDAD_DIR = EGRESOS_DIR / "contabilidad"
SAT_HISTORIAL_DIR = EGRESOS_DIR / "_sat_historial"
EFIRMA_DIR = EGRESOS_DIR / "efirma"
CORTE_SEMANAL_DIR = UPLOADS_DIR / "corte_semanal"
SERVICIOS_EXTERNOS_DIR = UPLOADS_DIR / "servicios_externos"
RECORDATORIOS_DIR = UPLOADS_DIR / "recordatorios"
CONVENIOS_DIR = UPLOADS_DIR / "convenios"
CPC_DIR = UPLOADS_DIR / "cpc"
RH_DIR = UPLOADS_DIR / "rh"
RH_DOCS_DIR = RH_DIR / "documentos"
INVENTARIOS_DIR = UPLOADS_DIR / "inventarios"

### Archivos JSON de configuración ###
JOBS_STATE = JSON_DIR / "jobs_state.json"
IP_PERMISOS = JSON_DIR / "ip_permisos.json"
# Ingresos
CATALOGO_QVET = JSON_DIR / "catalogo_qvet.json"
CATEGORIAS_MANUALES = JSON_DIR / "categorias_manuales.json"
GMAIL_CONFIG = JSON_DIR / "gmail_config.json"
# Egresos
EGRESOS_CONFIG = JSON_DIR / "egresos_config.json"
PROVEEDORES_SUCURSAL = JSON_DIR / "proveedores_sucursal.json"
PROVEEDORES_TC = JSON_DIR / "proveedores_tc.json"
OBSERVACIONES_EGRESOS = JSON_DIR / "observaciones_egresos.json"
SOLICITUD_SAT_ACTIVA = JSON_DIR / "solicitud_sat_activa.json"
# Corte semanal
CORTE_SEMANAL_PLANTILLA = CORTE_SEMANAL_DIR / "plantilla_semanal.xlsx"
# servicios externos
SERVICIOS_EXTERNOS_CONFIG = JSON_DIR / "servicios_externos_config.json"
# Recordatorios
RECORDATORIOS_CONFIG = JSON_DIR / "recordatorios_config.json"
# Convenios
CONVENIOS_CONFIG = JSON_DIR / "convenios_config.json"
CONVENIOS_ALERTAS_VISTAS = JSON_DIR / "convenios_alertas_vistas.json"
# cuentas por cobrar
CPC_CONFIG = JSON_DIR / "cuentas_por_cobrar_config.json"
# RH
RH_CONFIG = JSON_DIR / "rh_config.json"
# Costos de servicios
COSTOS_CONFIG = JSON_DIR / "costos_servicios_config.json"
# Inventarios
INVENTARIOS_CONFIG = JSON_DIR / "inventarios_config.json"

def asegurar_directorios() -> None:
    """Crea las carpetas base necesarias al arrancar la aplicación."""
    for carpeta in (
        JSON_DIR,
        UPLOADS_DIR,
        INGRESOS_DIR,
        EGRESOS_DIR,
        EFIRMA_DIR,
        CORTE_SEMANAL_DIR,
        RECORDATORIOS_DIR,
        CONVENIOS_DIR,
        CPC_DIR,
        RH_DIR,
        RH_DOCS_DIR,
        INVENTARIOS_DIR
    ):
        carpeta.mkdir(parents=True, exist_ok=True)