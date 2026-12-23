# core/convenios/supabase_convenios.py
"""Sube y mantiene actualizado el PDF del convenio en el bucket 'Documentos/convenios/' de Supabase."""
from __future__ import annotations
import re
from core.convenios.pdf_convenio import generar_pdf_convenio
from shared.db import get_conn
from shared.supabase_client import get_supabase

BUCKET_DOCS = "Documentos"
CARPETA_BUCKET = "convenios"

def _nombre_pdf_convenio(conv: dict) -> str:
    folio = re.sub(r"[^\w\-]", "_", str(conv.get("folio") or f"CONV_{conv['id']}")).strip("_")
    prop = re.sub(r"[^\w\s\-]", "", str(conv.get("propietario") or "CLIENTE")).strip()
    prop = re.sub(r"\s+", "_", prop)[:40].strip("_") or "CLIENTE"
    return f"{folio}_{prop}.pdf"

async def subir_pdf_convenio_supabase(cid: int) -> None:
    """Genera el PDF actualizado del convenio (con sus abonos) y lo sobrescribe en Documentos/convenios/."""
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM convenios WHERE id = ?", (cid,)).fetchone()
        if not row:
            return
        conv = dict(row)
        pagos = [
            dict(p) for p in conn.execute(
                "SELECT * FROM convenios_pagos WHERE convenio_id = ? ORDER BY numero ASC",
                (cid,),
            ).fetchall()
        ]
    finally:
        conn.close()

    # Generar PDF actualizado en memoria (BytesIO) con el estado de pagos al día
    pdf_buf = generar_pdf_convenio(conv, pagos)
    pdf_bytes = pdf_buf.getvalue()

    nombre_archivo = _nombre_pdf_convenio(conv)
    storage_path = f"{CARPETA_BUCKET}/{nombre_archivo}"

    sb = await get_supabase()
    await sb.storage.from_(BUCKET_DOCS).upload(
        storage_path,
        pdf_bytes,
        {"content-type": "application/pdf", "upsert": "true"},
    )

async def eliminar_pdf_convenio_supabase(conv: dict) -> None:
    """Elimina el PDF de Documentos/convenios/ cuando se borra el convenio."""
    nombre_archivo = _nombre_pdf_convenio(conv)
    storage_path = f"{CARPETA_BUCKET}/{nombre_archivo}"
    sb = await get_supabase()
    await sb.storage.from_(BUCKET_DOCS).remove([storage_path])

async def sincronizar_todos_pdfs_convenios() -> int:
    """Sube todos los convenios existentes al bucket Documentos/convenios/."""
    conn = get_conn()
    try:
        ids = [r["id"] for r in conn.execute("SELECT id FROM convenios ORDER BY id ASC").fetchall()]
    finally:
        conn.close()
    for cid in ids:
        await subir_pdf_convenio_supabase(cid)
    return len(ids)