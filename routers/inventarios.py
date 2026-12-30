from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, Request, UploadFile, File, Query, Form
from fastapi.responses import HTMLResponse, JSONResponse, Response

from shared.templates_shared import templates
from shared.rutas import INVENTARIOS_DIR
from shared.db import get_conn
from shared.whatsapp import construir_url_wa
from core.inventarios.parser_ventas import importar_detalle_ventas
from core.inventarios.analisis_demanda import (
    calcular_inteligencia_inventario,
    obtener_detalle_producto,
)
from core.inventarios.config import guardar_config
from core.inventarios.excel_pedido import generar_excel_pedido
from core.inventarios.conteo_fisico import (
    crear_sesion_conteo,
    obtener_datos_sesion,
    registrar_escaneo,
    actualizar_linea_conteo,
    exportar_excel_qvet_conteo,
    cerrar_y_limpiar_sesion
)
from core.inventarios.conteo_supabase import (
    publicar_sesion_a_supabase,
    sincronizar_desde_supabase,
    eliminar_sesion_supabase,
)

router = APIRouter(prefix="/inventarios", tags=["Inventarios"])

@router.get("", response_class=HTMLResponse)
async def vista_inventarios(
    request: Request,
    sucursal: str = Query("todas"),
    horizonte: int = Query(15),
    sesion_id: str | None = Query(None),
):
    horizonte = 30 if horizonte == 30 else 15
    data = calcular_inteligencia_inventario(sucursal=sucursal, horizonte_dias=horizonte)
    conteo = obtener_datos_sesion(sesion_id) # type: ignore

    with get_conn() as conn:
        ultimos_movs = conn.execute(
            """
            SELECT fecha, sucursal, cliente, mascota, producto, familia, subfamilia, cantidad, total_importe
            FROM inv_ventas_crudas
            ORDER BY fecha DESC, id DESC
            LIMIT 250
            """
        ).fetchall()

    return templates.TemplateResponse(
        "inventarios.html",
        {
            "request": request,
            "sucursal_activa": sucursal,
            "horizonte": horizonte,
            "data": data,
            "conteo": conteo,
            "ultimos_movs": ultimos_movs,
        },
    )

@router.post("/importar")
async def importar_excel_diario(archivo: UploadFile = File(...)):
    ext = Path(archivo.filename or "").suffix.lower()
    if ext not in (".xlsx", ".xls", ".csv"):
        return JSONResponse(status_code=400, content={"ok": False, "error": "Sube el Excel (.xlsx) o CSV de QVET."})

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = INVENTARIOS_DIR / f"ventas_{stamp}{ext}"
    destino.write_bytes(await archivo.read())

    res = importar_detalle_ventas(destino)
    return {
        "ok": True,
        "mensaje": f"Importados {res['insertados']} productos nuevos ({res['duplicados']} ya existían, {res['servicios_omitidos']} servicios omitidos).",
        "detalle": res,
    }

@router.get("/api/producto-detalle")
async def api_producto_detalle(producto: str, sucursal: str = "todas"):
    return {"ok": True, **obtener_detalle_producto(producto, sucursal)}

@router.post("/api/config")
async def api_guardar_config(request: Request):
    cfg = guardar_config(await request.json())
    return {"ok": True, "mensaje": "Parámetros de stock óptimo guardados.", "config": cfg}

@router.get("/exportar-excel")
async def exportar_excel_pedido(sucursal: str = "todas", horizonte: int = 15):
    horizonte = 30 if horizonte == 30 else 15
    data = calcular_inteligencia_inventario(sucursal=sucursal, horizonte_dias=horizonte)
    xls_bytes = generar_excel_pedido(data["sugerencias"], horizonte, sucursal)
    nombre = f"Pedido_Sugerido_{horizonte}dias_{sucursal}_{datetime.now().strftime('%Y-%m-%d')}.xlsx"
    return Response(
        content=xls_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )

@router.get("/api/whatsapp-recompra")
async def api_whatsapp_recompra(cliente: str, telefono: str, mascota: str, item: str):
    nombre_corto = cliente.split()[0].title() if cliente else "cliente"
    texto = (
        f"Hola {nombre_corto}, te saludamos de Clínica Veterinaria Baalak 🐾. "
        f"Vemos que pronto podría terminarse el producto *{item}* para {mascota or 'tu mascota'}. "
        f"¿Gustas que te apartemos uno para que no te quedes sin él?"
    )
    url = construir_url_wa(telefono, texto)
    if not url:
        return JSONResponse(status_code=400, content={"ok": False, "error": "Teléfono inválido"})
    return {"ok": True, "url": url}

@router.post("/conteo/nueva-sesion")
async def nueva_sesion_conteo(
    archivo: UploadFile = File(...),
    sucursal: str = Form("baalak"),
    nombre: str = Form(""),
    responsable: str = Form(""),
):
    ext = Path(archivo.filename or "").suffix.lower()
    if ext not in (".xlsx", ".xls"):
        return JSONResponse(status_code=400, content={"ok": False, "error": "Sube el archivo .xlsx exportado de QVET."})

    tmp = INVENTARIOS_DIR / f"upload_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}{ext}"
    tmp.write_bytes(await archivo.read())
    try:
        sesion_id = crear_sesion_conteo(tmp, nombre, sucursal, responsable)
        return {"ok": True, "sesion_id": sesion_id, "mensaje": "Lista cargada en memoria."}
    except Exception as e:
        return JSONResponse(status_code=500, content={"ok": False, "error": f"Error al leer Excel: {e}"})
    finally:
        tmp.unlink(missing_ok=True)

@router.post("/conteo/escanear")
async def api_conteo_escanear(request: Request):
    body = await request.json()
    return registrar_escaneo(
        sesion_id=str(body["sesion_id"]),
        query=str(body.get("query", "")),
        multiplicador=float(body.get("multiplicador", 1)),
    )

@router.post("/conteo/linea/{linea_id}")
async def api_conteo_actualizar_linea(linea_id: int, request: Request):
    body = await request.json()
    return actualizar_linea_conteo(
        sesion_id=str(body["sesion_id"]),
        linea_id=linea_id,
        cantidad=body.get("cantidad"),
        sumar=body.get("sumar"),
        lote=body.get("lote"),
        caducidad=body.get("caducidad"),
        observaciones=body.get("observaciones"),
        vincular_cb=body.get("vincular_cb"),
    )

@router.get("/conteo/{sesion_id}/exportar")
async def descargar_excel_conteo(sesion_id: str):
    xls_bytes, nombre = exportar_excel_qvet_conteo(sesion_id)
    return Response(
        content=xls_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )

@router.delete("/conteo/{sesion_id}")
async def api_cerrar_sesion_conteo(sesion_id: str):
    cerrar_y_limpiar_sesion(sesion_id)
    await eliminar_sesion_supabase(sesion_id)
    return {"ok": True, "mensaje": "Lista eliminada de memoria. Catálogo de códigos conservado."}

@router.post("/conteo/{sesion_id}/enviar-app")
async def api_enviar_conteo_app(sesion_id: str):
    return await publicar_sesion_a_supabase(sesion_id)

@router.post("/conteo/{sesion_id}/traer-app")
async def api_traer_conteo_app(sesion_id: str):
    return await sincronizar_desde_supabase(sesion_id)