from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, Request, UploadFile, File, Query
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
from core.inventarios.config import obtener_config, guardar_config
from core.inventarios.excel_pedido import generar_excel_pedido

router = APIRouter(prefix="/inventarios", tags=["Inventarios"])


@router.get("", response_class=HTMLResponse)
async def vista_inventarios(
    request: Request,
    sucursal: str = Query("todas"),
    horizonte: int = Query(15),
):
    horizonte = 30 if horizonte == 30 else 15
    data = calcular_inteligencia_inventario(sucursal=sucursal, horizonte_dias=horizonte)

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
            "ultimos_movs": ultimos_movs,
        },
    )


@router.post("/importar")
async def importar_excel_diario(archivo: UploadFile = File(...)):
    ext = Path(archivo.filename or "").suffix.lower()
    if ext not in (".xlsx", ".xls", ".csv"):
        return JSONResponse(
            status_code=400,
            content={"ok": False, "error": "Formato inválido. Sube el Excel (.xlsx) o CSV de QVET."},
        )

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = INVENTARIOS_DIR / f"ventas_{stamp}{ext}"
    contenido = await archivo.read()
    destino.write_bytes(contenido)

    res = importar_detalle_ventas(destino)
    return {
        "ok": True,
        "mensaje": (
            f"Importados {res['insertados']} productos nuevos "
            f"({res['duplicados']} ya existían, {res['servicios_omitidos']} servicios omitidos)."
        ),
        "detalle": res,
    }


@router.get("/api/producto-detalle")
async def api_producto_detalle(producto: str, sucursal: str = "todas"):
    return {"ok": True, **obtener_detalle_producto(producto, sucursal)}


@router.post("/api/config")
async def api_guardar_config(request: Request):
    payload = await request.json()
    cfg = guardar_config(payload)
    return {"ok": True, "mensaje": "Parámetros de stock óptimo guardados.", "config": cfg}


@router.get("/exportar-excel")
async def exportar_excel_pedido(sucursal: str = "todas", horizonte: int = 15):
    horizonte = 30 if horizonte == 30 else 15
    data = calcular_inteligencia_inventario(sucursal=sucursal, horizonte_dias=horizonte)
    xls_bytes = generar_excel_pedido(data["sugerencias"], horizonte, sucursal)
    fecha_str = datetime.now().strftime("%Y-%m-%d")
    nombre = f"Pedido_Sugerido_{horizonte}dias_{sucursal}_{fecha_str}.xlsx"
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