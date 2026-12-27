import inspect
from fastapi.responses import JSONResponse
from shared.supabase_client import get_supabase
from core.inventarios.conteo_fisico import _SESIONES_MEMORIA, _guardar_codigo_permanente

async def _resolver(obj):
    if inspect.isawaitable(obj):
        return await obj
    return obj

async def publicar_sesion_a_supabase(sesion_id: str):
    sesion = _SESIONES_MEMORIA.get(sesion_id)
    if not sesion:
        return JSONResponse(status_code=404, content={"ok": False, "error": "Sesión no encontrada en memoria."})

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
            for l in sesion["lineas"]
        ]

        for i in range(0, len(payload_lineas), 500):
            await _resolver(sb.table("conteo_lineas").insert(payload_lineas[i:i + 500]).execute())

        return {"ok": True, "mensaje": f"Lista enviada a la App Móvil ({len(payload_lineas)} productos)."}
    except Exception as e:
        return JSONResponse(status_code=500, content={"ok": False, "error": f"Error Supabase: {e}"})

async def sincronizar_desde_supabase(sesion_id: str):
    sesion = _SESIONES_MEMORIA.get(sesion_id)
    if not sesion:
        return JSONResponse(status_code=404, content={"ok": False, "error": "Sesión no encontrada en memoria."})

    try:
        sb = await _resolver(get_supabase())
        res = await _resolver(sb.table("conteo_lineas").select("*").eq("sesion_id", sesion_id).execute())
        remotas = {r["linea_excel"]: r for r in (res.data or [])}

        actualizados = 0
        for l in sesion["lineas"]:
            rem = remotas.get(l["fila_excel"])
            if not rem:
                continue
            if int(rem.get("contado") or 0) == 1:
                l["cantidad_inventario"] = float(rem.get("cantidad_inventario") or 0)
                l["contado"] = 1
                l["diferencia"] = round(l["cantidad_inventario"] - l["stock_inicial"], 2)
                if rem.get("observaciones"):
                    l["observaciones"] = str(rem["observaciones"]).strip()
                cb_rem = str(rem.get("codigo_barras") or "").strip()
                if cb_rem and cb_rem != l["codigo_barras"]:
                    l["codigo_barras"] = cb_rem
                    _guardar_codigo_permanente(l["codigo"], cb_rem)
                actualizados += 1

        return {"ok": True, "mensaje": f"Conteo actualizado desde App Móvil ({actualizados} productos contados)."}
    except Exception as e:
        return JSONResponse(status_code=500, content={"ok": False, "error": f"Error Supabase: {e}"})

async def eliminar_sesion_supabase(sesion_id: str) -> None:
    try:
        sb = await _resolver(get_supabase())
        await _resolver(sb.table("conteo_sesiones").delete().eq("id", sesion_id).execute())
    except Exception:
        pass