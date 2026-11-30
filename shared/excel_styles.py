# -*- coding: utf-8 -*-
"""Estilos y utilidades compartidas para generación de Excel con openpyxl."""
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

THIN = Side(border_style="thin", color="808080")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

CENTRO = Alignment(horizontal="center", vertical="center", wrap_text=True)
DERECHA = Alignment(horizontal="right", vertical="center")
IZQUIERDA = Alignment(horizontal="left", vertical="center")

BOLD_WHITE = Font(bold=True, color="FFFFFF", size=11)
BOLD_DARK = Font(bold=True, color="000000", size=10)
FUENTE_NORMAL = Font(size=10)
FUENTE_LINK = Font(color="0563C1", underline="single", size=10)

FILL_HEADER_AZUL = PatternFill("solid", fgColor="206BC4")
FILL_HEADER_VERDE = PatternFill("solid", fgColor="1F4E3D")
FILL_HEADER_PPD = PatternFill("solid", fgColor="2E5A88")
FILL_TOTAL = PatternFill("solid", fgColor="FFD966")

FORMATO_MONEDA = '"$"#,##0.00'
FORMATO_FECHA = "DD/MM/YYYY"


def estilizar_encabezado(ws, fila: int = 1, fill: PatternFill = FILL_HEADER_AZUL) -> None:
    for cell in ws[fila]:
        cell.font = BOLD_WHITE
        cell.fill = fill
        cell.alignment = CENTRO
        cell.border = BORDER


def autoajustar_columnas(ws, min_ancho: int = 10, max_ancho: int = 42) -> None:
    for col in ws.columns:
        letra = get_column_letter(col[0].column)
        largo = max((len(str(c.value or "")) for c in col), default=min_ancho)
        ws.column_dimensions[letra].width = min(max(largo + 3, min_ancho), max_ancho)