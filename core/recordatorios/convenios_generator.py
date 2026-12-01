# core/recordatorios/convenios_generator.py
"""Genera y actualiza los mensajes de recordatorio de convenios vencidos / por vencer."""
import datetime
import hashlib

from core.recordatorios.convenios_cache import (
    cargar, depurar_duplicados, guardar, upsert_por_convenio,
)
from core.recordatorios.sucursales import nombre_clinica_activa
from shared.db import get_conn


def _fmt_monto(m: float) -> str:
    return f"{m:,.2f}"


def _fmt_fecha(iso: str) -> str:
    if not iso:
        return ""
    try:
        d = datetime.date.fromisoformat(iso)
        meses = [
            "enero", "febrero", "marzo", "abril", "mayo", "junio",
            "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
        ]
        return f"{d.day} de {meses[d.month - 1]} de {d.year}"
    except Exception:
        return iso


def _hash_item(item: dict) -> str:
    raw = f"{item['id']}|{item['mensaje']}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _texto_atraso(dias_atraso: int, pagos_atrasados: int) -> str:
    partes = []
    if pagos_atrasados > 0:
        partes.append(
            f"{pagos_atrasados} pago atrasado"
            if pagos_atrasados == 1
            else f"{pagos_atrasados} pagos atrasados"
        )
    if dias_atraso > 0:
        partes.append(
            "1 día de atraso"
            if dias_atraso == 1
            else f"{dias_atraso} días de atraso"
        )
    if not partes:
        return ""
    return f" ({' y '.join(partes)})"


def _mensaje_vencido(
    clinica: str,
    propietario: str,
    mascota: str,
    pendiente: float,
    fecha: str,
    dias_atraso: int,
    pagos_atrasados: int,
) -> str:
    detalle_atraso = _texto_atraso(dias_atraso, pagos_atrasados)
    return (
        f"Hola {propietario}, le saludamos de {clinica}.\n"
        f"Le recordamos que tiene un convenio de pago pendiente por {mascota} "
        f"con saldo de ${_fmt_monto(pendiente)}, vencido desde el {_fmt_fecha(fecha)}{detalle_atraso}.\n"
        f"Le agradecemos pasar a recepción o comunicarse para regularizar."
    )


def _mensaje_por_vencer(
    clinica: str,
    propietario: str,
    mascota: str,
    pendiente: float,
    fecha: str,
    dias_restantes: int,
) -> str:
    cuando = "vence hoy" if dias_restantes == 0 else (
        "vence mañana" if dias_restantes == 1 else f"vence en {dias_restantes} días ({_fmt_fecha(fecha)})"
    )
    return (
        f"Hola {propietario}, le saludamos de {clinica}.\n"
        f"Le recordamos que tiene un convenio de pago pendiente por {mascota} "
        f"con saldo de ${_fmt_monto(pendiente)}, el cual {cuando}.\n"
        f"Le agradecemos pasar a recepción o comunicarse para regularizar."
    )


def generar(conn=None, dias_por_vencer: int = 3) -> dict:
    """Recorre los convenios activos y crea o actualiza su único registro en el JSON.

    Devuelve {'nuevos': N, 'actualizados': A, 'omitidos': M, 'total': T}.
    """
    if conn is None:
        conn = get_conn()
        cerrar = True
    else:
        cerrar = False

    hoy = datetime.date.today()
    hoy_iso = hoy.isoformat()
    clinica = nombre_clinica_activa() or "Clínica Veterinaria Baalak"

    data = cargar()
    depurar_duplicados(data)
    data["generado_en"] = datetime.datetime.now().isoformat(timespec="seconds")

    rows = conn.execute(
        """SELECT c.*,
                  (SELECT COALESCE(SUM(importe), 0)
                   FROM convenios_pagos
                   WHERE convenio_id = c.id AND efectuado = 1) AS pagado,
                  (SELECT COUNT(*)
                   FROM convenios_pagos
                   WHERE convenio_id = c.id AND efectuado = 0 AND fecha != '' AND fecha < ?) AS pagos_atrasados
           FROM convenios c
           WHERE c.estado NOT IN ('pagado', 'cancelado')
             AND c.fecha_vencimiento != ''
           ORDER BY c.fecha_vencimiento ASC""",
        (hoy_iso,),
    ).fetchall()

    nuevos = 0
    actualizados = 0
    omitidos = 0
    cids_vigentes: set[int] = set()

    for r in rows:
        cid = r["id"]
        pendiente = float(r["monto_total"] or 0) - float(r["pagado"] or 0)
        if pendiente <= 0.01:
            omitidos += 1
            continue

        try:
            fv = datetime.date.fromisoformat(r["fecha_vencimiento"])
        except Exception:
            omitidos += 1
            continue

        dias = (fv - hoy).days
        pagos_atrasados = int(r["pagos_atrasados"] or 0)

        if dias < 0 or pagos_atrasados > 0:
            tipo = "vencido"
            dias_conteo = max(0, -dias)
            mensaje = _mensaje_vencido(
                clinica,
                r["propietario"] or "",
                r["mascota"] or "",
                pendiente,
                r["fecha_vencimiento"],
                dias_conteo,
                pagos_atrasados,
            )
        elif dias <= dias_por_vencer:
            tipo = "por_vencer"
            dias_conteo = dias
            mensaje = _mensaje_por_vencer(
                clinica,
                r["propietario"] or "",
                r["mascota"] or "",
                pendiente,
                r["fecha_vencimiento"],
                dias_conteo,
            )
        else:
            omitidos += 1
            continue

        cids_vigentes.add(cid)
        item = {
            "id": f"conv-{cid}",
            "convenio_id": cid,
            "folio": r["folio"] or "",
            "tipo": tipo,
            "propietario": r["propietario"] or "",
            "mascota": r["mascota"] or "",
            "telefono": r["telefono"] or "",
            "monto_total": float(r["monto_total"] or 0),
            "pagado": float(r["pagado"] or 0),
            "pendiente": pendiente,
            "fecha_vencimiento": r["fecha_vencimiento"],
            "dias": dias_conteo,
            "pagos_atrasados": pagos_atrasados,
            "mensaje": mensaje,
            "enviado": False,
            "descartado": False,
            "hash": "",
            "generado_en": data["generado_en"],
        }
        item["hash"] = _hash_item(item)

        accion = upsert_por_convenio(data, item)
        if accion == "nuevo":
            nuevos += 1
        else:
            actualizados += 1

    # Quitar del cache convenios que ya fueron liquidados o cancelados
    data["items"] = [
        it for it in data.get("items", [])
        if it.get("convenio_id") in cids_vigentes
    ]

    guardar(data)
    if cerrar:
        conn.close()

    return {
        "nuevos": nuevos,
        "actualizados": actualizados,
        "omitidos": omitidos,
        "total": len(data["items"]),
    }