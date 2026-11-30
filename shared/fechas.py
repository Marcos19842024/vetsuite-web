# -*- coding: utf-8 -*-
"""Utilidades unificadas de fechas, meses y semanas ISO 8601."""
from __future__ import annotations
from datetime import date, datetime, timedelta
from typing import Any

MESES_ES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]

MESES_CARPETA = [
    f"{i:02d}_{nombre}" for i, nombre in enumerate(MESES_ES, 1)
]


def normalizar_fecha_iso(valor: Any) -> str:
    """Convierte date, datetime, 'DD/MM/YYYY' o 'YYYY-MM-DD...' a 'YYYY-MM-DD'."""
    if valor is None or valor == "":
        return ""
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()

    s = str(valor).strip()
    if not s:
        return ""
    if "T" in s:
        s = s.split("T")[0]
    elif " " in s:
        s = s.split(" ")[0]

    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def iso_a_ddmmyyyy(fecha_str: str | None, separador: str = "/") -> str:
    """'2026-10-15' -> '15/10/2026' (o '15-10-2026')."""
    iso = normalizar_fecha_iso(fecha_str)
    if not iso:
        return str(fecha_str or "").strip()
    d = date.fromisoformat(iso)
    return d.strftime(f"%d{separador}%m{separador}%Y")


def fecha_larga(fecha_str: str | None) -> str:
    """'2026-09-30' -> '30 de septiembre de 2026'."""
    iso = normalizar_fecha_iso(fecha_str)
    if not iso:
        return str(fecha_str or "").strip()
    d = date.fromisoformat(iso)
    return f"{d.day} de {MESES_ES[d.month - 1]} de {d.year}"


def anio_mes_carpeta(fecha_iso: str | None) -> tuple[int, str]:
    """'2026-10-15' -> (2026, '10_octubre'). Fallback: fecha actual."""
    iso = normalizar_fecha_iso(fecha_iso)
    if iso:
        d = date.fromisoformat(iso)
        return d.year, MESES_CARPETA[d.month - 1]
    hoy = date.today()
    return hoy.year, MESES_CARPETA[hoy.month - 1]


# ============================================================
# Semanas ISO 8601 (Lunes -> Domingo)
# ============================================================

def lunes_de(anio: int, semana: int) -> date:
    ene4 = date(anio, 1, 4)
    lunes_sem1 = ene4 - timedelta(days=ene4.weekday())
    return lunes_sem1 + timedelta(weeks=semana - 1)


def dias_de(anio: int, semana: int) -> list[str]:
    l = lunes_de(anio, semana)
    return [(l + timedelta(days=i)).isoformat() for i in range(7)]


def semana_actual() -> tuple[int, int]:
    iso = date.today().isocalendar()
    return iso.year, iso.week


def semana_de_fecha(f: date | str) -> tuple[int, int]:
    if isinstance(f, str):
        f = date.fromisoformat(normalizar_fecha_iso(f))
    iso = f.isocalendar()
    return iso.year, iso.week


def rango_semana_legible(anio: int, semana: int) -> str:
    """'26 oct al 1 nov 2026'."""
    dias = dias_de(anio, semana)
    l = date.fromisoformat(dias[0])
    d = date.fromisoformat(dias[6])
    mes_l = MESES_ES[l.month - 1][:3]
    mes_d = MESES_ES[d.month - 1][:3]
    return f"{l.day} {mes_l} al {d.day} {mes_d} {d.year}"