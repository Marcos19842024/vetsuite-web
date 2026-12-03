# core/recordatorios/cpc_service.py
"""
Puente entre el módulo Cuentas por Cobrar (SQLite) y Recordatorios.
Lee directo de cpc_clientes/cpc_albaranes para mantener saldos y plantillas al día.
"""
from __future__ import annotations

from datetime import date, datetime
from shared.db import get_conn
from shared.texto import normalizar_texto
from core.cuentas_por_cobrar import bitacora, calculos, config as cpc_config, whatsapp as cpc_whatsapp
from core.recordatorios import envio, historial
from core.recordatorios.sucursales import sucursal_activa


def _coincide_sucursal(sucursal_cliente: str, activa_id: str, activa_nombre: str) -> bool:
    sc = normalizar_texto(sucursal_cliente or "")
    if not sc or sc == "ambas":
        return True
    aid = normalizar_texto(activa_id or "")
    anom = normalizar_texto(activa_nombre or "")
    if "baalak" in sc or "central" in sc:
        return "baalak" in aid or "baalak" in anom or "central" in anom
    if "prado" in sc or "animalia" in sc:
        return "prado" in aid or "animalia" in anom
    return True


def _promesa_vigente(conn, cid: int):
    return conn.execute(
        """SELECT promesa_fecha, promesa_monto FROM cpc_bitacora
           WHERE cpc_cliente_id = ? AND resultado = 'promesa_pago'
             AND promesa_fecha != '' AND promesa_fecha >= ?
           ORDER BY fecha DESC, hora DESC, id DESC LIMIT 1""",
        (cid, date.today().isoformat()),
    ).fetchone()


def listar_pendientes(plantilla_clave: str = "") -> tuple[list[dict], dict]:
    cfg = cpc_config.cargar_config()
    plantillas = cfg.get("plantillas_whatsapp", {})
    clave = plantilla_clave if plantilla_clave in plantillas else cfg.get("plantilla_activa", "recordatorio_amable")
    if clave not in plantillas and plantillas:
        clave = next(iter(plantillas.keys()))

    activa = sucursal_activa()
    act_id = activa.get("id", "")
    act_nom = activa.get("nombre", "")

    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT * FROM cpc_clientes
            WHERE es_institucional = 0
                AND es_convenio = 0
                AND es_colaborador = 0
                AND saldo > 0
                AND estado IN ('pendiente', 'contactado', 'promesa_pago', 'vencido')
            ORDER BY dias_antiguedad DESC, saldo DESC, nombre COLLATE NOCASE ASC"""
        ).fetchall()

        items = []
        for r in rows:
            cli = dict(r)
            tel = (cli.get("telefono") or "").strip()
            if not tel:
                continue
            if not _coincide_sucursal(cli.get("sucursal", ""), act_id, act_nom):
                continue

            cli["dias_antiguedad"] = calculos.dias_antiguedad(cli.get("fecha_mas_antigua", ""))
            cli["semaforo"] = calculos.semaforo(cli["dias_antiguedad"])

            albaranes = [
                dict(a) for a in conn.execute(
                    "SELECT * FROM cpc_albaranes WHERE cpc_cliente_id = ? AND deuda > 0 ORDER BY fecha_albaran ASC",
                    (cli["id"],),
                ).fetchall()
            ]

            ctx = cpc_whatsapp.construir_contexto(cli, albaranes)

            clave_usar = clave
            if clave_usar == "promesa_seguimiento":
                prom = _promesa_vigente(conn, cli["id"])
                ctx["promesa_fecha"] = prom["promesa_fecha"] if prom else ""
                ctx["promesa_monto"] = f"{float(prom['promesa_monto']):,.2f}" if prom and prom["promesa_monto"] else ""
                ok, _ = cpc_whatsapp.validar_placeholders(clave_usar, ctx)
                if not ok:
                    clave_usar = "recordatorio_amable" if "recordatorio_amable" in plantillas else clave

            texto_plantilla = plantillas.get(clave_usar, "")
            mensaje = cpc_whatsapp.renderizar(texto_plantilla, ctx) if texto_plantilla else ""
            enviado = bool(mensaje and historial.ya_fue_enviado(tel, "cpc", mensaje))

            items.append({
                "id": cli["id"],
                "nombre": cli["nombre"],
                "telefono": tel,
                "mascotas_txt": ctx["mascota"],
                "saldo": float(cli["saldo"] or 0),
                "dias_antiguedad": cli["dias_antiguedad"],
                "semaforo": cli["semaforo"],
                "n_albaranes": cli["n_albaranes"],
                "plantilla_usada": clave_usar,
                "mensaje_completo": mensaje,
                "enviado": enviado,
                "wa_url": envio.construir_url_whatsapp(tel, mensaje) if mensaje else "",
            })

        meta_plantillas = {
            "activa": clave,
            "lista": [{"clave": k, "nombre": k.replace("_", " ").capitalize()} for k in plantillas.keys()],
        }
        return items, meta_plantillas
    finally:
        conn.close()


def obtener_cliente_cpc(cid: int, plantilla_clave: str = "") -> dict | None:
    items, _ = listar_pendientes(plantilla_clave)
    for it in items:
        if it["id"] == cid:
            return it
    return None


def registrar_envio_bitacora(cid: int, plantilla_clave: str = "") -> None:
    conn = get_conn()
    try:
        cli = conn.execute("SELECT id FROM cpc_clientes WHERE id = ?", (cid,)).fetchone()
        if not cli:
            return
        bitacora.agregar_entrada(
            conn,
            cid,
            fecha=date.today().isoformat(),
            hora=datetime.now().strftime("%H:%M"),
            tipo_contacto="whatsapp",
            resultado="",
            observaciones=f"WhatsApp enviado desde Recordatorios (plantilla: {plantilla_clave or 'activa'}).",
            usuario="recepción",
        )
        bitacora.actualizar_contacto_cliente(conn, cid)
    finally:
        conn.close()