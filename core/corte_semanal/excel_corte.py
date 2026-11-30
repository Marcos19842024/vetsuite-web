# -*- coding: utf-8 -*-
"""Generador de Excel del Corte Semanal sobre plantilla_semanal.xlsx."""
from __future__ import annotations
from datetime import date
from io import BytesIO
from openpyxl import load_workbook

from shared.fechas import MESES_ES
from shared.rutas import CORTE_SEMANAL_PLANTILLA

TITULO_FILA = {"Baalak": 2, "Prado": 41}

R = {
    "dias":         1,
    "fechas":       2,
    "efectivo_dep": 3,
    "efectivo_cob": 4,
    "td":           5,
    "tc":           6,
    "transf":       7,
    "total_ing":    8,
    "egreso_cab":  11,
    "nomina":      12,
    "gasolina":    13,
    "hemograma":   14,
    "patologia":   15,
    "varios":      16,
    "servicios":   17,
    "capacitacion":18,
    "total_egr":   19,
    "pc_cab":      22,
    "pc_inicio":   23,
    "pc_fin":      34,
    "total_pc":    35,
    "obs":         37,
}

COL_LUNES = 3  # Columna C

POR_COBRAR_KEYS = [
    "colaboradores", "clientes_tienda", "clientes_cirugia",
    "clientes_hospitalizacion", "clientes_estetica", "clientes_farmacia",
    "clientes_consulta", "clientes_laboratorio", "clientes_rayos_x",
    "clientes_pension", "tratamiento", "transporte",
]


def _fila(sucursal: str, clave: str) -> int:
    return TITULO_FILA[sucursal] + R[clave]


def _escribir_valor(ws, fila: int, col: int, valor) -> None:
    if valor is None or valor == "":
        return
    celda = ws.cell(row=fila, column=col)
    s = str(valor).strip()
    if "+" in s:
        celda.value = "=" + s
    else:
        try:
            celda.value = float(s)
        except ValueError:
            celda.value = s


def _escribir_bloque(ws, sucursal: str, dias: list[str], datos_por_dia: dict) -> None:
    for i, fecha in enumerate(dias):
        col = COL_LUNES + i
        d = datos_por_dia.get(fecha, {})

        _escribir_valor(ws, _fila(sucursal, "efectivo_dep"), col, d.get("efectivo_depositado"))
        _escribir_valor(ws, _fila(sucursal, "td"),           col, d.get("tarjeta_debito"))
        _escribir_valor(ws, _fila(sucursal, "tc"),           col, d.get("tarjeta_credito"))
        _escribir_valor(ws, _fila(sucursal, "transf"),       col, d.get("transferencia"))

        _escribir_valor(ws, _fila(sucursal, "nomina"),       col, d.get("nomina_efectivo"))
        _escribir_valor(ws, _fila(sucursal, "gasolina"),     col, d.get("gasolina"))
        _escribir_valor(ws, _fila(sucursal, "hemograma"),    col, d.get("hemograma"))
        _escribir_valor(ws, _fila(sucursal, "patologia"),    col, d.get("patologia"))
        _escribir_valor(ws, _fila(sucursal, "varios"),       col, d.get("varios"))
        _escribir_valor(ws, _fila(sucursal, "servicios"),    col, d.get("servicios"))
        _escribir_valor(ws, _fila(sucursal, "capacitacion"), col, d.get("capacitacion"))

        pc = d.get("por_cobrar", {})
        for idx, key in enumerate(POR_COBRAR_KEYS):
            _escribir_valor(ws, _fila(sucursal, "pc_inicio") + idx, col, pc.get(key))

        obs = d.get("observaciones")
        if obs:
            ws.cell(row=_fila(sucursal, "obs"), column=col, value=obs)


def nombre_hoja(dias: list[str]) -> str:
    d1 = date.fromisoformat(dias[0])
    d7 = date.fromisoformat(dias[6])
    return f"Sem del {d1.day:02d} al {d7.day:02d}"


def nombre_archivo(dias: list[str]) -> str:
    d1 = date.fromisoformat(dias[0])
    mes = MESES_ES[d1.month - 1].capitalize()
    return f"Semanal Baalak-Prado {mes}.xlsx"


def generar_excel(anio: int, semana: int, dias: list[str], datos: dict) -> BytesIO:
    if not CORTE_SEMANAL_PLANTILLA.exists():
        raise FileNotFoundError(
            f"Falta la plantilla en {CORTE_SEMANAL_PLANTILLA}. "
            "Copia tu Excel original ahí como 'plantilla_semanal.xlsx'."
        )

    wb = load_workbook(CORTE_SEMANAL_PLANTILLA)
    ws = wb.active
    assert ws is not None
    ws.title = nombre_hoja(dias)

    for sucursal in ("Baalak", "Prado"):
        for clave in ("fechas", "egreso_cab", "pc_cab"):
            fila = _fila(sucursal, clave)
            for i, fecha_iso in enumerate(dias):
                celda = ws.cell(row=fila, column=COL_LUNES + i)
                try:
                    celda.value = date.fromisoformat(fecha_iso) # type: ignore
                except ValueError:
                    celda.value = fecha_iso # type: ignore
        _escribir_bloque(ws, sucursal, dias, datos.get(sucursal, {}))

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf