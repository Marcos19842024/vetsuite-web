import inspect
from fastapi.responses import JSONResponse
from shared.db import get_conn
from shared.supabase_client import get_supabase
from core.inventarios.conteo_fisico import _guardar_codigo_permanente

async def _resolver(obj):
    if inspect.isawaitable(obj):
        return await obj
    return obj

async def publicar_sesion_a_supabase(sesion_id: str):
    with get_conn() as conn:
        sesion = conn.execute("SELECT * FROM inv_conteo_sesiones WHERE id = ?", (sesion_id,)).fetchone()
        if not sesion:
            return JSONResponse(status_code=404, content={"ok": False, "error": "Sesión no encontrada."})
        lineas = conn.execute(
            "SELECT * FROM inv_conteo_lineas WHERE sesion_id = ? ORDER BY fila_excel ASC",
            (sesion_id,),
        ).fetchall()

    try:
        sb = await _resolver(get_supabase())
        await _resolver(sb.table("conteo_sesiones").delete().eq("id", sesion_id).execute())

        await _resolver(sb.table("conteo_sesiones").insert({
            "id": sesion["id"],
            "nombre": sesion["nombre"],
            "sucursal": sesion["sucursal"],
        }).execute())

        payload_lineas = [
            {
                "sesion_id": sesion_id,
                "linea_excel": l["fila_excel"],
                "codigo": l["codigo"],
                "codigo_barras": l["codigo_barras"],
                "descripcion": l["descripcion"],
                "lote": l["lote"],
                "caducidad": l["caducidad"],
                "stock_inicial": l["stock_inicial"],
                "cantidad_inventario": l["cantidad_inventario"],
                "contado": l["contado"],
                "observaciones": l["observaciones"],
            }
            for l in lineas
        ]

        for i in range(0, len(payload_lineas), 500):
            await _resolver(sb.table("conteo_lineas").insert(payload_lineas[i:i + 500]).execute())

        return {"ok": True, "mensaje": f"Lista enviada a la App Móvil ({len(payload_lineas)} productos)."}
    except Exception as e:
        return JSONResponse(status_code=500, content={"ok": False, "error": f"Error Supabase: {e}"})

async def sincronizar_desde_supabase(sesion_id: str):
    try:
        sb = await _resolver(get_supabase())
        res = await _resolver(sb.table("conteo_lineas").select("*").eq("sesion_id", sesion_id).eq("contado", 1).execute())
        remotas = res.data or []

        if not remotas:
            res_alt = await _resolver(sb.table("conteo_lineas").select("*").eq("contado", 1).execute())
            remotas = res_alt.data or []

        actualizados = 0
        with get_conn() as conn:
            for rem in remotas:
                cod = str(rem.get("codigo") or "").strip()
                lote = str(rem.get("lote") or "").strip()
                fila_ex = int(rem.get("linea_excel") or 0)

                row = conn.execute(
                    "SELECT * FROM inv_conteo_lineas WHERE sesion_id = ? AND fila_excel = ? AND codigo = ?",
                    (sesion_id, fila_ex, cod),
                ).fetchone()
                if not row:
                    row = conn.execute(
                        "SELECT * FROM inv_conteo_lineas WHERE sesion_id = ? AND codigo = ? AND lote = ?",
                        (sesion_id, cod, lote),
                    ).fetchone()
                if not row:
                    row = conn.execute(
                        "SELECT * FROM inv_conteo_lineas WHERE sesion_id = ? AND codigo = ?",
                        (sesion_id, cod),
                    ).fetchone()
                if not row:
                    continue

                cant = float(rem.get("cantidad_inventario") or 0)
                dif = round(cant - float(row["stock_inicial"]), 2)
                obs = str(rem.get("observaciones") or row["observaciones"] or "").strip()
                cb_rem = str(rem.get("codigo_barras") or row["codigo_barras"] or "").strip()

                if cb_rem and cb_rem != row["codigo_barras"]:
                    _guardar_codigo_permanente(row["codigo"], cb_rem)

                conn.execute(
                    """
                    UPDATE inv_conteo_lineas
                    SET cantidad_inventario = ?, diferencia = ?, contado = 1,
                        observaciones = ?, codigo_barras = ?
                    WHERE id = ?
                    """,
                    (cant, dif, obs, cb_rem, row["id"]),
                )
                actualizados += 1

        return {"ok": True, "mensaje": f"Conteo sincronizado desde App Móvil ({actualizados} productos contados)."}
    except Exception as e:
        return JSONResponse(status_code=500, content={"ok": False, "error": f"Error Supabase: {e}"})

async def eliminar_sesion_supabase(sesion_id: str) -> None:
    try:
        sb = await _resolver(get_supabase())
        await _resolver(sb.table("conteo_lineas").delete().eq("sesion_id", sesion_id).execute())
        await _resolver(sb.table("conteo_sesiones").delete().eq("id", sesion_id).execute())

        # Si ya no quedan sesiones abiertas en SQLite local, limpia cualquier sesión huérfana previa en Supabase
        with get_conn() as conn:
            restantes = conn.execute("SELECT COUNT(*) FROM inv_conteo_sesiones").fetchone()[0]
        if restantes == 0:
            await _resolver(sb.table("conteo_lineas").delete().neq("sesion_id", "").execute())
            await _resolver(sb.table("conteo_sesiones").delete().neq("id", "").execute())
    except Exception:
        pass