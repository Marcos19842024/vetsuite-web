# -*- coding: utf-8 -*-
"""Cruce optimizado entre Cuentas por Cobrar y Convenios de Pago."""
from __future__ import annotations
from difflib import SequenceMatcher
import sqlite3
from core.cuentas_por_cobrar.calculos import normalizar_nombre

ESTADOS_ACTIVOS = ("firmado", "impreso")


def _tokens_nombre(nombre: str) -> set[str]:
    norm = normalizar_nombre(nombre)
    return {p for p in norm.split() if len(p) >= 3}


def _cargar_convenios_activos(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT id, folio, propietario, id_cliente, estado FROM convenios WHERE estado IN (?, ?)",
        ESTADOS_ACTIVOS,
    ).fetchall()
    resultado = []
    for r in rows:
        d = dict(r)
        norm = normalizar_nombre(d.get("propietario") or "")
        d["_norm"] = norm
        d["_tokens"] = _tokens_nombre(d.get("propietario") or "")
        d["_sorted"] = " ".join(sorted(norm.split()))
        d["_id_cli"] = str(d.get("id_cliente") or "").strip()
        resultado.append(d)
    return resultado


def _encontrar_match(convenios: list[dict], nombre_cliente: str, idcliente_qvet: str = "") -> dict | None:
    idq = str(idcliente_qvet or "").strip()
    if idq:
        for c in convenios:
            if c["_id_cli"] and c["_id_cli"] == idq:
                return c

    objetivo = normalizar_nombre(nombre_cliente)
    if not objetivo:
        return None

    # 1. Coincidencia exacta normalizada
    for c in convenios:
        if c["_norm"] == objetivo:
            return c

    # 2. Coincidencia por tokens o similitud alta (>= 82% con palabras ordenadas, tolera RUBY/RUBI y apellidos invertidos)
    toks_cli = _tokens_nombre(nombre_cliente)
    sorted_cli = " ".join(sorted(objetivo.split()))

    for c in convenios:
        toks_conv = c["_tokens"]
        if len(toks_cli) >= 2 and len(toks_conv) >= 2:
            if toks_conv.issubset(toks_cli) or toks_cli.issubset(toks_conv):
                return c
            comunes = len(toks_cli & toks_conv)
            min_len = min(len(toks_cli), len(toks_conv))
            if min_len >= 3 and comunes / min_len >= 0.75:
                return c
        if SequenceMatcher(None, sorted_cli, c["_sorted"]).ratio() >= 0.85:
            return c

    return None


def buscar_convenio_activo(conn: sqlite3.Connection, nombre_cliente: str, idcliente_qvet: str = "") -> dict | None:
    return _encontrar_match(_cargar_convenios_activos(conn), nombre_cliente, idcliente_qvet)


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
        "SELECT id, nombre, idcliente_qvet FROM cpc_clientes WHERE id = ?",
        (cpc_cliente_id,),
    ).fetchone()
    if not row:
        return None

    conv = buscar_convenio_activo(conn, row["nombre"], row["idcliente_qvet"])
    _aplicar_cruce(conn, cpc_cliente_id, conv)
    return conv


def cruzar_todos(conn: sqlite3.Connection) -> dict:
    convenios = _cargar_convenios_activos(conn)
    rows = conn.execute("SELECT id, nombre, idcliente_qvet, es_convenio FROM cpc_clientes").fetchall()

    marcados = desmarcados = 0
    for r in rows:
        conv = _encontrar_match(convenios, r["nombre"] or "", r["idcliente_qvet"] or "")
        _aplicar_cruce(conn, r["id"], conv)
        if conv and not r["es_convenio"]:
            marcados += 1
        elif not conv and r["es_convenio"]:
            desmarcados += 1

    conn.commit()
    return {"marcados": marcados, "desmarcados": desmarcados, "total": len(rows)}