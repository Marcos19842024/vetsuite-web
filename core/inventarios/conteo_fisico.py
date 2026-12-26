import io
import uuid
from datetime import datetime
from pathlib import Path
import openpyxl

from shared.rutas import INVENTARIOS_DIR, JSON_DIR
from shared.json_store import leer_json, guardar_json

CODIGOS_PERMANENTES_FILE = JSON_DIR / "inventarios_codigos.json"

# Almacén en memoria RAM de sesiones activas (no llena SQLite)
_SESIONES_MEMORIA: dict[str, dict] = {}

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
    nombre_archivo = f"tmp_conteo_{sesion_id}{ruta_excel.suffix.lower()}"
    destino = INVENTARIOS_DIR / nombre_archivo
    destino.write_bytes(ruta_excel.read_bytes())

    wb = openpyxl.load_workbook(destino, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True)) # type: ignore
    wb.close()

    if len(rows) < 2:
        destino.unlink(missing_ok=True)
        raise ValueError("El archivo Excel de QVET no contiene filas de productos.")

    headers = [str(h or "").strip().lower() for h in rows[0]]
    idx_cod = headers.index("código") if "código" in headers else 0
    idx_cb = headers.index("código de barras") if "código de barras" in headers else 1
    idx_desc = headers.index("descripción1") if "descripción1" in headers else 2
    idx_lote = headers.index("referencia lote") if "referencia lote" in headers else 7
    idx_cad = headers.index("caducidad lote") if "caducidad lote" in headers else 8
    idx_ini = headers.index("stock inicial") if "stock inicial" in headers else 9
    idx_obs = next((i for i, h in enumerate(headers) if h.startswith("observaciones")), 12)

    catalogo_cb = _cargar_catalogo_codigos()
    hoy = datetime.now().date()
    lineas = []

    for fila_num, r in enumerate(rows[1:], start=2):
        if not any(r):
            continue
        cod = _str_limpio(r[idx_cod] if idx_cod < len(r) else "")
        desc = _str_limpio(r[idx_desc] if idx_desc < len(r) else "")
        if not cod and not desc:
            continue

        cb_excel = _str_limpio(r[idx_cb] if idx_cb < len(r) else "")
        # Si QVET trae CB, lo aprendemos; si viene vacío, usamos el guardado en memoria permanente
        if cb_excel and cb_excel != cod:
            _guardar_codigo_permanente(cod, cb_excel)
        cb_efectivo = cb_excel or catalogo_cb.get(cod, "")

        cad = _str_limpio(r[idx_cad] if idx_cad < len(r) else "")
        alerta_cad = ""
        if cad:
            try:
                dias = (datetime.strptime(cad[:10], "%d/%m/%Y").date() - hoy).days
                if dias < 0:
                    alerta_cad = "caducado"
                elif dias <= 90:
                    alerta_cad = "proximo"
            except ValueError:
                pass

        lineas.append({
            "id": fila_num,
            "fila_excel": fila_num,
            "codigo": cod,
            "codigo_barras": cb_efectivo,
            "descripcion": desc,
            "lote": _str_limpio(r[idx_lote] if idx_lote < len(r) else ""),
            "caducidad": cad,
            "alerta_cad": alerta_cad,
            "stock_inicial": _to_float(r[idx_ini] if idx_ini < len(r) else 0),
            "cantidad_inventario": 0.0,
            "diferencia": 0.0,
            "contado": 0,
            "observaciones": _str_limpio(r[idx_obs] if idx_obs < len(r) else ""),
        })

    titulo = nombre_sesion.strip() or f"Lista {sucursal.title()}"
    if responsable.strip():
        titulo = f"{titulo} ({responsable.strip()})"

    _SESIONES_MEMORIA[sesion_id] = {
        "id": sesion_id,
        "nombre": titulo,
        "sucursal": sucursal,
        "archivo_tmp": nombre_archivo,
        "creado_en": datetime.now().strftime("%H:%M"),
        "lineas": lineas,
    }
    return sesion_id

def obtener_datos_sesion(sesion_id: str | None = None) -> dict:
    sesiones = [
        {
            "id": s["id"],
            "nombre": s["nombre"],
            "sucursal": s["sucursal"],
            "creado_en": s["creado_en"],
            "total": len(s["lineas"]),
            "contados": sum(1 for l in s["lineas"] if l["contado"] == 1),
        }
        for s in reversed(list(_SESIONES_MEMORIA.values()))
    ]
    if not sesiones:
        return {"sesiones": [], "activa": None, "lineas": [], "resumen": {}}

    id_obj = sesion_id if (sesion_id and sesion_id in _SESIONES_MEMORIA) else sesiones[0]["id"]
    sesion = _SESIONES_MEMORIA[id_obj]
    lineas = sesion["lineas"]

    resumen = {
        "total_filas": len(lineas),
        "contados": sum(1 for l in lineas if l["contado"] == 1),
        "con_diferencia": sum(1 for l in lineas if l["contado"] == 1 and l["diferencia"] != 0),
        "caducados": sum(1 for l in lineas if l["alerta_cad"] == "caducado"),
    }
    return {
        "sesiones": sesiones,
        "activa": {"id": sesion["id"], "nombre": sesion["nombre"], "sucursal": sesion["sucursal"]},
        "lineas": lineas,
        "resumen": resumen,
    }

def registrar_escaneo(sesion_id: str, query: str, multiplicador: float = 1.0) -> dict:
    sesion = _SESIONES_MEMORIA.get(sesion_id)
    if not sesion:
        return {"ok": False, "error": "La sesión expiró o fue cerrada."}

    q = query.strip()
    if not q:
        return {"ok": False, "error": "Código vacío"}

    lineas = sesion["lineas"]
    matches = [l for l in lineas if l["codigo_barras"] == q or l["codigo"] == q]
    if not matches:
        q_low = q.lower()
        matches = [l for l in lineas if q_low in l["descripcion"].lower()][:15]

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
    linea["cantidad_inventario"] = round(linea["cantidad_inventario"] + multiplicador, 2)
    linea["contado"] = 1
    linea["diferencia"] = round(linea["cantidad_inventario"] - linea["stock_inicial"], 2)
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
    sesion = _SESIONES_MEMORIA.get(sesion_id)
    if not sesion:
        return {"ok": False, "error": "Sesión no encontrada"}

    linea = next((l for l in sesion["lineas"] if l["id"] == linea_id), None)
    if not linea:
        return {"ok": False, "error": "Línea no encontrada"}

    if sumar is not None:
        linea["cantidad_inventario"] = round(linea["cantidad_inventario"] + sumar, 2)
    elif cantidad is not None:
        linea["cantidad_inventario"] = round(cantidad, 2)

    if lote is not None:
        linea["lote"] = lote.strip()
    if caducidad is not None:
        linea["caducidad"] = caducidad.strip()
    if observaciones is not None:
        linea["observaciones"] = observaciones.strip()
    if vincular_cb and vincular_cb.strip():
        cb_limpio = vincular_cb.strip()
        linea["codigo_barras"] = cb_limpio
        _guardar_codigo_permanente(linea["codigo"], cb_limpio)

    linea["contado"] = 1
    linea["diferencia"] = round(linea["cantidad_inventario"] - linea["stock_inicial"], 2)
    return {"ok": True, "linea": linea}

def exportar_excel_qvet_conteo(sesion_id: str) -> tuple[bytes, str]:
    sesion = _SESIONES_MEMORIA.get(sesion_id)
    if not sesion:
        raise ValueError("Sesión no encontrada o ya finalizada")

    ruta_orig = INVENTARIOS_DIR / sesion["archivo_tmp"]
    wb = openpyxl.load_workbook(ruta_orig)
    ws = wb.active

    headers = [str(c.value or "").strip().lower() for c in ws[1]] # type: ignore
    col_dif = (headers.index("diferencias") + 1) if "diferencias" in headers else 12
    col_obs = next((i + 1 for i, h in enumerate(headers) if h.startswith("observaciones")), 13)

    for l in sesion["lineas"]:
        r = l["fila_excel"]
        dif_final = round(l["cantidad_inventario"] - l["stock_inicial"], 2) if l["contado"] == 1 else 0
        ws.cell(row=r, column=col_dif).value = dif_final # type: ignore
        if l["observaciones"]:
            ws.cell(row=r, column=col_obs).value = l["observaciones"] # type: ignore

    buf = io.BytesIO()
    wb.save(buf)
    nombre_descarga = f"QVET_Conteo_{sesion['sucursal']}_{sesion_id}.xlsx"
    return buf.getvalue(), nombre_descarga

def cerrar_y_limpiar_sesion(sesion_id: str) -> bool:
    sesion = _SESIONES_MEMORIA.pop(sesion_id, None)
    if not sesion:
        return False
    ruta_tmp = INVENTARIOS_DIR / sesion["archivo_tmp"]
    ruta_tmp.unlink(missing_ok=True)
    return True