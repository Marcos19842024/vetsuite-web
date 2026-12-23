from shared.rutas import INVENTARIOS_CONFIG
from shared.json_store import leer_json, guardar_json

DEFAULT_CONFIG = {
    "dias_historial_analisis": 90,
    "ventana_recurrencia_dias": 60,
    "min_compras_alerta": 2,
    "porcentaje_stock_seguridad": 20,
    "dias_anticipacion_alerta": 5,
    "secciones_incluidas": ["TIENDA"],
    "excluir_clientes": ["PUBLICO EN GENERAL", "MOSTRADOR"],
}


def obtener_config() -> dict:
    cfg = leer_json(INVENTARIOS_CONFIG, {})
    merged = {**DEFAULT_CONFIG, **cfg}
    if not cfg:
        guardar_json(INVENTARIOS_CONFIG, merged)
    return merged


def guardar_config(nueva_cfg: dict) -> dict:
    actual = obtener_config()
    actual.update({
        "dias_historial_analisis": max(15, int(nueva_cfg.get("dias_historial_analisis", 90))),
        "ventana_recurrencia_dias": max(15, int(nueva_cfg.get("ventana_recurrencia_dias", 60))),
        "min_compras_alerta": max(2, int(nueva_cfg.get("min_compras_alerta", 2))),
        "porcentaje_stock_seguridad": max(0, min(100, int(nueva_cfg.get("porcentaje_stock_seguridad", 20)))),
        "dias_anticipacion_alerta": max(1, int(nueva_cfg.get("dias_anticipacion_alerta", 5))),
    })
    guardar_json(INVENTARIOS_CONFIG, actual)
    return actual