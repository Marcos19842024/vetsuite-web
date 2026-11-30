# -*- coding: utf-8 -*-
"""Helpers de Convenios: folio, búsqueda de ingreso, estado de pagos y seguridad."""
from __future__ import annotations
import datetime
import hashlib

from shared.fechas import fecha_larga
from shared.json_store import guardar_json, leer_json
from shared.rutas import CONVENIOS_ALERTAS_VISTAS, CONVENIOS_CONFIG


def fecha_legible(iso: str) -> str:
    return fecha_larga(iso)


def generar_folio(conn) -> str:
    anio = datetime.date.today().year
    row = conn.execute("SELECT COUNT(*) AS n FROM convenios WHERE folio LIKE ?", (f"CONV-{anio}-%",)).fetchone()
    consec = (row["n"] if row else 0) + 1
    while True:
        folio = f"CONV-{anio}-{consec:04d}"
        if not conn.execute("SELECT 1 FROM convenios WHERE folio=?", (folio,)).fetchone():
            return folio
        consec += 1


def _row_a_ingreso(row) -> dict | None:
    if not row:
        return None
    import json
    try:
        datos = json.loads(row["datos_json"] or "{}")
    except Exception:
        datos = {}
    forma = (datos.get("Forma de pago") or datos.get("forma_pago") or "").upper()
    tarjeta = any(k in forma for k in ("TARJETA", "CRÉDITO", "CREDITO", "DÉBITO", "DEBITO", "TC", "TD"))
    return {
        "id": row["id"],
        "fecha": row["fecha"],
        "folio": row["folio"],
        "folio_fiscal": row["folio_fiscal"] or "",
        "rfc": row["rfc"] or "",
        "total": row["total"] or 0,
        "forma_pago": forma,
        "pagado_con_tarjeta": 1 if tarjeta else 0,
    }


def buscar_ingreso_por_cliente(conn, nombre: str, rfc: str = "") -> dict | None:
    if rfc:
        row = conn.execute(
            "SELECT id, fecha, folio, folio_fiscal, rfc, total, datos_json "
            "FROM ingresos WHERE UPPER(TRIM(rfc)) = UPPER(TRIM(?)) ORDER BY fecha DESC LIMIT 1",
            (rfc,),
        ).fetchone()
        if row:
            return _row_a_ingreso(row)
    if nombre:
        row = conn.execute(
            "SELECT id, fecha, folio, folio_fiscal, rfc, total, datos_json "
            "FROM ingresos WHERE UPPER(TRIM(cliente)) = UPPER(TRIM(?)) ORDER BY fecha DESC LIMIT 1",
            (nombre,),
        ).fetchone()
        if row:
            ing = _row_a_ingreso(row)
            if ing and ing.get("rfc", "").upper() in ("XAXX010101000", "PÚBLICO EN GENERAL", "PUBLICO EN GENERAL"):
                return None
            return ing
    return None


def cargar_alertas_vistas() -> set[int]:
    hoy = datetime.date.today().isoformat()
    data = leer_json(CONVENIOS_ALERTAS_VISTAS, {})
    return {int(k) for k, v in data.items() if v == hoy and str(k).isdigit()}


def marcar_alerta_vista(convenio_id: int) -> None:
    hoy = datetime.date.today().isoformat()
    data = leer_json(CONVENIOS_ALERTAS_VISTAS, {})
    data[str(convenio_id)] = hoy
    guardar_json(CONVENIOS_ALERTAS_VISTAS, data)


def calcular_estado_pago(conn, convenio_id: int) -> dict:
    conv = conn.execute("SELECT monto_total FROM convenios WHERE id=?", (convenio_id,)).fetchone()
    total = float(conv["monto_total"] or 0) if conv else 0.0
    rows = conn.execute("SELECT importe, efectuado FROM convenios_pagos WHERE convenio_id=?", (convenio_id,)).fetchall()
    pagado = sum(float(r["importe"] or 0) for r in rows if r["efectuado"])
    return {
        "total": round(total, 2),
        "pagado": round(pagado, 2),
        "pendiente": round(total - pagado, 2),
        "n_pagos": len(rows),
        "n_pagados": sum(1 for r in rows if r["efectuado"]),
    }


def password_configurada() -> bool:
    cfg = leer_json(CONVENIOS_CONFIG, {})
    return bool(cfg.get("seguridad", {}).get("password_hash"))


def verificar_password(password: str) -> bool:
    cfg = leer_json(CONVENIOS_CONFIG, {})
    h = cfg.get("seguridad", {}).get("password_hash", "")
    if not h:
        return True
    return hashlib.sha256(password.encode()).hexdigest() == h


def convenio_tiene_pagos_efectuados(conn, convenio_id: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM convenios_pagos WHERE convenio_id=? AND efectuado=1 LIMIT 1",
        (convenio_id,),
    ).fetchone() is not None