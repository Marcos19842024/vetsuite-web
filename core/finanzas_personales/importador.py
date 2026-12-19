import csv
import io
from datetime import date, datetime
import openpyxl
from shared.db import get_conn

def _a_float(val) -> float:
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).replace("$", "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return 0.0

def _es_celda_roja(cell) -> bool:
    """Detecta si una celda en Excel tiene relleno rojo/rosado (marcada como pagada)."""
    fill = getattr(cell, "fill", None)
    if not fill or not fill.fill_type or fill.fill_type == "none":
        return False
    fg = getattr(fill, "fgColor", None)
    rgb = str(getattr(fg, "rgb", "") or "").upper()
    # Tonos rojizos típicos de Excel (FF0000, FFC7CE, EA4335, etc.)
    if len(rgb) >= 6:
        hex6 = rgb[-6:]
        try:
            r, g, b = int(hex6[0:2], 16), int(hex6[2:4], 16), int(hex6[4:6], 16)
            if r > 180 and g < 130 and b < 130:
                return True
        except ValueError:
            pass
    return False

def _leer_filas_y_colores(contenido: bytes, nombre_archivo: str):
    """Devuelve (matriz_valores, matriz_rojos) desde .xlsx o .csv."""
    if nombre_archivo.lower().endswith(".xlsx"):
        wb = openpyxl.load_workbook(io.BytesIO(contenido), data_only=True)
        ws = wb.active
        valores, rojos = [], []
        for row in ws.iter_rows(): # type: ignore
            valores.append([c.value for c in row])
            rojos.append([_es_celda_roja(c) for c in row])
        return valores, rojos
    else:
        texto = contenido.decode("utf-8-sig", errors="replace")
        lector = list(csv.reader(io.StringIO(texto)))
        rojos = [[False] * len(fila) for fila in lector]
        return lector, rojos

def importar_hoja_deudas(contenido: bytes, nombre_archivo: str) -> dict:
    filas, rojos = _leer_filas_y_colores(contenido, nombre_archivo)
    if len(filas) < 22:
        raise ValueError("El archivo no tiene el formato esperado de tu hoja de control.")

    # 1. Tarjetas de crédito (Columna D = índice 3)
    tarjetas = [
        ("TC Stori", 27, 17, _a_float(filas[2][5] if len(filas[2]) > 5 else 0)),
        ("TC Nu", 12, 22, _a_float(filas[7][5] if len(filas[7]) > 5 else 0)),
        ("TC Didi", 12, 28, _a_float(filas[12][5] if len(filas[12]) > 5 else 0)),
        ("TC Klar", 1, 11, _a_float(filas[17][5] if len(filas[17]) > 5 else 0)),
    ]

    # 2. Extras (Filas 1 a 4, columnas H, I, J = índices 7, 8, 9)
    extras = []
    for r in range(1, 5):
        if len(filas[r]) > 9 and filas[r][8]:
            f_raw = filas[r][7]
            fecha_iso = f_raw.strftime("%Y-%m-%d") if isinstance(f_raw, (date, datetime)) else str(f_raw).strip()
            extras.append((str(filas[r][8]).strip(), _a_float(filas[r][9]), fecha_iso))

    # 3. Baalak W (Fila 3, col B = índice 1)
    saldo_baalak = _a_float(filas[3][1] if len(filas[3]) > 1 else 0)

    # 4. Bloques de préstamos semanales en fila 20 (índice 19)
    # Columnas: Didi préstamo (3), Didi crédito (7), CredMex (11), MercadoPago (15), Stori (19), Nelo (23), Nu (27)
    bloques_cols = [3, 7, 11, 15, 19, 23, 27]
    fila_nombres = filas[19]
    fila_cuotas = filas[20]
    fila_saldos = filas[21]

    with get_conn() as conn:
        # Limpiar carga previa para evitar duplicados al reimportar
        conn.execute("DELETE FROM fp_cuotas")
        conn.execute("DELETE FROM fp_cuentas")

        # Insertar Tarjetas
        for nombre, corte, vence, saldo in tarjetas:
            estado = "activa" if saldo > 0 else "liquidada"
            conn.execute("""
                INSERT INTO fp_cuentas (nombre, categoria, saldo_inicial, saldo_pendiente, cuota_referencia,
                                        frecuencia, dia_corte, dia_vencimiento, estado)
                VALUES (?, 'tarjeta', ?, ?, 0, 'mensual', ?, ?, ?)
            """, (nombre, saldo, saldo, corte, vence, estado))

        # Insertar Extras
        for nombre, saldo, fecha_lim in extras:
            conn.execute("""
                INSERT INTO fp_cuentas (nombre, categoria, saldo_inicial, saldo_pendiente, cuota_referencia,
                                        frecuencia, fecha_limite, estado)
                VALUES (?, 'extra', ?, ?, ?, 'unico', ?, 'activa')
            """, (nombre, saldo, saldo, saldo, fecha_lim))

        # Insertar Baalak W congelada hasta junio 2027
        if saldo_baalak > 0:
            conn.execute("""
                INSERT INTO fp_cuentas (nombre, categoria, saldo_inicial, saldo_pendiente, cuota_referencia,
                                        frecuencia, fecha_limite, estado, notas)
                VALUES ('Baalak W', 'congelada', ?, ?, 0, 'semanal', '2027-06-01', 'congelada', 'Convenio laboral congelado hasta junio')
            """, (saldo_baalak, saldo_baalak))

        # Insertar Préstamos del calendario y sus filas desde fila 23 (índice 22)
        total_cuotas = 0
        for col in bloques_cols:
            if col >= len(fila_nombres) or not fila_nombres[col]:
                continue
            nombre = str(fila_nombres[col]).strip()
            cuota_ref = _a_float(fila_cuotas[col + 2]) if col + 2 < len(fila_cuotas) else 0.0
            saldo_pend = _a_float(fila_saldos[col + 2]) if col + 2 < len(fila_saldos) else 0.0

            cur = conn.execute("""
                INSERT INTO fp_cuentas (nombre, categoria, saldo_inicial, saldo_pendiente, cuota_referencia,
                                        frecuencia, estado)
                VALUES (?, 'prestamo', ?, ?, ?, 'semanal', 'activa')
            """, (nombre, saldo_pend, saldo_pend, cuota_ref))
            cuenta_id = cur.lastrowid

            for r_idx in range(22, len(filas)):
                fila = filas[r_idx]
                if col + 1 >= len(fila):
                    continue
                f_val = fila[col]
                m_val = _a_float(fila[col + 1])
                if not f_val or m_val <= 0:
                    continue

                fecha_iso = f_val.strftime("%Y-%m-%d") if isinstance(f_val, (date, datetime)) else str(f_val).strip()[:10]
                ya_pagado = 1 if (rojos[r_idx][col] or rojos[r_idx][col + 1]) else 0

                conn.execute("""
                    INSERT INTO fp_cuotas (cuenta_id, fecha_programada, monto, pagado, fecha_pago)
                    VALUES (?, ?, ?, ?, ?)
                """, (cuenta_id, fecha_iso, m_val, ya_pagado, date.today().isoformat() if ya_pagado else None))
                total_cuotas += 1

        conn.commit()

    return {"ok": True, "cuotas_importadas": total_cuotas}