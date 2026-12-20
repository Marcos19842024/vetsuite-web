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


def _normalizar_fecha(val) -> str:
    if isinstance(val, (date, datetime)):
        return val.strftime("%Y-%m-%d")
    s = str(val or "").strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _es_celda_roja(cell) -> bool:
    fill = getattr(cell, "fill", None)
    if not fill or not fill.fill_type or fill.fill_type == "none":
        return False
    fg = getattr(cell, "fgColor", None)
    rgb = str(getattr(fg, "rgb", "") or "").upper()
    if len(rgb) >= 6:
        hex6 = rgb[-6:]
        try:
            r, g, b = int(hex6[0:2], 16), int(hex6[2:4], 16), int(hex6[4:6], 16)
            if r > 180 and g < 130 and b < 130:
                return True
        except ValueError:
            pass
    return False


def _cargar_matriz(contenido: bytes, nombre_archivo: str):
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


def _extraer_tabla_resumen_izquierda(filas):
    """Lee la mini-tabla superior izquierda (Préstamos, Créditos, Caja, Baalak W)."""
    baalak = 0.0
    for r in range(min(15, len(filas))):
        fila = filas[r]
        if len(fila) >= 2:
            etiqueta = str(fila[0] or "").strip().lower()
            if etiqueta == "baalak w":
                baalak = _a_float(fila[1])
    return baalak


def _extraer_tablas_tarjetas(filas):
    """Detecta cada mini-tabla vertical que empieza con 'TC '."""
    tarjetas = []
    for r in range(min(25, len(filas))):
        for c in range(len(filas[r])):
            txt = str(filas[r][c] or "").strip()
            if txt.upper().startswith("TC "):
                corte, vence, deuda = None, None, 0.0
                # Leer exclusivamente las siguientes 4 filas dentro del ancho de esta mini-tabla (c..c+4)
                for dr in range(1, 5):
                    if r + dr >= len(filas):
                        break
                    sub = filas[r + dr]
                    for dc in range(c, min(c + 5, len(sub))):
                        celda = str(sub[dc] or "").strip().lower()
                        if celda.startswith("fecha de corte"):
                            digitos = "".join(ch for ch in celda if ch.isdigit())
                            if digitos:
                                corte = int(digitos)
                        elif celda.startswith("vence"):
                            digitos = "".join(ch for ch in celda if ch.isdigit())
                            if digitos:
                                vence = int(digitos)
                        elif "deuda pendiente" in celda:
                            for vc in range(dc + 1, min(dc + 4, len(sub))):
                                val = _a_float(sub[vc])
                                if val > 0:
                                    deuda = val
                                    break
                tarjetas.append({
                    "nombre": txt,
                    "dia_corte": corte,
                    "dia_vencimiento": vence,
                    "saldo": deuda,
                })
    return tarjetas


def _extraer_tabla_extras(filas):
    """Detecta la tabla con encabezado 'Extras' y lee solo sus filas hasta 'Total'."""
    extras = []
    for r in range(min(15, len(filas))):
        for c in range(len(filas[r])):
            if str(filas[r][c] or "").strip().lower() == "extras":
                for dr in range(r + 1, min(r + 15, len(filas))):
                    sub = filas[dr]
                    if c + 2 >= len(sub):
                        continue
                    fecha = _normalizar_fecha(sub[c])
                    concepto = str(sub[c + 1] or "").strip()
                    monto = _a_float(sub[c + 2])
                    if concepto.lower() == "total":
                        return extras
                    if fecha and concepto and monto > 0:
                        extras.append({
                            "nombre": concepto,
                            "fecha_limite": fecha,
                            "saldo": monto,
                        })
                return extras
    return extras


def _extraer_tablas_prestamos(filas, rojos):
    """
    Detecta cada tabla vertical con encabezado exacto: [Fecha | Pago | Restan].
    Lee el título 3 filas arriba en esa misma columna y extrae sus filas hasta que acabe la tabla.
    """
    prestamos = []
    fila_header = None
    cols_fecha = []

    for r in range(len(filas)):
        row_norm = [str(x or "").strip().lower() for x in filas[r]]
        encontradas = []
        for c in range(len(row_norm) - 2):
            if row_norm[c] == "fecha" and row_norm[c + 1] == "pago" and row_norm[c + 2] == "restan":
                encontradas.append(c)
        if len(encontradas) >= 2:
            fila_header = r
            cols_fecha = encontradas
            break

    if fila_header is None:
        raise ValueError("No se encontraron tablas con columnas 'Fecha | Pago | Restan'.")

    for col in cols_fecha:
        # El nombre del préstamo está 3 filas arriba (o la primera celda no vacía entre fila_header-3 y fila_header-1)
        nombre = ""
        for up in (3, 4, 2):
            if fila_header - up >= 0 and col < len(filas[fila_header - up]):
                cand = str(filas[fila_header - up][col] or "").strip()
                if cand and "aprox" not in cand.lower() and "pendiente" not in cand.lower():
                    nombre = cand
                    break
        if not nombre:
            nombre = f"Préstamo Col {col + 1}"

        # Cuota aprox (2 filas arriba) y Deuda pendiente (1 fila arriba)
        cuota_ref = 0.0
        saldo_pend = 0.0
        for up in (1, 2):
            if fila_header - up >= 0:
                sub = filas[fila_header - up]
                lbl = str(sub[col] if col < len(sub) else "").lower()
                val = 0.0
                for vc in range(col + 1, min(col + 3, len(sub))):
                    if _a_float(sub[vc]) > 0:
                        val = _a_float(sub[vc])
                        break
                if "aprox" in lbl:
                    cuota_ref = val
                elif "pendiente" in lbl:
                    saldo_pend = val

        # Extraer filas de esta tabla aislada (col = Fecha, col+1 = Pago)
        cuotas = []
        for r in range(fila_header + 1, len(filas)):
            sub = filas[r]
            if col + 1 >= len(sub):
                continue
            fecha_iso = _normalizar_fecha(sub[col])
            monto = _a_float(sub[col + 1])
            if not fecha_iso:
                continue
            if monto > 0:
                pagado = 1 if (rojos[r][col] or rojos[r][col + 1]) else 0
                cuotas.append({
                    "fecha": fecha_iso,
                    "monto": monto,
                    "pagado": pagado,
                })

        prestamos.append({
            "nombre": nombre,
            "cuota_ref": cuota_ref,
            "saldo_pend": saldo_pend,
            "cuotas": cuotas,
        })

    return prestamos


def importar_hoja_deudas(contenido: bytes, nombre_archivo: str) -> dict:
    filas, rojos = _cargar_matriz(contenido, nombre_archivo)

    saldo_baalak = _extraer_tabla_resumen_izquierda(filas)
    tarjetas = _extraer_tablas_tarjetas(filas)
    extras = _extraer_tabla_extras(filas)
    prestamos = _extraer_tablas_prestamos(filas, rojos)

    with get_conn() as conn:
        conn.execute("DELETE FROM fp_cuotas")
        conn.execute("DELETE FROM fp_cuentas")

        for t in tarjetas:
            estado = "activa" if t["saldo"] > 0 else "liquidada"
            conn.execute("""
                INSERT INTO fp_cuentas (nombre, categoria, saldo_inicial, saldo_pendiente, cuota_referencia,
                                        frecuencia, dia_corte, dia_vencimiento, estado)
                VALUES (?, 'tarjeta', ?, ?, 0, 'mensual', ?, ?, ?)
            """, (t["nombre"], t["saldo"], t["saldo"], t["dia_corte"], t["dia_vencimiento"], estado))

        for ex in extras:
            conn.execute("""
                INSERT INTO fp_cuentas (nombre, categoria, saldo_inicial, saldo_pendiente, cuota_referencia,
                                        frecuencia, fecha_limite, estado)
                VALUES (?, 'extra', ?, ?, ?, 'unico', ?, 'activa')
            """, (ex["nombre"], ex["saldo"], ex["saldo"], ex["saldo"], ex["fecha_limite"]))

        if saldo_baalak > 0:
            conn.execute("""
                INSERT INTO fp_cuentas (nombre, categoria, saldo_inicial, saldo_pendiente, cuota_referencia,
                                        frecuencia, fecha_limite, estado, notas)
                VALUES ('Baalak W', 'congelada', ?, ?, 0, 'semanal', '2027-06-01', 'congelada', 'Convenio laboral congelado hasta junio')
            """, (saldo_baalak, saldo_baalak))

        total_cuotas = 0
        hoy_iso = date.today().isoformat()

        for p in prestamos:
            saldo = p["saldo_pend"]
            cur = conn.execute("""
                INSERT INTO fp_cuentas (nombre, categoria, saldo_inicial, saldo_pendiente, cuota_referencia,
                                        frecuencia, estado)
                VALUES (?, 'prestamo', ?, ?, ?, 'semanal', 'activa')
            """, (p["nombre"], saldo, saldo, p["cuota_ref"]))
            cuenta_id = cur.lastrowid

            for q in p["cuotas"]:
                conn.execute("""
                    INSERT INTO fp_cuotas (cuenta_id, fecha_programada, monto, pagado, fecha_pago)
                    VALUES (?, ?, ?, ?, ?)
                """, (cuenta_id, q["fecha"], q["monto"], q["pagado"], hoy_iso if q["pagado"] else None))
                total_cuotas += 1

        conn.commit()

    return {
        "ok": True,
        "cuotas_importadas": total_cuotas,
        "prestamos_detectados": len(prestamos),
        "tarjetas_detectadas": len(tarjetas),
        "extras_detectados": len(extras),
    }