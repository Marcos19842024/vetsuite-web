# -*- coding: utf-8 -*-
"""Cruce optimizado entre Cuentas por Cobrar y Convenios de Pago."""
from __future__ import annotations
import sqlite3
from core.cuentas_por_cobrar.calculos import normalizar_nombre

ESTADOS_ACTIVOS = ("firmado", "impreso")


def _mapa_convenios_activos(conn: sqlite3.Connection) -> dict[str, dict]:
    rows = conn.execute(
        "SELECT id, folio, propietario, estado FROM convenios WHERE estado IN (?, ?)",
        ESTADOS_ACTIVOS,
    ).fetchall()
    mapa: dict[str, dict] = {}
    for r in rows:
        clave = normalizar_nombre(r["propietario"] or "")
        if clave and clave not in mapa:
            mapa[clave] = dict(r)
    return mapa


def buscar_convenio_activo(conn: sqlite3.Connection, nombre_cliente: str) -> dict | None:
    objetivo = normalizar_nombre(nombre_cliente)
    if not objetivo:
        return None
    return _mapa_convenios_activos(conn).get(objetivo)


def _aplicar_cruce(conn: sqlite3.Connection, cpc_cliente_id: int, conv: dict | None) -> None:
    if conv:
        conn.execute(
            """UPDATE cpc_clientes
               SET es_convenio = 1,
                   convenio_folio = ?,
                   estado = CASE
                       WHEN es_institucional = 1 THEN 'institucional'
                       WHEN es_colaborador = 1 THEN 'colaborador'
                       WHEN estado IN ('pagado', 'cancelado', 'disputa') THEN estado
                       ELSE 'convenio'
                   END
               WHERE id = ?""",
            (conv["folio"], cpc_cliente_id),
        )
    else:
        conn.execute(
            """UPDATE cpc_clientes
               SET es_convenio = 0,
                   convenio_folio = '',
                   estado = CASE
                       WHEN es_institucional = 1 THEN 'institucional'
                       WHEN es_colaborador = 1 THEN 'colaborador'
                       WHEN estado = 'convenio' THEN 'pendiente'
                       ELSE estado
                   END
               WHERE id = ?""",
            (cpc_cliente_id,),
        )


def cruzar_cliente(conn: sqlite3.Connection, cpc_cliente_id: int) -> dict | None:
    row = conn.execute(
        "SELECT id, nombre FROM cpc_clientes WHERE id = ?",
        (cpc_cliente_id,),
    ).fetchone()
    if not row:
        return None

    conv = buscar_convenio_activo(conn, row["nombre"])
    _aplicar_cruce(conn, cpc_cliente_id, conv)
    return conv


def cruzar_todos(conn: sqlite3.Connection) -> dict:
    mapa_conv = _mapa_convenios_activos(conn)
    rows = conn.execute("SELECT id, nombre, es_convenio FROM cpc_clientes").fetchall()

    marcados = desmarcados = 0
    for r in rows:
        conv = mapa_conv.get(normalizar_nombre(r["nombre"] or ""))
        _aplicar_cruce(conn, r["id"], conv)
        if conv and not r["es_convenio"]:
            marcados += 1
        elif not conv and r["es_convenio"]:
            desmarcados += 1

    conn.commit()
    return {"marcados": marcados, "desmarcados": desmarcados, "total": len(rows)}