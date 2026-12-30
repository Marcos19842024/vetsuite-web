import io
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path
import openpyxl

from shared.db import get_conn
from shared.rutas import INVENTARIOS_DIR, JSON_DIR
from shared.json_store import leer_json, guardar_json

CODIGOS_PERMANENTES_FILE = JSON_DIR / "inventarios_codigos.json"

def _norm(txt) -> str:
    s = str(txt or "").strip().lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return " ".join(s.split())

def _buscar_col(headers_norm: list[str], *candidatos: str, default: int | None = None) -> int | None:
    for cand in candidatos:
        c_norm = _norm(cand)
        for idx, h in enumerate(headers_norm):
            if h == c_norm or h.startswith(c_norm):
                return idx
    return default

def _detectar_fila_encabezados(ws) -> tuple[int, list[str]]:
    for idx_fila, row in enumerate(ws.iter_rows(min_row=1, max_row=15, values_only=True), start=1):
        norm = [_norm(v) for v in row]
        if any(h in ("codigo", "codigo de barras", "descripcion1", "stock inicial") for h in norm):
            return idx_fila, norm
    return 1, [_norm(c.value) for c in ws[1]]

def _to_float(val) -> float:
    if val is None or str(val).strip() == "":
        return 0.0
    try:
        return float(str(val).replace(",", ".").strip())
    except ValueError:
        return 0.0

def _str_limpio(val) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    if isinstance(val, datetime):
        return val.strftime("%d/%m/%Y")
    return str(val).strip()

def _cargar_catalogo_codigos() -> dict[str, str]:
    return leer_json(CODIGOS_PERMANENTES_FILE, {})

def _guardar_codigo_permanente(codigo_qvet: str, codigo_barras: str) -> None:
    cod = str(codigo_qvet or "").strip()
    cb = str(codigo_barras or "").strip()
    if not cod or not cb:
        return
    catalogo = _cargar_catalogo_codigos()
    if catalogo.get(cod) != cb:
        catalogo[cod] = cb
        guardar_json(CODIGOS_PERMANENTES_FILE, catalogo)

def crear_sesion_conteo(ruta_excel: Path, nombre_sesion: str, sucursal: str, responsable: str = "") -> str:
    sesion_id = uuid.uuid4().hex[:8].upper()
    nombre_archivo = f"conteo_{sesion_id}{ruta_excel.suffix.lower()}"
    destino = INVENTARIOS_DIR / nombre_archivo
    destino.write_bytes(ruta_excel.read_bytes())

    wb = openpyxl.load_workbook(destino, data_only=True)
    ws = wb.active
    fila_header, headers_norm = _detectar_fila_encabezados(ws)
    rows = list(ws.iter_rows(min_row=fila_header + 1, values_only=True)) # type: ignore
    wb.close()

    if not rows:
        destino.unlink(missing_ok=True)
        raise ValueError("El archivo Excel de QVET no contiene filas de productos.")

    idx_cod = _buscar_col(headers_norm, "codigo", default=0)
    idx_cb = _buscar_col(headers_norm, "codigo de barras", default=1)
    idx_desc = _buscar_col(headers_norm, "descripcion1", "descripcion", default=2)
    idx_lote = _buscar_col(headers_norm, "referencia lote", "lote", default=7)
    idx_cad = _buscar_col(headers_norm, "caducidad lote", "caducidad", default=8)
    idx_ini = _buscar_col(headers_norm, "stock inicial", default=9)
    idx_obs = _buscar_col(headers_norm, "observaciones", default=12)

    titulo = nombre_sesion.strip() or f"Lista {sucursal.title()}"
    if responsable.strip():
        titulo = f"{titulo} ({responsable.strip()})"

    catalogo_cb = _cargar_catalogo_codigos()
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M")

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO inv_conteo_sesiones (id, nombre, sucursal, archivo_original, creado_en)
            VALUES (?, ?, ?, ?, ?)
            """,
            (sesion_id, titulo, sucursal, nombre_archivo, ahora),
        )

        for fila_num, r in enumerate(rows, start=fila_header + 1):
            if not any(r):
                continue
            cod = _str_limpio(r[idx_cod] if idx_cod is not None and idx_cod < len(r) else "")
            desc = _str_limpio(r[idx_desc] if idx_desc is not None and idx_desc < len(r) else "")
            if not cod and not desc:
                continue

            cb_excel = _str_limpio(r[idx_cb] if idx_cb is not None and idx_cb < len(r) else "")
            if cb_excel and cb_excel != cod:
                _guardar_codigo_permanente(cod, cb_excel)
            cb_efectivo = cb_excel or catalogo_cb.get(cod, "")

            stock_ini = _to_float(r[idx_ini] if idx_ini is not None and idx_ini < len(r) else 0)
            obs = _str_limpio(r[idx_obs] if idx_obs is not None and idx_obs < len(r) else "")

            conn.execute(
                """
                INSERT INTO inv_conteo_lineas (
                    sesion_id, fila_excel, codigo, codigo_barras, descripcion,
                    lote, caducidad, stock_inicial, cantidad_inventario, diferencia, contado, observaciones
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?)
                """,
                (
                    sesion_id,
                    fila_num,
                    cod,
                    cb_efectivo,
                    desc,
                    _str_limpio(r[idx_lote] if idx_lote is not None and idx_lote < len(r) else ""),
                    _str_limpio(r[idx_cad] if idx_cad is not None and idx_cad < len(r) else ""),
                    stock_ini,
                    obs,
                ),
            )
    return sesion_id

def obtener_datos_sesion(sesion_id: str | None = None) -> dict:
    with get_conn() as conn:
        sesiones_rows = conn.execute(
            """
            SELECT s.id, s.nombre, s.sucursal, s.creado_en,
                   COUNT(l.id) AS total,
                   COALESCE(SUM(CASE WHEN l.contado = 1 THEN 1 ELSE 0 END), 0) AS contados
            FROM inv_conteo_sesiones s
            LEFT JOIN inv_conteo_lineas l ON l.sesion_id = s.id
            GROUP BY s.id
            ORDER BY s.rowid DESC
            """
        ).fetchall()

        sesiones = [dict(r) for r in sesiones_rows]
        if not sesiones:
            return {"sesiones": [], "activa": None, "lineas": [], "resumen": {}}

        id_obj = sesion_id if (sesion_id and any(s["id"] == sesion_id for s in sesiones)) else sesiones[0]["id"]
        activa = next(s for s in sesiones if s["id"] == id_obj)

        lineas = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM inv_conteo_lineas WHERE sesion_id = ? ORDER BY fila_excel ASC",
                (id_obj,),
            ).fetchall()
        ]

    hoy = datetime.now().date()
    caducados = 0
    for l in lineas:
        l["alerta_cad"] = ""
        if l["caducidad"]:
            try:
                dias = (datetime.strptime(l["caducidad"][:10], "%d/%m/%Y").date() - hoy).days
                if dias < 0:
                    l["alerta_cad"] = "caducado"
                    caducados += 1
                elif dias <= 90:
                    l["alerta_cad"] = "proximo"
            except ValueError:
                pass

    resumen = {
        "total_filas": len(lineas),
        "contados": sum(1 for l in lineas if l["contado"] == 1),
        "con_diferencia": sum(1 for l in lineas if l["contado"] == 1 and l["diferencia"] != 0),
        "caducados": caducados,
    }
    return {"sesiones": sesiones, "activa": activa, "lineas": lineas, "resumen": resumen}

def registrar_escaneo(sesion_id: str, query: str, multiplicador: float = 1.0) -> dict:
    q = query.strip()
    if not q:
        return {"ok": False, "error": "Código vacío"}

    with get_conn() as conn:
        matches = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM inv_conteo_lineas
                WHERE sesion_id = ? AND (codigo_barras = ? OR codigo = ?)
                ORDER BY fila_excel ASC
                """,
                (sesion_id, q, q),
            ).fetchall()
        ]
        if not matches:
            matches = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT * FROM inv_conteo_lineas
                    WHERE sesion_id = ? AND descripcion LIKE ?
                    ORDER BY fila_excel ASC LIMIT 15
                    """,
                    (sesion_id, f"%{q}%"),
                ).fetchall()
            ]

        if not matches:
            return {"ok": False, "no_encontrado": True, "codigo": q}

        if len(matches) > 1:
            return {
                "ok": True,
                "requiere_seleccion": True,
                "multiplicador": multiplicador,
                "opciones": matches,
            }

        linea = matches[0]
        nueva_cant = round(linea["cantidad_inventario"] + multiplicador, 2)
        nueva_dif = round(nueva_cant - linea["stock_inicial"], 2)
        conn.execute(
            """
            UPDATE inv_conteo_lineas
            SET cantidad_inventario = ?, diferencia = ?, contado = 1
            WHERE id = ?
            """,
            (nueva_cant, nueva_dif, linea["id"]),
        )
        linea["cantidad_inventario"] = nueva_cant
        linea["diferencia"] = nueva_dif
        linea["contado"] = 1

    return {"ok": True, "requiere_seleccion": False, "linea": linea}

def actualizar_linea_conteo(
    sesion_id: str,
    linea_id: int,
    cantidad: float | None = None,
    sumar: float | None = None,
    lote: str | None = None,
    caducidad: str | None = None,
    observaciones: str | None = None,
    vincular_cb: str | None = None,
) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM inv_conteo_lineas WHERE id = ? AND sesion_id = ?",
            (linea_id, sesion_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "Línea no encontrada"}

        nueva_cant = row["cantidad_inventario"]
        if sumar is not None:
            nueva_cant = round(nueva_cant + sumar, 2)
        elif cantidad is not None:
            nueva_cant = round(cantidad, 2)

        nueva_dif = round(nueva_cant - row["stock_inicial"], 2)
        nuevo_lote = row["lote"] if lote is None else lote.strip()
        nueva_cad = row["caducidad"] if caducidad is None else caducidad.strip()
        nueva_obs = row["observaciones"] if observaciones is None else observaciones.strip()
        nuevo_cb = row["codigo_barras"]

        if vincular_cb and vincular_cb.strip():
            nuevo_cb = vincular_cb.strip()
            _guardar_codigo_permanente(row["codigo"], nuevo_cb)

        conn.execute(
            """
            UPDATE inv_conteo_lineas
            SET cantidad_inventario = ?, diferencia = ?, contado = 1,
                lote = ?, caducidad = ?, observaciones = ?, codigo_barras = ?
            WHERE id = ?
            """,
            (nueva_cant, nueva_dif, nuevo_lote, nueva_cad, nueva_obs, nuevo_cb, linea_id),
        )
        actualizado = dict(conn.execute("SELECT * FROM inv_conteo_lineas WHERE id = ?", (linea_id,)).fetchone())
    return {"ok": True, "linea": actualizado}

def exportar_excel_qvet_conteo(sesion_id: str) -> tuple[bytes, str]:
    with get_conn() as conn:
        sesion = conn.execute("SELECT * FROM inv_conteo_sesiones WHERE id = ?", (sesion_id,)).fetchone()
        if not sesion:
            raise ValueError("Sesión no encontrada")
        lineas = conn.execute(
            "SELECT * FROM inv_conteo_lineas WHERE sesion_id = ? ORDER BY fila_excel ASC",
            (sesion_id,),
        ).fetchall()

    ruta_orig = INVENTARIOS_DIR / sesion["archivo_original"]
    wb = openpyxl.load_workbook(ruta_orig)
    ws = wb.active

    _, headers_norm = _detectar_fila_encabezados(ws)
    idx_cant = _buscar_col(headers_norm, "cantidad inventario", "cantidad", default=10)
    idx_dif = _buscar_col(headers_norm, "diferencias", "diferencia", default=11)
    idx_obs = _buscar_col(headers_norm, "observaciones", "observacion", "notas", default=12)

    for l in lineas:
        r = l["fila_excel"]
        cant_final = l["cantidad_inventario"] if l["contado"] == 1 else l["stock_inicial"]
        dif_final = round(cant_final - l["stock_inicial"], 2) if l["contado"] == 1 else 0

        ws.cell(row=r, column=idx_cant + 1).value = cant_final # type: ignore
        ws.cell(row=r, column=idx_dif + 1).value = dif_final # type: ignore
        if idx_obs is not None and l["observaciones"]:
            ws.cell(row=r, column=idx_obs + 1).value = l["observaciones"] # type: ignore

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    nombre_descarga = f"QVET_Conteo_{sesion['sucursal']}_{sesion_id}.xlsx"
    return buf.getvalue(), nombre_descarga

def cerrar_y_limpiar_sesion(sesion_id: str) -> bool:
    with get_conn() as conn:
        sesion = conn.execute("SELECT * FROM inv_conteo_sesiones WHERE id = ?", (sesion_id,)).fetchone()
        if not sesion:
            return False
        archivo = sesion["archivo_original"]
        conn.execute("DELETE FROM inv_conteo_lineas WHERE sesion_id = ?", (sesion_id,))
        conn.execute("DELETE FROM inv_conteo_sesiones WHERE id = ?", (sesion_id,))

    (INVENTARIOS_DIR / archivo).unlink(missing_ok=True)
    return True