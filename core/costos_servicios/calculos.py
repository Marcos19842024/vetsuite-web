# core/costos_servicios/calculos.py
"""Cálculo editable de costos operativos y tarifas sugeridas para Transporte y Estética."""
from __future__ import annotations
from copy import deepcopy
from datetime import datetime, timezone
from shared.json_store import guardar_json, leer_json
from shared.rutas import COSTOS_CONFIG

DEFAULT_CONFIG = {
    "transporte": {
        # Unidad y depreciación
        "valor_unidad": 280000.0,
        "valor_rescate": 90000.0,
        "vida_util_anios": 5.0,
        # Operación mensual estimada
        "km_mensuales": 1800.0,
        "dias_laborales_mes": 26.0,
        # Personal
        "salario_chofer_mensual": 9500.0,
        "carga_social_pct": 25.0,          # IMSS, aguinaldo, vacaciones
        # Impuestos y fijos anuales/mensuales
        "seguro_anual": 14500.0,
        "impuestos_tenencia_anual": 3800.0, # Tenencia, placas, verificación
        "otros_fijos_mensuales": 600.0,     # GPS, telefonía, lavado base
        # Combustible y consumibles variables
        "precio_gasolina_litro": 24.80,
        "rendimiento_km_litro": 11.5,
        "costo_cambio_aceite": 1400.0,
        "km_cambio_aceite": 7000.0,
        "costo_juego_llantas": 11000.0,
        "vida_llantas_km": 45000.0,
        "mantenimiento_anual": 12000.0,     # Frenos, afinación, suspensión
        "desinfeccion_por_viaje": 15.0,     # Sanitizante entre mascotas
        "km_promedio_viaje": 8.0,
        # Margen y cotizador
        "margen_utilidad_pct": 35.0,
        "incluir_iva": False,
        "iva_pct": 16.0,
        "tarifa_minima_sugerida": 60.0,
        "tarifa_hora_extra_chofer": 90.0,
        "comision_fuera_horario_chofer": 50.0,
        "horas_extra_simulador": 1.0,
        "zonas": [
            {"zona_id": "ZONA_1", "nombre": "Zona 1", "km_ida_vuelta": 6.0, "fuera_horario": False, "precio_manual": None},
            {"zona_id": "ZONA_2", "nombre": "Zona 2", "km_ida_vuelta": 8.0, "fuera_horario": False, "precio_manual": None},
            {"zona_id": "ZONA_3", "nombre": "Zona 3", "km_ida_vuelta": 10.0, "fuera_horario": False, "precio_manual": None},
            {"zona_id": "ZONA_4", "nombre": "Zona 4", "km_ida_vuelta": 12.0, "fuera_horario": False, "precio_manual": None},
            {"zona_id": "ZONA_5", "nombre": "Zona 5", "km_ida_vuelta": 14.0, "fuera_horario": False, "precio_manual": None},
            {"zona_id": "ESPECIAL_1", "nombre": "Especial 1", "km_ida_vuelta": 16.0, "fuera_horario": False, "precio_manual": None},
            {"zona_id": "ESPECIAL_2", "nombre": "Especial 2", "km_ida_vuelta": 25.0, "fuera_horario": True, "precio_manual": None},
        ],
    },
    "estetica": {
        # Personal y jornada
        "salario_estilista_mensual": 10000.0,
        "carga_social_pct": 25.0,
        "horas_laborales_mes": 192.0,       # 8h * 24 días
        # Insumos base
        "costo_galon_shampoo": 680.0,
        "ml_por_galon": 3785.0,
        "costo_galon_acondicionador": 720.0,
        "costo_perfume_accesorios_servicio": 12.0, # Moño, pañuelo, perfume, algodón
        "costo_juego_navajas_tijeras": 3200.0,
        "servicios_vida_navajas": 250.0,
        # Servicios del local por baño/corte
        "costo_energia_agua_gas_servicio": 18.0,
        "indirectos_fijos_servicio": 15.0,  # Renta proporcional, limpieza, toallas
        # Margen
        "margen_utilidad_pct": 45.0,
        "incluir_iva": False,
        "iva_pct": 16.0,
        # Tallas (minutos de trabajo + ml de shampoo + ml de acondicionador)
        "tallas": [
            {"clave": "chico", "nombre": "Chico (hasta 10 kg)", "minutos": 50, "ml_shampoo": 25, "ml_acond": 15},
            {"clave": "mediano", "nombre": "Mediano (10 - 20 kg)", "minutos": 75, "ml_shampoo": 45, "ml_acond": 25},
            {"clave": "grande", "nombre": "Grande (20 - 35 kg)", "minutos": 105, "ml_shampoo": 75, "ml_acond": 40},
            {"clave": "gigante", "nombre": "Gigante (+35 kg)", "minutos": 140, "ml_shampoo": 110, "ml_acond": 60},
        ],
        "extra_nudos_pct": 20.0,
        "extra_corte_especifico_monto": 50.0,
        "comision_estilista_pct": 10.0,
        "recargo_fuera_horario_pct": 25.0,
    },
}


def cargar_config() -> dict:
    guardado = leer_json(COSTOS_CONFIG, None)
    cfg = deepcopy(DEFAULT_CONFIG)
    if isinstance(guardado, dict):
        if isinstance(guardado.get("transporte"), dict):
            cfg["transporte"].update(guardado["transporte"])
        if isinstance(guardado.get("estetica"), dict):
            est = guardado["estetica"]
            tallas = est.get("tallas")
            cfg["estetica"].update(est)
            if isinstance(tallas, list) and len(tallas) == 4:
                cfg["estetica"]["tallas"] = tallas
    return cfg


def guardar_config(cfg: dict) -> None:
    guardar_json(COSTOS_CONFIG, cfg)


def _pos(val, default=0.0) -> float:
    try:
        v = float(val)
        return v if v >= 0 else default
    except (TypeError, ValueError):
        return default


def calcular_transporte(t: dict) -> dict:
    km_mes = max(1.0, _pos(t.get("km_mensuales"), 1800.0))
    km_anio = km_mes * 12.0
    vida_anios = max(0.5, _pos(t.get("vida_util_anios"), 5.0))

    # Fijos mensuales
    dep_mensual = max(0.0, _pos(t.get("valor_unidad")) - _pos(t.get("valor_rescate"))) / (vida_anios * 12.0)
    salario_real_mes = _pos(t.get("salario_chofer_mensual")) * (1.0 + _pos(t.get("carga_social_pct")) / 100.0)
    seguro_mes = _pos(t.get("seguro_anual")) / 12.0
    impuestos_mes = _pos(t.get("impuestos_tenencia_anual")) / 12.0
    otros_fijos_mes = _pos(t.get("otros_fijos_mensuales"))

    total_fijos_mes = dep_mensual + salario_real_mes + seguro_mes + impuestos_mes + otros_fijos_mes
    fijo_por_km = total_fijos_mes / km_mes

    # Variables por km
    rend = max(0.1, _pos(t.get("rendimiento_km_litro"), 10.0))
    gasolina_km = _pos(t.get("precio_gasolina_litro")) / rend
    aceite_km = _pos(t.get("costo_cambio_aceite")) / max(1.0, _pos(t.get("km_cambio_aceite"), 5000.0))
    llantas_km = _pos(t.get("costo_juego_llantas")) / max(1.0, _pos(t.get("vida_llantas_km"), 40000.0))
    mant_km = _pos(t.get("mantenimiento_anual")) / km_anio
    km_viaje = max(1.0, _pos(t.get("km_promedio_viaje"), 8.0))
    desinf_km = _pos(t.get("desinfeccion_por_viaje")) / km_viaje

    variable_por_km = gasolina_km + aceite_km + llantas_km + mant_km + desinf_km
    costo_real_km = fijo_por_km + variable_por_km

    margen = _pos(t.get("margen_utilidad_pct")) / 100.0
    precio_sin_iva_km = costo_real_km * (1.0 + margen)
    iva_factor = (1.0 + _pos(t.get("iva_pct"), 16.0) / 100.0) if t.get("incluir_iva") else 1.0
    precio_sugerido_km = precio_sin_iva_km * iva_factor

    return {
        "depreciacion_mensual": round(dep_mensual, 2),
        "salario_real_mensual": round(salario_real_mes, 2),
        "total_fijos_mensual": round(total_fijos_mes, 2),
        "fijo_por_km": round(fijo_por_km, 2),
        "gasolina_por_km": round(gasolina_km, 2),
        "aceite_por_km": round(aceite_km, 2),
        "llantas_por_km": round(llantas_km, 2),
        "mantenimiento_por_km": round(mant_km, 2),
        "desinfeccion_por_km": round(desinf_km, 2),
        "variable_por_km": round(variable_por_km, 2),
        "costo_real_km": round(costo_real_km, 2),
        "precio_sugerido_km": round(precio_sugerido_km, 2),
        "costo_mensual_total": round(costo_real_km * km_mes, 2),
    }


def calcular_estetica(e: dict) -> dict:
    horas_mes = max(1.0, _pos(e.get("horas_laborales_mes"), 192.0))
    salario_real_mes = _pos(e.get("salario_estilista_mensual")) * (1.0 + _pos(e.get("carga_social_pct")) / 100.0)
    costo_minuto_mo = salario_real_mes / (horas_mes * 60.0)

    ml_galon = max(1.0, _pos(e.get("ml_por_galon"), 3785.0))
    costo_ml_shampoo = _pos(e.get("costo_galon_shampoo")) / ml_galon
    costo_ml_acond = _pos(e.get("costo_galon_acondicionador")) / ml_galon
    desgaste_navajas = _pos(e.get("costo_juego_navajas_tijeras")) / max(1.0, _pos(e.get("servicios_vida_navajas"), 250.0))
    insumos_fijos = (
        _pos(e.get("costo_perfume_accesorios_servicio"))
        + desgaste_navajas
        + _pos(e.get("costo_energia_agua_gas_servicio"))
        + _pos(e.get("indirectos_fijos_servicio"))
    )

    margen = _pos(e.get("margen_utilidad_pct")) / 100.0
    iva_factor = (1.0 + _pos(e.get("iva_pct"), 16.0) / 100.0) if e.get("incluir_iva") else 1.0
    extra_nudos = _pos(e.get("extra_nudos_pct")) / 100.0
    extra_corte = _pos(e.get("extra_corte_especifico_monto"))
    comision_pct = _pos(e.get("comision_estilista_pct")) / 100.0
    recargo_fh_pct = _pos(e.get("recargo_fuera_horario_pct")) / 100.0

    filas_tallas = []
    for item in e.get("tallas", []):
        mins = _pos(item.get("minutos"), 60.0)
        ml_s = _pos(item.get("ml_shampoo"), 30.0)
        ml_a = _pos(item.get("ml_acond"), 20.0)

        costo_mo = mins * costo_minuto_mo
        costo_insumos = (ml_s * costo_ml_shampoo) + (ml_a * costo_ml_acond) + insumos_fijos
        costo_sin_comision = costo_mo + costo_insumos

        denom = max(0.1, 1.0 - comision_pct * (1.0 + margen))
        precio_sin_iva = (costo_sin_comision * (1.0 + margen)) / denom
        comision_monto = precio_sin_iva * comision_pct
        costo_directo = costo_sin_comision + comision_monto

        precio_base = precio_sin_iva * iva_factor
        precio_con_nudos = precio_base * (1.0 + extra_nudos)
        precio_con_corte = precio_base + (extra_corte * iva_factor)
        precio_fuera_horario = precio_base * (1.0 + recargo_fh_pct)

        filas_tallas.append({
            "clave": item.get("clave", ""),
            "nombre": item.get("nombre", ""),
            "minutos": int(mins),
            "ml_shampoo": round(ml_s, 1),
            "ml_acond": round(ml_a, 1),
            "costo_mo": round(costo_mo, 2),
            "costo_insumos": round(costo_insumos, 2),
            "comision_monto": round(comision_monto, 2),
            "costo_directo": round(costo_directo, 2),
            "precio_sugerido": round(precio_base, 2),
            "precio_con_nudos": round(precio_con_nudos, 2),
            "precio_con_corte": round(precio_con_corte, 2),
            "precio_fuera_horario": round(precio_fuera_horario, 2),
        })

    return {
        "salario_real_mensual": round(salario_real_mes, 2),
        "costo_hora_mo": round(costo_minuto_mo * 60.0, 2),
        "costo_minuto_mo": round(costo_minuto_mo, 2),
        "desgaste_navajas_servicio": round(desgaste_navajas, 2),
        "tallas": filas_tallas,
    }


def generar_payload_supabase(cfg: dict) -> dict:
    t = cfg["transporte"]
    e = cfg["estetica"]
    res_t = calcular_transporte(t)
    precio_km = res_t["precio_sugerido_km"]
    minima = _pos(t.get("tarifa_minima_sugerida"), 0.0)
    iva_t = (1.0 + _pos(t.get("iva_pct"), 16.0) / 100.0) if t.get("incluir_iva") else 1.0
    extra_bruto = _pos(t.get("tarifa_hora_extra_chofer")) + _pos(t.get("comision_fuera_horario_chofer"))
    extra_fh = extra_bruto * (1.0 + _pos(t.get("margen_utilidad_pct")) / 100.0) * iva_t

    zonas_rows = []
    for z in t.get("zonas", DEFAULT_CONFIG["transporte"]["zonas"]):
        km = _pos(z.get("km_ida_vuelta"), 8.0)
        calc = max(minima, km * precio_km) + (extra_fh if z.get("fuera_horario") else 0.0)
        pm = z.get("precio_manual")
        precio_int = int(round(float(pm))) if pm not in (None, "", 0, "0") else int(round(calc))
        zonas_rows.append({
            "zona_id": z["zona_id"],
            "precio": precio_int,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })

    # Matriz Estética (5 tallas x 5 tipos de pelo)
    horas_mes = max(1.0, _pos(e.get("horas_laborales_mes"), 192.0))
    sal_est_mes = _pos(e.get("salario_estilista_mensual")) * (1.0 + _pos(e.get("carga_social_pct")) / 100.0)
    costo_min_mo = sal_est_mes / (horas_mes * 60.0)
    ml_galon = max(1.0, _pos(e.get("ml_por_galon"), 3785.0))
    costo_ml_sh = _pos(e.get("costo_galon_shampoo")) / ml_galon
    costo_ml_ac = _pos(e.get("costo_galon_acondicionador")) / ml_galon
    navaja_serv = _pos(e.get("costo_juego_navajas_tijeras")) / max(1.0, _pos(e.get("servicios_vida_navajas"), 250.0))
    fijos_serv = (
        _pos(e.get("costo_perfume_accesorios_servicio"))
        + navaja_serv
        + _pos(e.get("costo_energia_agua_gas_servicio"))
        + _pos(e.get("indirectos_fijos_servicio"))
    )
    margen = _pos(e.get("margen_utilidad_pct")) / 100.0
    com_pct = _pos(e.get("comision_estilista_pct")) / 100.0
    fh_pct = _pos(e.get("recargo_fuera_horario_pct")) / 100.0
    extra_nudos = _pos(e.get("extra_nudos_pct")) / 100.0
    extra_corte = _pos(e.get("extra_corte_especifico_monto"))
    iva_e = (1.0 + _pos(e.get("iva_pct"), 16.0) / 100.0) if e.get("incluir_iva") else 1.0
    denom = max(0.1, 1.0 - com_pct * (1.0 + margen))

    estetica_rows = []
    for talla in e.get("tallas", []):
        for pelo in e.get("tipos_pelo", []):
            mins = _pos(talla["minutos"]) * _pos(pelo["factor_tiempo"], 1.0)
            sh = _pos(talla["ml_shampoo"]) * _pos(pelo["factor_insumos"], 1.0)
            ac = _pos(talla.get("ml_acond", 20)) * _pos(pelo["factor_insumos"], 1.0)

            costo_sin_com = (mins * costo_min_mo) + (sh * costo_ml_sh) + (ac * costo_ml_ac) + fijos_serv
            precio_sin_iva = (costo_sin_com * (1.0 + margen)) / denom
            costo_total = costo_sin_com + (precio_sin_iva * com_pct)

            p_base = precio_sin_iva * iva_e
            estetica_rows.append({
                "id": f"{talla['clave']}_{pelo['clave']}",
                "talla_clave": talla["clave"],
                "talla_nombre": talla["nombre"],
                "pelo_clave": pelo["clave"],
                "pelo_nombre": pelo["nombre"],
                "minutos": int(round(mins)),
                "costo_real": round(costo_total, 2),
                "precio_bano": int(round(p_base)),
                "precio_corte": int(round(p_base + extra_corte * iva_e)),
                "precio_nudos": int(round(p_base * (1.0 + extra_nudos))),
                "precio_fuera_horario": int(round(p_base * (1.0 + fh_pct))),
            })

    razas_rows = [
        {"nombre": r["nombre"], "talla_clave": r["talla"], "pelo_clave": r["pelo"]}
        for r in e.get("razas", [])
    ]

    return {
        "zonas_precios": zonas_rows,
        "estetica_precios": estetica_rows,
        "estetica_razas": razas_rows,
    }