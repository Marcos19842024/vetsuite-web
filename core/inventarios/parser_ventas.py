import csv
import hashlib
import io
from datetime import datetime
from pathlib import Path
import openpyxl

from shared.db import get_conn
from core.inventarios.config import obtener_config


def _to_float(val) -> float:
    if val is None or val == "":
        return 0.0
    try:
        return float(str(val).replace(",", ".").strip())
    except ValueError:
        return 0.0


def _clasificar_sucursal(clinica_raw: str) -> str:
    txt = str(clinica_raw or "").strip().lower()
    if "prado" in txt or "animalia" in txt:
        return "prado"
    return "baalak"


def _normalizar_fecha_qvet(raw) -> str:
    if isinstance(raw, datetime):
        return raw.strftime("%Y-%m-%d")
    txt = str(raw or "").strip()
    if not txt:
        return ""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        try:
            return datetime.strptime(txt[:19], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return txt[:10]


def _leer_filas_archivo(ruta: Path) -> list[dict]:
    ext = ruta.suffix.lower()
    if ext == ".csv":
        contenido = ruta.read_text(encoding="utf-8-sig", errors="replace")
        muestra = contenido[:2048]
        delim = ";" if muestra.count(";") > muestra.count(",") else ","
        reader = csv.DictReader(io.StringIO(contenido), delimiter=delim)
        return [{str(k).strip(): v for k, v in row.items() if k} for row in reader]

    wb = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True)) # type: ignore
    wb.close()
    if not rows:
        return []
    headers = [str(h or "").strip() for h in rows[0]]
    resultado = []
    for r in rows[1:]:
        if not any(r):
            continue
        resultado.append({headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))})
    return resultado


def importar_detalle_ventas(ruta_archivo: Path) -> dict:
    cfg = obtener_config()
    secciones_validas = {s.upper() for s in cfg.get("secciones_incluidas", ["TIENDA"])}
    filas = _leer_filas_archivo(ruta_archivo)

    insertados = 0
    duplicados = 0
    servicios_omitidos = 0
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_conn() as conn:
        for row in filas:
            seccion = str(row.get("SECCION", "")).strip().upper()
            if secciones_validas and seccion not in secciones_validas:
                servicios_omitidos += 1
                continue

            fecha = _normalizar_fecha_qvet(row.get("FECHA"))
            producto = str(row.get("PRODUCTO") or row.get("DESCRIPCIÓN ALBARÁN") or "").strip()
            cliente = str(row.get("CLIENTE") or "PUBLICO EN GENERAL").strip()
            if not fecha or not producto:
                continue

            id_linea = str(row.get("IdLineaAlbaran") or "").strip()
            if not id_linea:
                huella = f"{fecha}|{row.get('ID ALBARAN','')}|{cliente}|{producto}|{row.get('CANTIDAD','')}"
                id_linea = "HASH_" + hashlib.sha1(huella.encode("utf-8")).hexdigest()[:16]

            sucursal = _clasificar_sucursal(row.get("CLINICA")) # type: ignore
            tel = str(row.get("TELSMS") or row.get("TEL1") or row.get("TEL2") or "").strip()
            cantidad = _to_float(row.get("CANTIDAD")) or 1.0
            costo = _to_float(row.get("UPC_FC")) or _to_float(row.get("UPC"))
            total = _to_float(row.get("TOTAL IMPORTE"))

            cur = conn.execute(
                """
                INSERT OR IGNORE INTO inv_ventas_crudas (
                    id_linea_albaran, fecha, sucursal, id_propietario, cliente,
                    telefono, mascota, cod_articulo, producto, seccion,
                    familia, subfamilia, cantidad, costo_unitario, total_importe, importado_en
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    id_linea,
                    fecha,
                    sucursal,
                    str(row.get("idPropietario") or "").strip(),
                    cliente,
                    tel,
                    str(row.get("MASCOTA") or "").strip(),
                    str(row.get("COD_INTERNO_ARTICULO") or "").strip(),
                    producto,
                    seccion,
                    str(row.get("FAMILIA") or "").strip().upper(),
                    str(row.get("SUBFAMILIA") or "").strip().upper(),
                    cantidad,
                    costo,
                    total,
                    ahora,
                ),
            )
            if cur.rowcount == 1:
                insertados += 1
            else:
                duplicados += 1

    return {
        "total_filas": len(filas),
        "insertados": insertados,
        "duplicados": duplicados,
        "servicios_omitidos": servicios_omitidos,
    }