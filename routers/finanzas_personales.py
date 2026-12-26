import calendar
from datetime import date, datetime, timedelta
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from shared.db import get_conn
from shared.templates_shared import templates

router = APIRouter(prefix="/finanzas_personales", tags=["finanzas personales"])

def _proximo_viernes(d: date) -> date:
    """Devuelve el próximo viernes estricto (si hoy es viernes, devuelve el de la siguiente semana)."""
    dias = (4 - d.weekday()) % 7
    if dias == 0:
        dias = 7
    return d + timedelta(days=dias)


def _viernes_anterior_o_igual(d: date) -> date:
    """Devuelve el viernes (weekday == 4) inmediato anterior o igual a la fecha d."""
    dias_atras = (d.weekday() - 4) % 7
    return d - timedelta(days=dias_atras)


def _sumar_meses(d: date, meses: int) -> date:
    anio = d.year + (d.month - 1 + meses) // 12
    mes = (d.month - 1 + meses) % 12 + 1
    ultimo_dia = calendar.monthrange(anio, mes)[1]
    return date(anio, mes, min(d.day, ultimo_dia))


def _generar_calendario_apartados(
    categoria: str,
    saldo: float,
    cuota: float,
    frecuencia: str,
    num_pagos: int,
    fecha_inicio_str: str,
    dia_vencimiento: int | None = None,
    fecha_base: date | None = None,
) -> list[tuple[int, str, str, float]]:
    """
    Devuelve lista de tuplas: (num_pago, fecha_vencimiento_iso, fecha_apartado_viernes_iso, monto_apartado)
    """
    filas = []
    hoy = fecha_base or date.today()

    if categoria == "pago_unico":
        if not fecha_inicio_str or saldo <= 0:
            return filas
        vence = datetime.strptime(fecha_inicio_str, "%Y-%m-%d").date()
        viernes_final = _viernes_anterior_o_igual(vence)
        viernes_inicio = _proximo_viernes(hoy)

        viernes_lista = []
        actual = viernes_inicio
        while actual <= viernes_final:
            viernes_lista.append(actual)
            actual += timedelta(days=7)

        if not viernes_lista:
            viernes_lista = [viernes_final]

        total_v = len(viernes_lista)
        parte = round(saldo / total_v, 2)
        for idx_v, v_dt in enumerate(viernes_lista):
            monto_v = round(saldo - parte * (total_v - 1), 2) if idx_v == total_v - 1 else parte
            filas.append((idx_v + 1, vence.isoformat(), v_dt.isoformat(), monto_v))
        return filas

    if categoria == "tarjeta":
        if not dia_vencimiento or cuota <= 0:
            return filas
        # Proyectar los próximos 6 meses de pago mínimo
        for i in range(6):
            base = _sumar_meses(hoy, i)
            ultimo_dia = calendar.monthrange(base.year, base.month)[1]
            vence = date(base.year, base.month, min(int(dia_vencimiento), ultimo_dia))
            if vence < hoy:
                continue
            viernes_final = _viernes_anterior_o_igual(vence)
            # Apartar en 4 viernes previos (o los disponibles desde hoy)
            viernes_inicio_periodo = viernes_final - timedelta(days=21)
            viernes_lista = [
                viernes_inicio_periodo + timedelta(days=7 * k)
                for k in range(4)
                if (viernes_inicio_periodo + timedelta(days=7 * k)) >= _viernes_anterior_o_igual(hoy)
            ]
            if not viernes_lista:
                viernes_lista = [viernes_final]
            parte = round(cuota / len(viernes_lista), 2)
            for idx_v, v_dt in enumerate(viernes_lista):
                monto_v = round(cuota - parte * (len(viernes_lista) - 1), 2) if idx_v == len(viernes_lista) - 1 else parte
                filas.append((i + 1, vence.isoformat(), v_dt.isoformat(), monto_v))
        return filas

    # Préstamo o Convenio
    if not fecha_inicio_str or cuota <= 0 or num_pagos <= 0:
        return filas

    primera_fecha = datetime.strptime(fecha_inicio_str, "%Y-%m-%d").date()
    viernes_hoy = _viernes_anterior_o_igual(hoy)

    for i in range(num_pagos):
        if frecuencia == "semanal":
            vence = primera_fecha + timedelta(days=7 * i)
            v_dt = _viernes_anterior_o_igual(vence)
            filas.append((i + 1, vence.isoformat(), v_dt.isoformat(), round(cuota, 2)))

        elif frecuencia == "quincenal":
            vence = primera_fecha + timedelta(days=14 * i)
            v_fin = _viernes_anterior_o_igual(vence)
            # Se aparta en 2 viernes: 7 días antes y el viernes previo al vencimiento
            candidatos = [v_fin - timedelta(days=7), v_fin]
            validos = [v for v in candidatos if v >= viernes_hoy] or [v_fin]
            parte = round(cuota / len(validos), 2)
            for idx_v, v_dt in enumerate(validos):
                monto_v = round(cuota - parte * (len(validos) - 1), 2) if idx_v == len(validos) - 1 else parte
                filas.append((i + 1, vence.isoformat(), v_dt.isoformat(), monto_v))

        elif frecuencia == "mensual":
            vence = _sumar_meses(primera_fecha, i)
            v_fin = _viernes_anterior_o_igual(vence)
            # Se aparta en 4 viernes previos al vencimiento
            candidatos = [v_fin - timedelta(days=7 * k) for k in (3, 2, 1, 0)]
            validos = [v for v in candidatos if v >= viernes_hoy] or [v_fin]
            parte = round(cuota / len(validos), 2)
            for idx_v, v_dt in enumerate(validos):
                monto_v = round(cuota - parte * (len(validos) - 1), 2) if idx_v == len(validos) - 1 else parte
                filas.append((i + 1, vence.isoformat(), v_dt.isoformat(), monto_v))

    return filas


@router.get("", response_class=HTMLResponse)
async def vista_finanzas_personales(request: Request):
    # Obtener la fecha máxima de vencimiento real registrada en fp_cuotas por cada cuenta
    with get_conn() as conn:
        ultimas_fechas = {
            r["cuenta_id"]: r["max_fecha"]
            for r in conn.execute("""
                SELECT cuenta_id, MAX(fecha_vencimiento) AS max_fecha
                FROM fp_cuotas
                GROUP BY cuenta_id
            """).fetchall()
        }
        cfg = dict(conn.execute("SELECT * FROM fp_config WHERE id = 1").fetchone())
        cuentas = [
            dict(c)
            for c in conn.execute("""
                SELECT * FROM fp_cuentas
                ORDER BY CASE estado WHEN 'activa' THEN 1 WHEN 'congelada' THEN 2 ELSE 3 END,
                         saldo_pendiente DESC
            """).fetchall()
        ]
        apartados = [
            dict(q)
            for q in conn.execute("""
                SELECT q.*, c.nombre AS cuenta_nombre, c.categoria, c.frecuencia
                FROM fp_cuotas q
                JOIN fp_cuentas c ON c.id = q.cuenta_id
                WHERE q.pagado = 0 AND c.estado = 'activa'
                ORDER BY q.fecha_apartado ASC, q.fecha_vencimiento ASC
                LIMIT 200
            """).fetchall()
        ]
        pagados = [
            dict(q)
            for q in conn.execute("""
                SELECT q.*, COALESCE(c.nombre, 'Cuenta eliminada') AS cuenta_nombre, c.categoria
                FROM fp_cuotas q
                LEFT JOIN fp_cuentas c ON c.id = q.cuenta_id
                WHERE q.pagado = 1
                ORDER BY q.id DESC
                LIMIT 100
            """).fetchall()
        ]

    # Totales por categoría para las 4 tarjetas KPI superiores
    total_activa = sum(c["saldo_pendiente"] for c in cuentas if c["estado"] == "activa")
    total_tc = sum(c["saldo_pendiente"] for c in cuentas if c["estado"] == "activa" and c["categoria"] == "tarjeta")
    total_extras = sum(c["saldo_pendiente"] for c in cuentas if c["estado"] == "activa" and c["categoria"] == "pago_unico")
    total_prestamos = sum(
        c["saldo_pendiente"]
        for c in cuentas
        if c["estado"] in ("activa", "congelada") and c["categoria"] in ("prestamo", "convenio")
    )

    # Préstamos y convenios con fecha de término calculada y ordenados del primero al último
    cuentas_prestamos = []
    for c in cuentas:
        if c["categoria"] not in ("prestamo", "convenio"):
            continue
        item = dict(c)
        fecha_fin = ultimas_fechas.get(c["id"]) or ""

        if not fecha_fin and c["fecha_primer_pago"]:
            try:
                f_ini = datetime.strptime(c["fecha_primer_pago"][:10], "%Y-%m-%d").date()
                n = max(1, int(c["num_pagos"] or 1))
                freq = (c["frecuencia"] or "semanal").lower()
                if freq == "semanal":
                    f_fin = f_ini + timedelta(days=7 * (n - 1))
                elif freq == "quincenal":
                    f_fin = f_ini + timedelta(days=14 * (n - 1))
                elif freq == "mensual":
                    f_fin = _sumar_meses(f_ini, n - 1)
                else:
                    f_fin = f_ini
                fecha_fin = f_fin.isoformat()
            except ValueError:
                pass

        item["fecha_fin"] = fecha_fin
        cuentas_prestamos.append(item)

    cuentas_prestamos.sort(
        key=lambda x: (
            0 if x["estado"] == "activa" else 1,
            x["fecha_fin"] if x["fecha_fin"] else "9999-12-31",
        )
    )

    # Extras ordenados del vencimiento más próximo al más lejano
    cuentas_extras = sorted(
        [c for c in cuentas if c["categoria"] == "pago_unico"],
        key=lambda x: (
            0 if x["estado"] == "activa" else 1,
            x["fecha_primer_pago"] if x["fecha_primer_pago"] else "9999-12-31",
        ),
    )

    # Tarjetas ordenadas por día de vencimiento
    cuentas_tc = sorted(
        [c for c in cuentas if c["categoria"] == "tarjeta"],
        key=lambda x: (0 if x["estado"] == "activa" else 1, int(x["dia_vencimiento"] or 99)),
    )

    # Agrupar apartados por viernes de nómina y sumar bono en la semana configurada
    semanas_map = {}
    for item in apartados:
        f_ap = item["fecha_apartado"]
        if f_ap not in semanas_map:
            dt = datetime.strptime(f_ap, "%Y-%m-%d").date()
            es_semana_bono = ((dt.day - 1) // 7 + 1) == int(cfg.get("semana_bono", 1))
            presup = float(cfg["presupuesto_semanal"]) + (float(cfg["bono_mensual"]) if es_semana_bono else 0.0)
            semanas_map[f_ap] = {
                "fecha": f_ap,
                "presupuesto": presup,
                "con_bono": es_semana_bono,
                "total": 0.0,
                "items": [],
            }
        semanas_map[f_ap]["total"] = round(semanas_map[f_ap]["total"] + item["monto"], 2)
        semanas_map[f_ap]["items"].append(item)

    semanas = list(semanas_map.values())[:16]

    return templates.TemplateResponse("finanzas_personales.html", {
        "request": request,
        "activo": "finanzas_personales",
        "cfg": cfg,
        "cuentas": cuentas,
        "cuentas_tc": cuentas_tc,
        "cuentas_extras": cuentas_extras,
        "cuentas_prestamos": cuentas_prestamos,
        "pagados": pagados,
        "semanas": semanas,
        "resumen": {
            "total_activa": total_activa,
            "total_tc": total_tc,
            "total_extras": total_extras,
            "total_prestamos": total_prestamos,
        },
    })


def _num(val, default=0.0) -> float:
    if val is None:
        return default
    s = str(val).replace("$", "").replace(",", "").strip()
    return float(s) if s else default

@router.post("/cuentas")
async def guardar_cuenta(request: Request):
    try:
        data = await request.json()
        cuenta_id = data.get("id")
        nombre = (data.get("nombre") or "").strip()
        if not nombre:
            return JSONResponse({"ok": False, "error": "El nombre es obligatorio"}, status_code=400)

        categoria = data.get("categoria", "prestamo")
        saldo = _num(data.get("saldo_pendiente"), 0.0)
        cuota = _num(data.get("cuota_referencia"), 0.0)
        frecuencia = data.get("frecuencia") or (
            "unico" if categoria == "pago_unico" else "mensual" if categoria == "tarjeta" else "semanal"
        )
        num_pagos = int(_num(data.get("num_pagos"), 1)) or 1
        dia_corte = int(_num(data.get("dia_corte"), 0)) or None
        dia_vencimiento = int(_num(data.get("dia_vencimiento"), 0)) or None
        fecha_primer_pago = (data.get("fecha_primer_pago") or "").strip() or None
        estado = data.get("estado", "activa")
        notas = (data.get("notas") or "").strip()

        with get_conn() as conn:
            fecha_base = date.today()
            if cuenta_id:
                row_orig = conn.execute("SELECT creado_en FROM fp_cuentas WHERE id = ?", (int(cuenta_id),)).fetchone()
                if row_orig and row_orig["creado_en"]:
                    try:
                        fecha_base = datetime.strptime(row_orig["creado_en"][:10], "%Y-%m-%d").date()
                    except ValueError:
                        pass

                conn.execute("""
                    UPDATE fp_cuentas
                    SET nombre=?, categoria=?, saldo_pendiente=?, cuota_referencia=?,
                        frecuencia=?, num_pagos=?, dia_corte=?, dia_vencimiento=?,
                        fecha_primer_pago=?, estado=?, notas=?
                    WHERE id=?
                """, (
                    nombre, categoria, saldo, cuota, frecuencia, num_pagos,
                    dia_corte, dia_vencimiento, fecha_primer_pago, estado, notas, int(cuenta_id)
                ))
                conn.execute("DELETE FROM fp_cuotas WHERE cuenta_id = ? AND pagado = 0", (int(cuenta_id),))
            else:
                cur = conn.execute("""
                    INSERT INTO fp_cuentas (
                        nombre, categoria, saldo_inicial, saldo_pendiente, cuota_referencia,
                        frecuencia, num_pagos, dia_corte, dia_vencimiento, fecha_primer_pago, estado, notas
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    nombre, categoria, saldo, saldo, cuota, frecuencia, num_pagos,
                    dia_corte, dia_vencimiento, fecha_primer_pago, estado, notas
                ))
                cuenta_id = cur.lastrowid

            if estado == "activa":
                programacion = _generar_calendario_apartados(
                    categoria, saldo, cuota, frecuencia, num_pagos, fecha_primer_pago, dia_vencimiento, fecha_base # type: ignore
                )
                for num_p, f_vence, f_apart, mto in programacion:
                    conn.execute("""
                        INSERT INTO fp_cuotas (cuenta_id, num_pago, fecha_vencimiento, fecha_apartado, monto, pagado)
                        VALUES (?, ?, ?, ?, ?, 0)
                    """, (cuenta_id, num_p, f_vence, f_apart, mto))

            conn.commit()
        return {"ok": True}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@router.post("/cuotas/{cuota_id}/toggle")
async def toggle_cuota(cuota_id: int):
    with get_conn() as conn:
        cuota = conn.execute("SELECT * FROM fp_cuotas WHERE id = ?", (cuota_id,)).fetchone()
        if not cuota:
            return JSONResponse({"ok": False, "error": "Apartado no encontrado"}, status_code=404)

        nuevo = 0 if cuota["pagado"] else 1
        f_pago = date.today().isoformat() if nuevo == 1 else None
        delta = -cuota["monto"] if nuevo == 1 else cuota["monto"]

        conn.execute("UPDATE fp_cuotas SET pagado = ?, fecha_pago = ? WHERE id = ?", (nuevo, f_pago, cuota_id))
        conn.execute("""
            UPDATE fp_cuentas
            SET saldo_pendiente = MAX(0, ROUND(saldo_pendiente + ?, 2))
            WHERE id = ?
        """, (delta, cuota["cuenta_id"]))
        conn.commit()
    return {"ok": True}


@router.post("/abono")
async def registrar_abono_directo(request: Request):
    data = await request.json()
    cuenta_id = int(data.get("cuenta_id"))
    monto = float(data.get("monto") or 0)
    cuotas_cubiertas = int(data.get("cuotas_cubiertas") or 0)
    if monto <= 0:
        return JSONResponse({"ok": False, "error": "Monto inválido"}, status_code=400)

    with get_conn() as conn:
        conn.execute("""
            UPDATE fp_cuentas
            SET saldo_pendiente = MAX(0, ROUND(saldo_pendiente - ?, 2)),
                estado = CASE WHEN ROUND(saldo_pendiente - ?, 2) <= 0 THEN 'liquidada' ELSE estado END
            WHERE id = ?
        """, (monto, monto, cuenta_id))

        if cuotas_cubiertas > 0:
            pendientes = conn.execute("""
                SELECT id FROM fp_cuotas
                WHERE cuenta_id = ? AND pagado = 0
                ORDER BY fecha_apartado ASC LIMIT ?
            """, (cuenta_id, cuotas_cubiertas)).fetchall()
            hoy = date.today().isoformat()
            for p in pendientes:
                conn.execute("UPDATE fp_cuotas SET pagado = 1, fecha_pago = ? WHERE id = ?", (hoy, p["id"]))
        conn.commit()
    return {"ok": True}


@router.post("/config")
async def api_guardar_config_fp(request: Request):
    data = await request.json()
    with get_conn() as conn:
        conn.execute("""
            UPDATE fp_config
            SET presupuesto_semanal = ?, bono_mensual = ?, semana_bono = ?
            WHERE id = 1
        """, (
            float(data.get("presupuesto_semanal") or 2205.0),
            float(data.get("bono_mensual") or 1500.0),
            int(data.get("semana_bono") or 1),
        ))
        conn.commit()
    return {"ok": True}


@router.delete("/cuentas/{cuenta_id}")
async def eliminar_cuenta(cuenta_id: int):
    with get_conn() as conn:
        conn.execute("DELETE FROM fp_cuotas WHERE cuenta_id = ?", (cuenta_id,))
        conn.execute("DELETE FROM fp_cuentas WHERE id = ?", (cuenta_id,))
        conn.commit()
    return {"ok": True}


@router.post("/recalcular")
async def recalcular_todos_apartados():
    with get_conn() as conn:
        cuentas = conn.execute("SELECT * FROM fp_cuentas WHERE estado = 'activa'").fetchall()
        conn.execute("DELETE FROM fp_cuotas WHERE pagado = 0")
        total_generados = 0

        for c in cuentas:
            fecha_base = date.today()
            if c["creado_en"]:
                try:
                    fecha_base = datetime.strptime(c["creado_en"][:10], "%Y-%m-%d").date()
                except ValueError:
                    pass

            programacion = _generar_calendario_apartados(
                c["categoria"],
                float(c["saldo_pendiente"] or 0),
                float(c["cuota_referencia"] or 0),
                c["frecuencia"] or "semanal",
                int(c["num_pagos"] or 1),
                c["fecha_primer_pago"] or "",
                c["dia_vencimiento"],
                fecha_base,
            )
            for num_p, f_vence, f_apart, mto in programacion:
                conn.execute("""
                    INSERT INTO fp_cuotas (cuenta_id, num_pago, fecha_vencimiento, fecha_apartado, monto, pagado)
                    VALUES (?, ?, ?, ?, ?, 0)
                """, (c["id"], num_p, f_vence, f_apart, mto))
                total_generados += 1

        conn.commit()
    return {"ok": True, "generados": total_generados}