# core/recordatorios/convenios_cache.py
"""Carga y guardado de los mensajes de convenios generados por el job."""
from core.rutas_recordatorios import CONVENIOS_CACHE, cargar_json, guardar_json
import datetime

DIAS_REAPARICION_DESCARTADO = 7
DEFAULT = {"generado_en": "", "items": []}


def cargar() -> dict:
    data = cargar_json(CONVENIOS_CACHE, None)
    if not isinstance(data, dict) or "items" not in data:
        return {"generado_en": "", "items": []}
    return data


def guardar(data: dict) -> None:
    guardar_json(CONVENIOS_CACHE, data)


def _sigue_descartado(item: dict, hoy: datetime.date) -> bool:
    if not item.get("descartado"):
        return False
    fecha_str = (item.get("descartado_el") or "").strip()
    if not fecha_str:
        # Si venía de la versión anterior sin fecha, reactivar para evitar bloqueos permanentes
        return False
    try:
        fecha_desc = datetime.date.fromisoformat(fecha_str)
        return (hoy - fecha_desc).days < DIAS_REAPARICION_DESCARTADO
    except Exception:
        return False


def upsert_por_convenio(data: dict, item: dict) -> str:
    """
    Actualiza el registro existente del convenio o lo inserta si no existe.
    Si fue descartado hace menos de DIAS_REAPARICION_DESCARTADO días, conserva el descarte;
    pasado ese tiempo lo reactiva automáticamente.
    """
    hoy = datetime.date.today()
    items = data.setdefault("items", [])
    cid = item.get("convenio_id")

    for i, existente in enumerate(items):
        if existente.get("convenio_id") == cid:
            if _sigue_descartado(existente, hoy):
                item["descartado"] = True
                item["descartado_el"] = existente.get("descartado_el", hoy.isoformat())
            else:
                item["descartado"] = False
                item["descartado_el"] = ""
            items[i] = item
            return "actualizado"

    item.setdefault("descartado_el", "")
    items.append(item)
    return "nuevo"


def depurar_duplicados(data: dict) -> None:
    """Mantiene solo el registro más reciente por convenio_id."""
    hoy = datetime.date.today()
    items = data.get("items", [])
    vistos: dict[int, dict] = {}
    sin_cid: list[dict] = []

    for it in items:
        cid = it.get("convenio_id")
        if cid is None:
            sin_cid.append(it)
            continue
        prev = vistos.get(cid)
        if prev is not None and _sigue_descartado(prev, hoy):
            it["descartado"] = True
            it["descartado_el"] = prev.get("descartado_el", hoy.isoformat())
        vistos[cid] = it

    data["items"] = sin_cid + list(vistos.values())


def marcar_descartado(idx: int) -> bool:
    data = cargar()
    items = data.get("items", [])
    if not (0 <= idx < len(items)):
        return False
    items[idx]["descartado"] = True
    items[idx]["descartado_el"] = datetime.date.today().isoformat()
    guardar(data)
    return True


def borrar_todo() -> None:
    if CONVENIOS_CACHE.exists():
        CONVENIOS_CACHE.unlink()