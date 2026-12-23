import math
from collections import defaultdict
from datetime import datetime, timedelta

from shared.db import get_conn
from core.inventarios.config import obtener_config


def _parse_fecha(f: str) -> datetime:
    return datetime.strptime(f[:10], "%Y-%m-%d")


def calcular_inteligencia_inventario(sucursal: str = "todas", horizonte_dias: int = 15) -> dict:
    cfg = obtener_config()
    hoy = datetime.now().date()
    dias_analisis = cfg["dias_historial_analisis"]
    ventana_rec = cfg["ventana_recurrencia_dias"]
    min_compras = cfg["min_compras_alerta"]
    seguridad = cfg["porcentaje_stock_seguridad"] / 100.0
    anticipacion = cfg["dias_anticipacion_alerta"]
    excluidos = {c.upper() for c in cfg["excluir_clientes"]}

    fecha_inicio_analisis = (hoy - timedelta(days=dias_analisis)).strftime("%Y-%m-%d")
    fecha_inicio_rec = (hoy - timedelta(days=ventana_rec)).strftime("%Y-%m-%d")

    params = [fecha_inicio_analisis]
    filtro_suc = ""
    if sucursal in ("baalak", "prado"):
        filtro_suc = " AND sucursal = ?"
        params.append(sucursal)

    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM inv_ventas_crudas
            WHERE fecha >= ? {filtro_suc}
            ORDER BY fecha ASC
            """,
            params,
        ).fetchall()

        rango_db = conn.execute(
            "SELECT MIN(fecha) AS f_min, MAX(fecha) AS f_max, COUNT(*) AS total FROM inv_ventas_crudas"
        ).fetchone()

    dias_reales_operados = dias_analisis
    if rango_db and rango_db["f_min"] and rango_db["f_max"]:
        span = (_parse_fecha(rango_db["f_max"]).date() - _parse_fecha(rango_db["f_min"]).date()).days + 1
        dias_reales_operados = max(1, min(dias_analisis, span))

    # 1. Agrupación por Producto para sugerencia de pedido
    por_producto = defaultdict(lambda: {
        "cod_articulo": "",
        "producto": "",
        "familia": "",
        "subfamilia": "",
        "unidades_totales": 0.0,
        "ventas_count": 0,
        "costo_promedio": 0.0,
        "clientes_unicos": set(),
        "compras_por_cliente": defaultdict(list),
        "sucursales": set(),
    })

    # 2. Agrupación para alertas de clientes recurrentes (Producto exacto y Marca de alimento)
    cliente_producto_hist = defaultdict(list)
    cliente_marca_alimento_hist = defaultdict(list)

    for r in rows:
        prod = r["producto"]
        cli = r["cliente"].strip()
        cli_upper = cli.upper()
        fecha = r["fecha"]
        cant = float(r["cantidad"] or 0)

        p = por_producto[prod]
        p["cod_articulo"] = r["cod_articulo"] or p["cod_articulo"]
        p["producto"] = prod
        p["familia"] = r["familia"]
        p["subfamilia"] = r["subfamilia"]
        p["unidades_totales"] += cant
        p["ventas_count"] += 1
        if r["costo_unitario"] > 0:
            p["costo_promedio"] = r["costo_unitario"]
        p["sucursales"].add(r["sucursal"])

        if cli_upper not in excluidos:
            p["clientes_unicos"].add(cli)
            p["compras_por_cliente"][cli].append({
                "fecha": fecha,
                "cantidad": cant,
                "mascota": r["mascota"],
                "telefono": r["telefono"],
                "sucursal": r["sucursal"],
            })

            if fecha >= fecha_inicio_rec:
                cliente_producto_hist[(cli, prod)].append(dict(r))
                if r["familia"] == "ALIMENTOS" and r["subfamilia"]:
                    cliente_marca_alimento_hist[(cli, r["subfamilia"])].append(dict(r))

    # Construir lista de sugerencias de stock
    sugerencias = []
    for prod, info in por_producto.items():
        clientes_recurrentes = 0
        for cli, compras in info["compras_por_cliente"].items():
            fechas_distintas = {c["fecha"] for c in compras}
            if len(fechas_distintas) >= min_compras:
                clientes_recurrentes += 1

        cdp = info["unidades_totales"] / dias_reales_operados
        consumo_mensual_est = round(cdp * 30, 1)
        demanda_ciclo = cdp * horizonte_dias

        if clientes_recurrentes >= 1 or info["ventas_count"] >= 3:
            clasificacion = "A"
            estado = "alta_rotacion"
            stock_optimo = math.ceil(demanda_ciclo * (1 + seguridad))
        elif info["ventas_count"] == 2:
            clasificacion = "B"
            estado = "rotacion_media"
            stock_optimo = math.ceil(demanda_ciclo)
        else:
            clasificacion = "C"
            estado = "bajo_pedido"
            stock_optimo = 0

        sugerencias.append({
            "cod_articulo": info["cod_articulo"],
            "producto": prod,
            "familia": info["familia"],
            "subfamilia": info["subfamilia"],
            "sucursales": ", ".join(sorted(s.capitalize() for s in info["sucursales"])),
            "unidades_totales": round(info["unidades_totales"], 1),
            "ventas_count": info["ventas_count"],
            "clientes_recurrentes": clientes_recurrentes,
            "consumo_mensual": consumo_mensual_est,
            "stock_optimo": stock_optimo,
            "inversion_estimada": round(stock_optimo * info["costo_promedio"], 2),
            "clasificacion": clasificacion,
            "estado": estado,
        })

    sugerencias.sort(key=lambda x: (x["clasificacion"], -x["clientes_recurrentes"], -x["unidades_totales"]))

    # Construir alertas de clientes recurrentes (Producto exacto + Marca alimento)
    alertas_clientes = []

    def _procesar_grupo_recurrencia(grupo_dict, tipo_alerta: str):
        for (cli, item_nombre), compras in grupo_dict.items():
            fechas_ord = sorted({_parse_fecha(c["fecha"]).date() for c in compras})
            if len(fechas_ord) < min_compras:
                continue

            intervalos = [(fechas_ord[i] - fechas_ord[i - 1]).days for i in range(1, len(fechas_ord))]
            ciclo_dias = max(1, round(sum(intervalos) / len(intervalos)))
            ultima_compra = fechas_ord[-1]
            proxima_estimada = ultima_compra + timedelta(days=ciclo_dias)
            dias_para_recompra = (proxima_estimada - hoy).days

            if dias_para_recompra <= 0:
                urgencia = "vencido"
            elif dias_para_recompra <= anticipacion:
                urgencia = "proximo"
            else:
                urgencia = "en_tiempo"

            ultimo_reg = compras[-1]
            total_uds = sum(float(c["cantidad"] or 0) for c in compras)
            productos_distintos = sorted({c["producto"] for c in compras})

            alertas_clientes.append({
                "tipo": tipo_alerta,
                "cliente": cli,
                "telefono": ultimo_reg.get("telefono", ""),
                "mascota": ultimo_reg.get("mascota", ""),
                "sucursal": ultimo_reg.get("sucursal", "").capitalize(),
                "item": item_nombre,
                "detalle_productos": ", ".join(productos_distintos),
                "veces_comprado": len(fechas_ord),
                "unidades_acumuladas": round(total_uds, 1),
                "ciclo_dias": ciclo_dias,
                "ultima_compra": ultima_compra.strftime("%Y-%m-%d"),
                "proxima_estimada": proxima_estimada.strftime("%Y-%m-%d"),
                "dias_para_recompra": dias_para_recompra,
                "urgencia": urgencia,
            })

    _procesar_grupo_recurrencia(cliente_producto_hist, "Producto Exacto")
    _procesar_grupo_recurrencia(cliente_marca_alimento_hist, "Marca Alimento")

    alertas_clientes.sort(key=lambda x: (x["dias_para_recompra"], -x["veces_comprado"]))

    return {
        "config": cfg,
        "horizonte_dias": horizonte_dias,
        "dias_analizados": dias_reales_operados,
        "total_registros_db": rango_db["total"] if rango_db else 0,
        "sugerencias": sugerencias,
        "alertas_clientes": alertas_clientes,
    }


def obtener_detalle_producto(producto: str, sucursal: str = "todas") -> dict:
    params = [producto]
    filtro_suc = ""
    if sucursal in ("baalak", "prado"):
        filtro_suc = " AND sucursal = ?"
        params.append(sucursal)

    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT fecha, sucursal, cliente, telefono, mascota, cantidad, total_importe
            FROM inv_ventas_crudas
            WHERE producto = ? {filtro_suc}
            ORDER BY fecha DESC
            """,
            params,
        ).fetchall()

    por_cliente = defaultdict(lambda: {"cliente": "", "telefono": "", "mascota": "", "compras": 0, "unidades": 0.0, "fechas": []})
    for r in rows:
        c = por_cliente[r["cliente"]]
        c["cliente"] = r["cliente"]
        c["telefono"] = r["telefono"] or c["telefono"]
        c["mascota"] = r["mascota"] or c["mascota"]
        c["compras"] += 1
        c["unidades"] += float(r["cantidad"] or 0)
        c["fechas"].append(f"{r['fecha']} ({r['cantidad']:g} uds)")

    clientes = sorted(por_cliente.values(), key=lambda x: (-x["compras"], -x["unidades"]))
    return {"producto": producto, "clientes": clientes}