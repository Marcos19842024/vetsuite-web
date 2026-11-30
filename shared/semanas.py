# -*- coding: utf-8 -*-
"""Control unificado de semanas ISO 8601 (abierta/cerrada) en SQLite."""
from __future__ import annotations
from datetime import date
import sqlite3
from fastapi import HTTPException

from shared.fechas import (
    dias_de,
    normalizar_fecha_iso,
    rango_semana_legible,
    semana_actual,
    semana_de_fecha,
)

TABLAS_SEMANAS_VALIDAS = {"cortes_semanas", "servicios_semanas"}


def asegurar_semana(conn: sqlite3.Connection, tabla: str, anio: int, semana: int) -> dict:
    if tabla not in TABLAS_SEMANAS_VALIDAS:
        raise ValueError(f"Tabla de semanas inválida: {tabla}")

    row = conn.execute(
        f"SELECT * FROM {tabla} WHERE anio=? AND semana=?",
        (anio, semana),
    ).fetchone()
    if row:
        return dict(row)

    dias = dias_de(anio, semana)
    conn.execute(
        f"INSERT INTO {tabla} (anio, semana, desde, hasta, estado) VALUES (?, ?, ?, ?, 'abierta')",
        (anio, semana, dias[0], dias[6]),
    )
    conn.commit()
    row = conn.execute(
        f"SELECT * FROM {tabla} WHERE anio=? AND semana=?",
        (anio, semana),
    ).fetchone()
    return dict(row)


def verificar_semana_abierta(conn: sqlite3.Connection, tabla: str, fecha_iso: str) -> dict:
    """Devuelve la fila de la semana si está abierta, o lanza HTTPException 409 si está cerrada."""
    iso = normalizar_fecha_iso(fecha_iso)
    if not iso:
        raise HTTPException(400, "Fecha inválida")
    anio, semana = semana_de_fecha(date.fromisoformat(iso))
    meta = asegurar_semana(conn, tabla, anio, semana)
    if meta.get("estado") == "cerrada":
        raise HTTPException(
            409,
            f"La semana {anio}-W{semana:02d} está cerrada. Reábrela para modificar.",
        )
    return meta