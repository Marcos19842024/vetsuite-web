# -*- coding: utf-8 -*-
"""Lectura y escritura atómica y thread-safe de archivos JSON."""
from __future__ import annotations
import copy
import json
import os
import tempfile
from pathlib import Path
from threading import Lock
from typing import Any

_LOCKS: dict[str, Lock] = {}
_MASTER_LOCK = Lock()


def _lock_para(ruta: Path) -> Lock:
    clave = str(ruta.resolve())
    with _MASTER_LOCK:
        if clave not in _LOCKS:
            _LOCKS[clave] = Lock()
        return _LOCKS[clave]


def leer_json(ruta: Path | str, default: Any = None) -> Any:
    """Lee un JSON devolviendo una copia profunda de `default` si no existe o falla."""
    p = Path(ruta)
    with _lock_para(p):
        if not p.exists():
            return copy.deepcopy(default)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(default, dict) and isinstance(data, dict):
                base = copy.deepcopy(default)
                base.update(data)
                return base
            return data
        except Exception:
            return copy.deepcopy(default)


def guardar_json(ruta: Path | str, data: Any) -> bool:
    """Escribe un JSON de forma atómica (archivo temporal + os.replace)."""
    p = Path(ruta)
    with _lock_para(p):
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            dir=str(p.parent), prefix=f".{p.name}.", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2, default=str)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, p)
            return True
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            return False


def borrar_archivo(ruta: Path | str) -> bool:
    p = Path(ruta)
    with _lock_para(p):
        try:
            if p.exists():
                p.unlink()
            return True
        except OSError:
            return False