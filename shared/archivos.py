# -*- coding: utf-8 -*-
"""Operaciones de archivos en disco sin duplicación y con protección anti path-traversal."""
from __future__ import annotations
import shutil
from datetime import datetime
from pathlib import Path

from shared.rutas import UPLOADS_DIR


def mover_con_sufijo(origen: Path | str | None, carpeta_destino: Path, nombre_final: str | None = None) -> Path | None:
    """Mueve un archivo a `carpeta_destino`. Si ya existe, añade _1, _2..."""
    if not origen:
        return None
    src = Path(origen)
    if not src.exists():
        return None

    carpeta_destino.mkdir(parents=True, exist_ok=True)
    nombre = nombre_final or src.name
    base = Path(nombre).stem
    ext = Path(nombre).suffix

    target = carpeta_destino / f"{base}{ext}"
    contador = 1
    while target.exists():
        target = carpeta_destino / f"{base}_{contador}{ext}"
        contador += 1

    shutil.move(str(src), str(target))
    return target


def escribir_error_al_lado(ruta_archivo: Path | None, mensaje_error: str) -> None:
    if not ruta_archivo or not mensaje_error:
        return
    ruta_archivo.with_suffix(".error.txt").write_text(
        f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\nError: {mensaje_error}\n",
        encoding="utf-8",
    )


def limpiar_directorio(carpeta: Path, borrar_raiz: bool = False) -> tuple[int, int]:
    """Borra todos los archivos y subcarpetas vacías dentro de `carpeta`."""
    if not carpeta.exists():
        return 0, 0
    archivos = 0
    carpetas = 0
    for f in list(carpeta.rglob("*")):
        if f.is_file():
            try:
                f.unlink()
                archivos += 1
            except OSError:
                pass
    for d in sorted(carpeta.rglob("*"), reverse=True):
        if d.is_dir():
            try:
                if not any(d.iterdir()):
                    d.rmdir()
                    carpetas += 1
            except OSError:
                pass
    if borrar_raiz:
        try:
            if not any(carpeta.iterdir()):
                carpeta.rmdir()
        except OSError:
            pass
    return archivos, carpetas


def resolver_path_seguro(ruta_relativa: str, raiz: Path = UPLOADS_DIR) -> Path | None:
    """Valida que la ruta esté estrictamente dentro de `raiz`."""
    if not ruta_relativa:
        return None
    limpia = ruta_relativa.replace("\\", "/").lstrip("/")
    if ".." in limpia.split("/"):
        return None
    candidato = (raiz / limpia).resolve()
    try:
        candidato.relative_to(raiz.resolve())
    except ValueError:
        return None
    return candidato if candidato.is_file() else None