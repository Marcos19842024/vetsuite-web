# core/rutas_recordatorios.py
"""
Rutas de datos para el módulo de Recordatorios (versión web).

Equivalente a core/rutas_recordatorios.py de la app de escritorio,
pero apuntando a uploads/recordatorios/ dentro de vetsuite_web.
"""

import json
import logging
import os
from pathlib import Path
import tempfile

# Raíz del proyecto web (vetsuite_web/)
from shared.rutas import ROOT as BASE_DIR

CARPETA_DATOS    = BASE_DIR / "uploads" / "recordatorios"
CARPETA_REPORTES = BASE_DIR / "uploads" / "recordatorios" / "reportes"

CARPETA_DATOS.mkdir(parents=True, exist_ok=True)
CARPETA_REPORTES.mkdir(parents=True, exist_ok=True)

HISTORIAL_FILE = CARPETA_DATOS / "historial_recordatorios.json"
AGENDA_CACHE   = CARPETA_DATOS / "agenda_importada.json"
VACUNAS_CACHE  = CARPETA_DATOS / "vacunas_importada.json"
CONVENIOS_CACHE = CARPETA_DATOS / "convenios_importada.json"
LIBRES_CLIENTES_CACHE = CARPETA_DATOS / "libres_clientes.json"

# Configuración del módulo (sucursal activa, nombre clínica, plantillas)
from shared.rutas import RECORDATORIOS_CONFIG as CONFIG_FILE


def cargar_json(path, default):
    if not Path(path).exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


log = logging.getLogger(__name__)

def guardar_json(path: Path, data) -> bool:
    """
    Guarda JSON de forma atómica. Devuelve True si tuvo éxito, False si falló.
    No lanza excepción para no romper la petición HTTP.
    """
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Escritura atómica: tmp en el mismo directorio + replace
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)   # atómico en el mismo filesystem
        except Exception:
            try:
                os.unlink(tmp)
                os.chmod(path, 0o644)
            except OSError:
                pass
            raise
        return True
    except PermissionError as e:
        log.error("Sin permiso para escribir %s: %s", path, e)
        return False
    except Exception as e:
        log.exception("Error guardando %s: %s", path, e)
        return False