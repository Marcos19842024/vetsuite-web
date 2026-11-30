# -*- coding: utf-8 -*-
"""Constructor genérico de árboles jerárquicos (Año -> Mes -> ...) para modales."""
from __future__ import annotations
from typing import Callable, Iterable


def _nuevo_nodo(metricas_base: dict[str, float]) -> dict:
    return {"n": 0, **{k: 0.0 for k in metricas_base}, "hijos": {}}


def _sumar_metricas(nodo: dict, delta: dict[str, float]) -> None:
    nodo["n"] += 1
    for k, v in delta.items():
        nodo[k] = round(nodo.get(k, 0.0) + float(v or 0.0), 2)


def construir_arbol(
    filas: Iterable,
    extractor_ruta: Callable[[dict], list[str] | None],
    extractor_metricas: Callable[[dict], dict[str, float]] | None = None,
) -> dict:
    """
    Construye un árbol recursivo compatible con VetUI.renderizarArbol:
    {
        "n": 10,
        "total": 1500.0,
        "hijos": {
            "2026": {
                "n": 10,
                "total": 1500.0,
                "hijos": { ... }
            }
        }
    }
    """
    if extractor_metricas is None:
        extractor_metricas = lambda r: {"total": float(r.get("total") or 0)}

    raiz: dict | None = None

    for fila in filas:
        r = dict(fila)
        ruta = extractor_ruta(r)
        if not ruta:
            continue

        metricas = extractor_metricas(r)
        if raiz is None:
            raiz = _nuevo_nodo(metricas)

        _sumar_metricas(raiz, metricas)
        actual = raiz
        for clave in ruta:
            clave_str = str(clave)
            if clave_str not in actual["hijos"]:
                actual["hijos"][clave_str] = _nuevo_nodo(metricas)
            actual = actual["hijos"][clave_str]
            _sumar_metricas(actual, metricas)

    return raiz or {"n": 0, "total": 0.0, "hijos": {}}