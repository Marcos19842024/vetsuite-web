# routers/costos_servicios.py
"""Router para el cálculo y edición de costos operativos de Transporte y Estética."""
from __future__ import annotations
from copy import deepcopy
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
import datetime
import io
from openpyxl import Workbook

from core.costos_servicios.calculos import (
    DEFAULT_CONFIG,
    calcular_estetica,
    calcular_transporte,
    cargar_config,
    guardar_config,
    generar_payload_supabase
)
from shared.templates_shared import templates
from shared.excel_styles import FORMATO_MONEDA, autoajustar_columnas, estilizar_encabezado
from shared.supabase_client import get_supabase

router = APIRouter(prefix="/costos_servicios", tags=["costos servicios"])

def _num(val, default=0.0) -> float:
    if val is None or val == "":
        return default
    try:
        return float(str(val).replace(",", "").strip())
    except (TypeError, ValueError):
        return default


@router.get("", response_class=HTMLResponse)
def index(request: Request):
    cfg = cargar_config()
    res_transporte = calcular_transporte(cfg["transporte"])
    res_estetica = calcular_estetica(cfg["estetica"])
    return templates.TemplateResponse(
        "costos_servicios.html",
        {
            "request": request,
            "cfg": cfg,
            "res_t": res_transporte,
            "res_e": res_estetica,
        },
    )


@router.post("/guardar")
async def guardar(request: Request):
    data = await request.json()
    cfg = cargar_config()

    if isinstance(data.get("transporte"), dict):
        t_in = data["transporte"]
        if isinstance(t_in.get("zonas"), list) and len(t_in["zonas"]) > 0:
            zonas_limpias = []
            for z in t_in["zonas"]:
                if not isinstance(z, dict):
                    continue
                zid = str(z.get("zona_id") or "").strip()
                if not zid:
                    continue
                pm_raw = z.get("precio_manual")
                pm_val = int(round(_num(pm_raw))) if pm_raw not in (None, "", 0, "0") else None # type: ignore
                zonas_limpias.append({
                    "zona_id": zid,
                    "nombre": str(z.get("nombre") or zid).strip(),
                    "km_ida_vuelta": _num(z.get("km_ida_vuelta"), 8.0), # type: ignore
                    "fuera_horario": bool(z.get("fuera_horario")),
                    "precio_manual": pm_val,
                })
            if zonas_limpias:
                cfg["transporte"]["zonas"] = zonas_limpias

        for k in cfg["transporte"]:
            if k == "zonas":
                continue
            if k in t_in:
                cfg["transporte"][k] = bool(t_in[k]) if k == "incluir_iva" else _num(t_in[k], cfg["transporte"][k]) # type: ignore

    if isinstance(data.get("estetica"), dict):
        e_in = data["estetica"]
        for k in cfg["estetica"]:
            if k == "tallas" and isinstance(e_in.get("tallas"), list):
                nuevas = []
                for idx, orig in enumerate(cfg["estetica"]["tallas"]):
                    item = e_in["tallas"][idx] if idx < len(e_in["tallas"]) else {}
                    nuevas.append({
                        "clave": orig["clave"],
                        "nombre": (item.get("nombre") or orig["nombre"]).strip(),
                        "minutos": float(item.get("minutos") or orig["minutos"]),
                        "ml_shampoo": float(item.get("ml_shampoo") or orig["ml_shampoo"]),
                        "ml_acond": float(item.get("ml_acond") or orig["ml_acond"]),
                    })
                cfg["estetica"]["tallas"] = nuevas
            elif k in e_in:
                if k == "incluir_iva":
                    cfg["estetica"][k] = bool(e_in[k])
                else:
                    try:
                        cfg["estetica"][k] = float(e_in[k])
                    except (TypeError, ValueError):
                        pass

    guardar_config(cfg)
    return JSONResponse({
        "ok": True,
        "transporte": calcular_transporte(cfg["transporte"]),
        "estetica": calcular_estetica(cfg["estetica"]),
    })


@router.post("/restaurar")
async def restaurar():
    cfg = deepcopy(DEFAULT_CONFIG)
    guardar_config(cfg)
    return JSONResponse({"ok": True})


@router.get("/excel")
def exportar_excel():
    cfg = cargar_config()
    t = cfg["transporte"]
    e = cfg["estetica"]
    res_t = calcular_transporte(t)
    res_e = calcular_estetica(e)

    wb = Workbook()

    # ---------- Hoja 1: Transporte ----------
    ws1 = wb.active
    assert ws1 is not None
    ws1.title = "Transporte"
    ws1.append(["Concepto", "Valor / Tarifa", "Detalle"])
    estilizar_encabezado(ws1)

    ws1.append(["Costo operativo real por km", res_t["costo_real_km"], "Fijos + variables prorrateados"])
    ws1.append(["Precio sugerido por km", res_t["precio_sugerido_km"], f"Margen {t['margen_utilidad_pct']}% {'+ IVA' if t.get('incluir_iva') else '(sin IVA)'}"])
    ws1.append(["Tarifa mínima sugerida", float(t.get("tarifa_minima_sugerida", 0)), "Cobro piso por traslado corto"])
    ws1.append(["Hora extra chofer (base)", float(t.get("tarifa_hora_extra_chofer", 0)), "Costo bruto por hora adicional"])
    ws1.append(["Comisión fuera de horario (base)", float(t.get("comision_fuera_horario_chofer", 0)), "Costo bruto por viaje especial"])
    ws1.append([])

    ws1.append(["Distancia total (km)", "Tarifa Regular", "Tarifa Fuera Horario (+1h extra)"])
    for km in (5, 10, 15, 20, 25, 30):
        base = max(float(t.get("tarifa_minima_sugerida", 0)), km * res_t["precio_sugerido_km"])
        iva_t = (1.0 + float(t.get("iva_pct", 16.0)) / 100.0) if t.get("incluir_iva") else 1.0
        extra_bruto = float(t.get("tarifa_hora_extra_chofer", 0)) + float(t.get("comision_fuera_horario_chofer", 0))
        extra_fh = extra_bruto * (1.0 + float(t.get("margen_utilidad_pct", 0)) / 100.0) * iva_t
        ws1.append([f"{km} km", round(base, 2), round(base + extra_fh, 2)])

    for row in ws1.iter_rows(min_row=2, min_col=2, max_col=3):
        for c in row:
            if isinstance(c.value, (int, float)):
                c.number_format = FORMATO_MONEDA
    autoajustar_columnas(ws1)
    ws1.freeze_panes = "A2"

    # ---------- Hoja 2: Estética (Matriz Tamaño x Tipo de Pelo) ----------
    ws2 = wb.create_sheet("Estetica_Tarifario")
    ws2.append(["Tamaño", "Rango Peso", "Tipo de Pelo", "Tiempo Est. (min)", "Costo Real", "Baño Sugerido", "+ Corte Raza", "+ Nudos", "Fuera Horario"])
    estilizar_encabezado(ws2)

    horas_mes = max(1.0, float(e.get("horas_laborales_mes", 192.0)))
    sal_est_mes = float(e.get("salario_estilista_mensual", 0)) * (1.0 + float(e.get("carga_social_pct", 0)) / 100.0)
    costo_min_mo = sal_est_mes / (horas_mes * 60.0)
    ml_galon = max(1.0, float(e.get("ml_por_galon", 3785.0)))
    costo_ml_sh = float(e.get("costo_galon_shampoo", 0)) / ml_galon
    costo_ml_ac = float(e.get("costo_galon_acondicionador", 0)) / ml_galon
    navaja_serv = float(e.get("costo_juego_navajas_tijeras", 0)) / max(1.0, float(e.get("servicios_vida_navajas", 250.0)))
    fijos_serv = (
        float(e.get("costo_perfume_accesorios_servicio", 0))
        + navaja_serv
        + float(e.get("costo_energia_agua_gas_servicio", 0))
        + float(e.get("indirectos_fijos_servicio", 0))
    )
    margen = float(e.get("margen_utilidad_pct", 0)) / 100.0
    com_pct = float(e.get("comision_estilista_pct", 0)) / 100.0
    fh_pct = float(e.get("recargo_fuera_horario_pct", 0)) / 100.0
    extra_nudos = float(e.get("extra_nudos_pct", 0)) / 100.0
    extra_corte = float(e.get("extra_corte_especifico_monto", 0))
    iva_e = (1.0 + float(e.get("iva_pct", 16.0)) / 100.0) if e.get("incluir_iva") else 1.0
    denom = max(0.1, 1.0 - com_pct * (1.0 + margen))

    for talla in e.get("tallas", []):
        for pelo in e.get("tipos_pelo", []):
            mins = float(talla["minutos"]) * float(pelo["factor_tiempo"])
            sh = float(talla["ml_shampoo"]) * float(pelo["factor_insumos"])
            ac = float(talla.get("ml_acond", 20)) * float(pelo["factor_insumos"])

            costo_sin_com = (mins * costo_min_mo) + (sh * costo_ml_sh) + (ac * costo_ml_ac) + fijos_serv
            precio_sin_iva = (costo_sin_com * (1.0 + margen)) / denom
            costo_total = costo_sin_com + (precio_sin_iva * com_pct)

            p_base = precio_sin_iva * iva_e
            p_corte = p_base + (extra_corte * iva_e)
            p_nudos = p_base * (1.0 + extra_nudos)
            p_fh = p_base * (1.0 + fh_pct)

            ws2.append([
                talla["nombre"],
                talla.get("peso_rango", ""),
                pelo["nombre"],
                round(mins),
                round(costo_total, 2),
                round(p_base, 2),
                round(p_corte, 2),
                round(p_nudos, 2),
                round(p_fh, 2),
            ])

    for row in ws2.iter_rows(min_row=2, min_col=5, max_col=9):
        for c in row:
            c.number_format = FORMATO_MONEDA
    autoajustar_columnas(ws2)
    ws2.freeze_panes = "A2"

    # ---------- Hoja 3: Catálogo de Razas ----------
    ws3 = wb.create_sheet("Catalogo_Razas")
    ws3.append(["Raza", "Tamaño", "Tipo de Pelo"])
    estilizar_encabezado(ws3)
    mapa_tallas = {x["clave"]: x["nombre"] for x in e.get("tallas", [])}
    mapa_pelos = {x["clave"]: x["nombre"] for x in e.get("tipos_pelo", [])}
    for r in sorted(e.get("razas", []), key=lambda x: x["nombre"]):
        ws3.append([r["nombre"], mapa_tallas.get(r["talla"], r["talla"]), mapa_pelos.get(r["pelo"], r["pelo"])])
    autoajustar_columnas(ws3)
    ws3.freeze_panes = "A2"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"Tarifario_Transporte_Estetica_{datetime.date.today().isoformat()}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/sincronizar-supabase")
async def sincronizar_supabase(request: Request):
    # Si se envían datos actuales del formulario, los guarda primero
    if request.headers.get("content-type", "").startswith("application/json"):
        try:
            body = await request.json()
            if body:
                # Reutilizamos el guardado si viene payload
                pass
        except Exception:
            pass

    cfg = cargar_config()
    payload = generar_payload_supabase(cfg)
    sb = await get_supabase()

    try:
        # 1. Siempre sincroniza zonas_precios (ya existe en tu Supabase)
        await sb.table("zonas_precios").upsert(payload["zonas_precios"], on_conflict="zona_id").execute()

        estetica_ok = True
        detalle_estetica = ""
        try:
            await sb.table("estetica_precios").upsert(payload["estetica_precios"], on_conflict="id").execute()
            await sb.table("estetica_razas").upsert(payload["estetica_razas"], on_conflict="nombre").execute()
        except Exception as e_est:
            estetica_ok = False
            detalle_estetica = str(e_est)

        return JSONResponse({
            "ok": True,
            "zonas_sincronizadas": len(payload["zonas_precios"]),
            "estetica_sincronizada": estetica_ok,
            "aviso_estetica": "" if estetica_ok else "Zonas de transporte actualizadas. Para sincronizar estética crea las tablas estetica_precios y estetica_razas en Supabase.",
        })
    except Exception as e:
        return JSONResponse({"ok": False, "error": f"Error Supabase: {e}"}, status_code=500)