# -*- coding: utf-8 -*-
"""Router de Convenios de Pago."""
from __future__ import annotations
import datetime
import io
from pathlib import Path
import re
import shutil
import traceback

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, BackgroundTasks
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from openpyxl import Workbook

from core.convenios.supabase_convenios import (
    eliminar_pdf_convenio_supabase,
    sincronizar_todos_pdfs_convenios,
    subir_pdf_convenio_supabase,
)
from core.convenios.helpers import (
    buscar_ingreso_por_cliente,
    calcular_estado_pago,
    cargar_alertas_vistas,
    convenio_tiene_pagos_efectuados,
    fecha_legible,
    generar_folio,
    marcar_alerta_vista,
    password_configurada,
    verificar_password,
)
from core.convenios.numero_a_letras import numero_a_letras
from shared.arbol import construir_arbol
from shared.db import get_conn
from shared.excel_styles import FORMATO_MONEDA, autoajustar_columnas, estilizar_encabezado
from shared.json_store import leer_json
from shared.rutas import CONVENIOS_CONFIG, CONVENIOS_DIR
from shared.templates_shared import templates

router = APIRouter(prefix="/convenios", tags=["convenios"])

ESTADOS_VALIDOS = ("borrador", "impreso", "firmado", "pagado", "cancelado")

TRANSICIONES_PERMITIDAS = {
    "borrador":  {"impreso", "firmado", "cancelado"},
    "impreso":   {"firmado", "borrador", "cancelado"},
    "firmado":   {"pagado", "cancelado"},
    "pagado":    set(),
    "cancelado": set(),
}

ESTADO_LABEL = {
    "borrador": "Borrador", "impreso": "Impreso", "firmado": "Firmado",
    "pagado": "Pagado", "cancelado": "Cancelado",
}


def _limpiar_nombre(texto: str) -> str:
    s = re.sub(r"[^\w\s\-]", "", (texto or "").strip())
    return re.sub(r"\s+", "_", s).strip("_") or "ARCHIVO"


def _carpeta_expediente_convenio(conv: dict) -> Path:
    folio = _limpiar_nombre(str(conv.get("folio") or f"CONV_{conv['id']}"))
    prop = _limpiar_nombre(str(conv.get("propietario") or "CLIENTE"))[:45]
    return CONVENIOS_DIR / f"{folio}_{prop}"


def _cfg() -> dict:
    return leer_json(CONVENIOS_CONFIG, {"clinica": {}, "alertas": {"dias_por_vencer": 3}, "seguridad": {}})
    

def _validar_transicion(conn, cid: int, actual: str, nuevo: str) -> tuple[bool, str]:
    if nuevo not in ESTADOS_VALIDOS:
        return False, "Estado inválido."
    if nuevo == actual:
        return True, ""
    if actual in ("pagado", "cancelado"):
        return False, f"El convenio está {ESTADO_LABEL[actual].lower()} y no se puede modificar."
    if nuevo not in TRANSICIONES_PERMITIDAS.get(actual, set()):
        return False, f"No se puede pasar de '{ESTADO_LABEL.get(actual)}' a '{ESTADO_LABEL.get(nuevo)}'."
    if nuevo == "pagado":
        est = calcular_estado_pago(conn, cid)
        if est["pendiente"] > 0.01:
            return False, f"Faltan ${est['pendiente']:.2f} por cubrir de ${est['total']:.2f}."
    return True, ""


def _to_int_or_none(v):
    if v in (None, "", "null", "None", 0):
        return None
    try:
        return int(v)
    except (ValueError, TypeError):
        return None


def _to_float(v, default=0.0) -> float:
    try:
        return float(v) if v not in (None, "") else default
    except (ValueError, TypeError):
        return default


@router.get("/numero-a-letras")
def numero_a_letras_endpoint(monto: float = 0):
    return JSONResponse({"ok": True, "letra": numero_a_letras(monto)})


@router.get("", response_class=HTMLResponse)
def listado(request: Request, estado: str = "", desde: str = "", hasta: str = "", q: str = ""):
    conn = get_conn()
    try:
        where, params = [], []
        if estado and estado in ESTADOS_VALIDOS:
            where.append("estado = ?")
            params.append(estado)
        if desde:
            where.append("fecha >= ?")
            params.append(desde)
        if hasta:
            where.append("fecha <= ?")
            params.append(hasta)

        sql = "SELECT * FROM convenios" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY fecha DESC, id DESC"
        rows = conn.execute(sql, params).fetchall()

        convenios, alertas = [], []
        vistas = cargar_alertas_vistas()
        hoy = datetime.date.today()
        dias_por_vencer = int(_cfg().get("alertas", {}).get("dias_por_vencer", 3))

        for r in rows:
            est = calcular_estado_pago(conn, r["id"])
            item = {**dict(r), **est, "tiene_efectuados": est["n_pagados"] > 0, "alerta": None}
            if r["estado"] not in ("pagado", "cancelado") and r["fecha_vencimiento"]:
                try:
                    dias = (datetime.date.fromisoformat(r["fecha_vencimiento"]) - hoy).days
                    if dias < 0:
                        item["alerta"] = {"tipo": "vencido", "dias": -dias}
                    elif dias <= dias_por_vencer:
                        item["alerta"] = {"tipo": "por_vencer", "dias": dias}
                except ValueError:
                    pass
            convenios.append(item)
            if item["alerta"] and r["id"] not in vistas:
                alertas.append(item)

        return templates.TemplateResponse(
            "convenios.html",
            {
                "request": request,
                "convenios": convenios,
                "alertas": alertas,
                "cfg": _cfg(),
                "filtros": {"estado": estado, "desde": desde, "hasta": hasta, "q": q},
            },
        )
    finally:
        conn.close()


@router.get("/nuevo", response_class=HTMLResponse)
def nuevo(request: Request):
    return templates.TemplateResponse(
        "convenios_form.html",
        {"request": request, "conv": None, "pagos": [], "cfg": _cfg(), "tiene_efectuados": False, "password_configurada": password_configurada()},
    )


@router.get("/{cid}/editar", response_class=HTMLResponse)
def editar(cid: int, request: Request):
    conn = get_conn()
    try:
        conv = conn.execute("SELECT * FROM convenios WHERE id=?", (cid,)).fetchone()
        if not conv:
            return HTMLResponse("Convenio no encontrado", status_code=404)
        pagos = [dict(p) for p in conn.execute("SELECT * FROM convenios_pagos WHERE convenio_id=? ORDER BY numero", (cid,)).fetchall()]
        tiene_efect = convenio_tiene_pagos_efectuados(conn, cid)
    finally:
        conn.close()

    return templates.TemplateResponse(
        "convenios_form.html",
        {"request": request, "conv": conv, "pagos": pagos, "cfg": _cfg(), "tiene_efectuados": tiene_efect, "password_configurada": password_configurada()},
    )


@router.get("/buscar-cliente")
def buscar_cliente(q: str = "", rfc: str = ""):
    termino = (q or "").strip()
    if len(termino) < 2 and not rfc.strip():
        return JSONResponse({"ok": True, "coincidencias": [], "ingreso": None})

    conn = get_conn()
    try:
        coincidencias = []
        vistos = set()

        # 1. Buscar primero en Cuentas por Cobrar (fuente exacta de QVET con IDCLIENTE, teléfono y mascota/NHC)
        palabras = [p for p in termino.split() if len(p) >= 2]
        if palabras:
            conds = " AND ".join(["LOWER(nombre) LIKE ?" for _ in palabras])
            params = [f"%{p.lower()}%" for p in palabras]
            rows_cpc = conn.execute(
                f"""SELECT id, idcliente_qvet, nombre, telefono, saldo
                    FROM cpc_clientes
                    WHERE {conds}
                    ORDER BY saldo DESC, nombre ASC
                    LIMIT 12""",
                params,
            ).fetchall()

            for r in rows_cpc:
                alb = conn.execute(
                    """SELECT paciente, nhc, num_albaran
                       FROM cpc_albaranes
                       WHERE cpc_cliente_id = ?
                       ORDER BY id DESC LIMIT 1""",
                    (r["id"],),
                ).fetchone()
                clave = (r["nombre"] or "").strip().lower()
                vistos.add(clave)
                coincidencias.append({
                    "origen": "QVET / CPC",
                    "id_cliente": r["idcliente_qvet"] or "",
                    "propietario": r["nombre"] or "",
                    "telefono": r["telefono"] or "",
                    "mascota": (alb["paciente"] if alb else "") or "",
                    "nhc": (alb["nhc"] if alb else "") or "",
                    "albaran": (alb["num_albaran"] if alb else "") or "",
                    "saldo": float(r["saldo"] or 0),
                })

        # 2. Buscar también en Recordatorios / Ingresos si faltan resultados
        if palabras and len(coincidencias) < 12:
            conds_rec = " AND ".join(["LOWER(cliente) LIKE ?" for _ in palabras])
            params_rec = [f"%{p.lower()}%" for p in palabras]
            rows_rec = conn.execute(
                f"""SELECT cliente, mascota, telefono
                    FROM recordatorios
                    WHERE {conds_rec} AND cliente != ''
                    GROUP BY LOWER(cliente)
                    LIMIT 8""",
                params_rec,
            ).fetchall()
            for r in rows_rec:
                clave = (r["cliente"] or "").strip().lower()
                if clave in vistos:
                    continue
                vistos.add(clave)
                coincidencias.append({
                    "origen": "Recordatorios",
                    "id_cliente": "",
                    "propietario": r["cliente"] or "",
                    "telefono": r["telefono"] or "",
                    "mascota": r["mascota"] or "",
                    "nhc": "",
                    "albaran": "",
                    "saldo": 0,
                })

        ing = buscar_ingreso_por_cliente(conn, termino, rfc)
        return JSONResponse({"ok": True, "coincidencias": coincidencias, "ingreso": ing})
    finally:
        conn.close()


@router.post("/guardar")
async def guardar(request: Request, background_tasks: BackgroundTasks):
    conn = None
    try:
        data = await request.json()
        cid = _to_int_or_none(data.get("id"))
        total = _to_float(data.get("monto_total"))
        letra = data.get("monto_letra") or numero_a_letras(total)
        pagos = [p for p in (data.get("pagos") or []) if isinstance(p, dict)]

        suma_pagos = sum(_to_float(p.get("importe")) for p in pagos)
        if pagos and abs(suma_pagos - total) > 0.01:
            return JSONResponse({"ok": False, "error": f"La suma de pagos (${suma_pagos:.2f}) no coincide con el total (${total:.2f})."}, status_code=400)

        faltantes = [
            campo for campo, ok in (
                ("propietario", (data.get("propietario") or "").strip()),
                ("mascota", (data.get("mascota") or "").strip()),
                ("fecha", data.get("fecha")),
                ("fecha_vencimiento", data.get("fecha_vencimiento")),
                ("monto_total (>0)", total > 0),
                ("otorga", (data.get("otorga") or "").strip()),
                ("autoriza", (data.get("autoriza") or "").strip()),
            ) if not ok
        ]
        if faltantes:
            return JSONResponse({"ok": False, "error": "Campos obligatorios faltantes: " + ", ".join(faltantes)}, status_code=400)

        errores_pagos = []
        for i, p in enumerate(pagos, 1):
            if not p.get("fecha"):
                errores_pagos.append(f"Pago #{i}: falta fecha acordada")
            if _to_float(p.get("importe")) <= 0:
                errores_pagos.append(f"Pago #{i}: importe debe ser > 0")
            if p.get("efectuado"):
                if not (p.get("albaran") or "").strip():
                    errores_pagos.append(f"Pago #{i}: falta albarán")
                if not (p.get("tipo_pago") or "").strip():
                    errores_pagos.append(f"Pago #{i}: falta tipo de pago")
                if not p.get("fecha_pago"):
                    errores_pagos.append(f"Pago #{i}: falta fecha de pago")
        if errores_pagos:
            return JSONResponse({"ok": False, "error": "\n".join(errores_pagos)}, status_code=400)

        conn = get_conn()
        desbloqueado_ok = False
        if cid:
            conv_actual = conn.execute("SELECT estado, monto_total, fecha, propietario, mascota FROM convenios WHERE id=?", (cid,)).fetchone()
            if not conv_actual:
                return JSONResponse({"ok": False, "error": "Convenio no encontrado."}, status_code=404)

            tiene_efect = convenio_tiene_pagos_efectuados(conn, cid)
            if tiene_efect:
                if password_configurada() and not verificar_password(data.get("password", "")):
                    return JSONResponse({"ok": False, "error": "Contraseña requerida para modificar convenio con pagos."}, status_code=401)
                desbloqueado_ok = True

        lugar_pago = (data.get("lugar_pago") or "recepcion").strip()
        cuenta_clinica = (_cfg().get("clinica", {}).get("cuenta_bancaria") or "").strip()
        cuenta_final = cuenta_clinica if lugar_pago in ("transferencia", "ambos") else ""

        campos = (
            data.get("fecha", datetime.date.today().isoformat()),
            data.get("propietario", ""), data.get("telefono", ""), data.get("direccion", ""),
            data.get("mascota", ""), data.get("nhc", ""), total, letra,
            data.get("fecha_vencimiento", ""), lugar_pago,
            cuenta_final, data.get("notas", ""),
            data.get("otorga", ""), data.get("autoriza", ""),
            str(data.get("id_cliente") or "").strip(),
        )

        if cid:
            conn.execute(
                """UPDATE convenios SET fecha=?, propietario=?, telefono=?, direccion=?, mascota=?, nhc=?,
                   monto_total=?, monto_letra=?, fecha_vencimiento=?, lugar_pago=?, cuenta_bancaria=?,
                   notas=?, otorga=?, autoriza=?, id_cliente=?, actualizado_en=CURRENT_TIMESTAMP WHERE id=?""",
                campos + (cid,),
            )
        else:
            cur = conn.execute(
                """INSERT INTO convenios (fecha, propietario, telefono, direccion, mascota, nhc,
                   monto_total, monto_letra, fecha_vencimiento, lugar_pago, cuenta_bancaria,
                   notas, otorga, autoriza, id_cliente, folio) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                campos + (generar_folio(conn),),
            )
            cid = cur.lastrowid

        existentes = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM convenios_pagos WHERE convenio_id=?", (cid,)).fetchall()}
        enviados = set()
        for i, p in enumerate(pagos, 1):
            pid = _to_int_or_none(p.get("id"))
            if pid and pid in existentes:
                enviados.add(pid)
                if existentes[pid]["efectuado"] and not desbloqueado_ok:
                    continue
                conn.execute(
                    """UPDATE convenios_pagos SET numero=?, fecha=?, importe=?, efectuado=?, fecha_pago=?,
                       albaran=?, factura_numero=?, factura_uuid=?, tipo_pago=?, pagado_con_tarjeta=? WHERE id=?""",
                    (
                        i, p.get("fecha", ""), _to_float(p.get("importe")), 1 if p.get("efectuado") else 0,
                        p.get("fecha_pago", "") if p.get("efectuado") else "", p.get("albaran", ""),
                        p.get("factura_numero", ""), p.get("factura_uuid", ""), p.get("tipo_pago", ""),
                        1 if p.get("pagado_con_tarjeta") else 0, pid,
                    ),
                )
            else:
                cur = conn.execute(
                    """INSERT INTO convenios_pagos (convenio_id, numero, fecha, importe, efectuado, fecha_pago,
                       albaran, factura_numero, factura_uuid, tipo_pago, pagado_con_tarjeta)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        cid, i, p.get("fecha", ""), _to_float(p.get("importe")), 1 if p.get("efectuado") else 0,
                        p.get("fecha_pago", "") if p.get("efectuado") else "", p.get("albaran", ""),
                        p.get("factura_numero", ""), p.get("factura_uuid", ""), p.get("tipo_pago", ""),
                        1 if p.get("pagado_con_tarjeta") else 0,
                    ),
                )
                enviados.add(cur.lastrowid)

        for pid, p in existentes.items():
            if pid not in enviados and (not p["efectuado"] or desbloqueado_ok):
                conn.execute("DELETE FROM convenios_pagos WHERE id=?", (pid,))

        row_guardado = conn.execute(
            "SELECT id, folio, propietario FROM convenios WHERE id=?", (cid,)
        ).fetchone()

        if row_guardado:
            carpeta_nueva = _carpeta_expediente_convenio(dict(row_guardado))
            
            desbloqueado_ok = False
            conv_actual = None
            if cid:
                conv_actual = conn.execute("SELECT estado, monto_total, fecha, propietario, mascota FROM convenios WHERE id=?", (cid,)).fetchone()

            # Si al editar cambió el nombre del propietario y ya existía carpeta anterior, la renombramos
            if cid and conv_actual and conv_actual["propietario"] != row_guardado["propietario"]:
                carpeta_vieja = _carpeta_expediente_convenio({
                    "id": cid,
                    "folio": row_guardado["folio"],
                    "propietario": conv_actual["propietario"],
                })
                if carpeta_vieja.exists() and not carpeta_nueva.exists():
                    carpeta_vieja.rename(carpeta_nueva)
            carpeta_nueva.mkdir(parents=True, exist_ok=True)

        conn.commit()
        background_tasks.add_task(subir_pdf_convenio_supabase, cid) # type: ignore
        return JSONResponse({"ok": True, "id": cid})
    except Exception as e:
        traceback.print_exc()
        if conn:
            conn.rollback()
        return JSONResponse({"ok": False, "error": f"Error interno: {e}"}, status_code=500)
    finally:
        if conn:
            conn.close()


@router.get("/{cid}/imprimir", response_class=HTMLResponse)
def imprimir(cid: int, request: Request):
    conn = get_conn()
    try:
        conv = conn.execute("SELECT * FROM convenios WHERE id=?", (cid,)).fetchone()
        if not conv:
            return HTMLResponse("Convenio no encontrado", status_code=404)
        pagos = conn.execute("SELECT * FROM convenios_pagos WHERE convenio_id=? ORDER BY numero", (cid,)).fetchall()
    finally:
        conn.close()
    return templates.TemplateResponse(
        "convenios_print.html",
        {"request": request, "conv": conv, "pagos": pagos, "cfg": _cfg(), "fecha_legible": fecha_legible},
    )


@router.post("/{cid}/estado")
async def cambiar_estado(cid: int, request: Request, background_tasks: BackgroundTasks):
    data = await request.json()
    nuevo_estado = (data.get("estado") or "").strip()
    conn = get_conn()
    try:
        conv = conn.execute("SELECT estado FROM convenios WHERE id=?", (cid,)).fetchone()
        if not conv:
            return JSONResponse({"ok": False, "error": "Convenio no encontrado."}, status_code=404)
        estado_actual = (conv["estado"] or "borrador").strip()
        ok, error = _validar_transicion(conn, cid, estado_actual, nuevo_estado)
        if not ok:
            return JSONResponse({"ok": False, "error": error}, status_code=409)
        conn.execute("UPDATE convenios SET estado=?, actualizado_en=CURRENT_TIMESTAMP WHERE id=?", (nuevo_estado, cid))
        conn.commit()
        background_tasks.add_task(subir_pdf_convenio_supabase, cid)
        return JSONResponse({"ok": True, "estado_anterior": estado_actual, "estado_nuevo": nuevo_estado})
    finally:
        conn.close()


@router.post("/{cid}/pago/{pid}/marcar")
async def marcar_pago(cid: int, pid: int, request: Request, background_tasks: BackgroundTasks):
    data = await request.json()
    efectuado = 1 if data.get("efectuado") else 0
    conn = get_conn()
    try:
        conv = conn.execute("SELECT estado FROM convenios WHERE id=?", (cid,)).fetchone()
        if not conv:
            return JSONResponse({"ok": False, "error": "Convenio no encontrado."}, status_code=404)
        if conv["estado"] == "cancelado":
            return JSONResponse({"ok": False, "error": "No se puede modificar un convenio cancelado."}, status_code=409)

        conn.execute(
            "UPDATE convenios_pagos SET efectuado=?, fecha_pago=? WHERE id=? AND convenio_id=?",
            (efectuado, datetime.date.today().isoformat() if efectuado else "", pid, cid),
        )
        est = calcular_estado_pago(conn, cid)
        estado_actual = conv["estado"]

        if efectuado and estado_actual in ("borrador", "impreso"):
            conn.execute("UPDATE convenios SET estado='firmado', actualizado_en=CURRENT_TIMESTAMP WHERE id=?", (cid,))
            estado_actual = "firmado"
        if est["pendiente"] <= 0.01 and est["n_pagos"] > 0 and estado_actual != "pagado":
            conn.execute("UPDATE convenios SET estado='pagado', actualizado_en=CURRENT_TIMESTAMP WHERE id=?", (cid,))
            estado_actual = "pagado"

        conn.commit()
        background_tasks.add_task(subir_pdf_convenio_supabase, cid)
        return JSONResponse({"ok": True, "estado_pago": est, "estado_convenio": estado_actual})
    finally:
        conn.close()


@router.post("/{cid}/eliminar")
async def eliminar(cid: int, background_tasks: BackgroundTasks):
    conn = get_conn()
    try:
        conv = conn.execute("SELECT id, folio, propietario, estado FROM convenios WHERE id=?", (cid,)).fetchone()
        if not conv:
            return JSONResponse({"ok": False, "error": "No encontrado"}, status_code=404)
        if convenio_tiene_pagos_efectuados(conn, cid):
            return JSONResponse({"ok": False, "error": "No se puede eliminar con pagos efectuados."}, status_code=409)
        if conv["estado"] != "borrador":
            return JSONResponse({"ok": False, "error": "Solo se pueden eliminar convenios en borrador."}, status_code=409)

        conv_dict = dict(conv)
        conn.execute("DELETE FROM convenios_pagos WHERE convenio_id=?", (cid,))
        conn.execute("DELETE FROM convenios WHERE id=?", (cid,))
        shutil.rmtree(_carpeta_expediente_convenio(conv_dict), ignore_errors=True)

        conn.commit()
        background_tasks.add_task(eliminar_pdf_convenio_supabase, conv_dict)
        return JSONResponse({"ok": True})
    finally:
        conn.close()


@router.get("/excel")
def exportar_excel(estado: str = "", desde: str = "", hasta: str = "", q: str = ""):
    conn = get_conn()
    try:
        where, params = [], []
        if estado and estado in ESTADOS_VALIDOS:
            where.append("estado = ?")
            params.append(estado)
        if desde:
            where.append("fecha >= ?")
            params.append(desde)
        if hasta:
            where.append("fecha <= ?")
            params.append(hasta)

        sql = "SELECT * FROM convenios" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY fecha DESC, id DESC"
        rows = conn.execute(sql, params).fetchall()
        if q:
            ql = q.lower().strip()
            rows = [r for r in rows if any(ql in str(r[c] or "").lower() for c in ("folio", "propietario", "mascota", "nhc", "telefono", "notas"))]

        wb = Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = "Convenios"
        ws.append(["Folio", "Fecha", "Propietario", "Teléfono", "Mascota", "NHC", "Monto total", "Pagado", "Pendiente", "Vencimiento", "Estado", "Lugar de pago", "Otorga", "Autoriza", "Notas"])
        estilizar_encabezado(ws)

        for r in rows:
            est = calcular_estado_pago(conn, r["id"])
            ws.append([
                r["folio"] or "", r["fecha"] or "", r["propietario"] or "", r["telefono"] or "",
                r["mascota"] or "", r["nhc"] or "", float(r["monto_total"] or 0),
                est["pagado"], est["pendiente"], r["fecha_vencimiento"] or "",
                r["estado"] or "", r["lugar_pago"] or "", r["otorga"] or "", r["autoriza"] or "", r["notas"] or "",
            ])
        for row in ws.iter_rows(min_row=2, min_col=7, max_col=9):
            for c in row:
                c.number_format = FORMATO_MONEDA
        autoajustar_columnas(ws)
        ws.freeze_panes = "A2"

        ws2 = wb.create_sheet("Pagos")
        ws2.append(["Folio", "Propietario", "# Pago", "Fecha acordada", "Importe", "Efectuado", "Fecha de pago", "Albarán", "Factura", "UUID factura", "Tipo de pago"])
        estilizar_encabezado(ws2)
        for r in rows:
            for p in conn.execute("SELECT * FROM convenios_pagos WHERE convenio_id=? ORDER BY numero", (r["id"],)).fetchall():
                ws2.append([
                    r["folio"] or "", r["propietario"] or "", p["numero"], p["fecha"] or "",
                    float(p["importe"] or 0), "Sí" if p["efectuado"] else "No", p["fecha_pago"] or "",
                    p["albaran"] or "", p["factura_numero"] or "", p["factura_uuid"] or "", p["tipo_pago"] or "",
                ])
        for row in ws2.iter_rows(min_row=2, min_col=5, max_col=5):
            for c in row:
                c.number_format = FORMATO_MONEDA
        autoajustar_columnas(ws2)
        ws2.freeze_panes = "A2"
    finally:
        conn.close()

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"Convenios_{datetime.datetime.now().strftime('%Y-%m-%d_%H%M')}.xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/arbol")
def arbol_convenios():
    conn = get_conn()
    try:
        filas = conn.execute("SELECT fecha, estado, monto_total FROM convenios WHERE fecha IS NOT NULL AND fecha != ''").fetchall()
    finally:
        conn.close()

    arbol = construir_arbol(
        filas,
        extractor_ruta=lambda r: [r["fecha"][:4], r["fecha"][5:7], (r["estado"] or "borrador").strip().lower()] if len(r["fecha"] or "") >= 7 else None,
        extractor_metricas=lambda r: {"total": float(r["monto_total"] or 0)},
    )
    return JSONResponse(arbol, headers={"Cache-Control": "no-store"})


@router.post("/{cid}/alerta-vista")
async def alerta_vista(cid: int):
    marcar_alerta_vista(cid)
    return JSONResponse({"ok": True})


@router.post("/verificar-password")
async def verificar_password_endpoint(request: Request):
    data = await request.json()
    if verificar_password(data.get("password", "")):
        return JSONResponse({"ok": True})
    return JSONResponse({"ok": False, "error": "Contraseña incorrecta."}, status_code=401)


@router.get("/{cid}/documentos")
def listar_documentos_convenio(cid: int):
    conn = get_conn()
    try:
        row = conn.execute("SELECT id, folio, propietario FROM convenios WHERE id=?", (cid,)).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(404, "Convenio no encontrado")

    carpeta = _carpeta_expediente_convenio(dict(row))
    archivos = []
    if carpeta.exists():
        for f in sorted(carpeta.iterdir()):
            if f.is_file() and not f.name.startswith("."):
                archivos.append({
                    "nombre": f.name,
                    "url": f"/convenios/{cid}/documentos/{f.name}",
                    "tamano_kb": round(f.stat().st_size / 1024, 1),
                })
    return JSONResponse({"ok": True, "carpeta": carpeta.name, "archivos": archivos})


@router.get("/{cid}/documentos/{nombre}")
def ver_documento_convenio(cid: int, nombre: str):
    conn = get_conn()
    try:
        row = conn.execute("SELECT id, folio, propietario FROM convenios WHERE id=?", (cid,)).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(404, "Convenio no encontrado")

    carpeta = _carpeta_expediente_convenio(dict(row)).resolve()
    archivo = (carpeta / Path(nombre).name).resolve()
    if archivo.parent != carpeta or not archivo.exists():
        raise HTTPException(404, "Archivo no encontrado")
    return FileResponse(archivo)


@router.post("/{cid}/documentos")
async def subir_documentos_convenio(
    cid: int,
    marcar_firmado: str = Form("0"),
    doc_firmado: list[UploadFile] = File(default=[]),
    otros_docs: list[UploadFile] = File(default=[]),
):
    conn = get_conn()
    try:
        row = conn.execute("SELECT id, folio, propietario, estado FROM convenios WHERE id=?", (cid,)).fetchone()
        if not row:
            raise HTTPException(404, "Convenio no encontrado")

        conv = dict(row)
        carpeta = _carpeta_expediente_convenio(conv)
        carpeta.mkdir(parents=True, exist_ok=True)

        subidos = 0
        for idx, f in enumerate(doc_firmado, 1):
            if not f or not f.filename:
                continue
            ext = Path(f.filename).suffix.lower() or ".pdf"
            sufijo = f"_{idx}" if len(doc_firmado) > 1 else ""
            dest = carpeta / f"01_Convenio_Firmado{sufijo}{ext}"
            contador = 1
            while dest.exists():
                dest = carpeta / f"01_Convenio_Firmado{sufijo}_{contador}{ext}"
                contador += 1
            with open(dest, "wb") as out:
                shutil.copyfileobj(f.file, out)
            subidos += 1

        for f in otros_docs:
            if not f or not f.filename:
                continue
            nombre_limpio = _limpiar_nombre(Path(f.filename).stem) + Path(f.filename).suffix.lower()
            dest = carpeta / nombre_limpio
            contador = 1
            while dest.exists():
                dest = carpeta / f"{Path(nombre_limpio).stem}_{contador}{Path(nombre_limpio).suffix}"
                contador += 1
            with open(dest, "wb") as out:
                shutil.copyfileobj(f.file, out)
            subidos += 1

        if marcar_firmado == "1":
            conn.execute(
                "UPDATE convenios SET estado='firmado', actualizado_en=CURRENT_TIMESTAMP WHERE id=?",
                (cid,),
            )
            conn.commit()

        return JSONResponse({"ok": True, "subidos": subidos, "carpeta": str(carpeta)})
    finally:
        conn.close()


@router.delete("/{cid}/documentos/{nombre}")
def borrar_documento_convenio(cid: int, nombre: str):
    conn = get_conn()
    try:
        row = conn.execute("SELECT id, folio, propietario FROM convenios WHERE id=?", (cid,)).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(404, "Convenio no encontrado")

    carpeta = _carpeta_expediente_convenio(dict(row)).resolve()
    archivo = (carpeta / Path(nombre).name).resolve()
    if archivo.parent != carpeta or not archivo.exists():
        raise HTTPException(404, "Archivo no encontrado")
    archivo.unlink()
    return JSONResponse({"ok": True})


@router.post("/sincronizar-pdfs-supabase")
async def sync_pdfs_convenios():
    total = await sincronizar_todos_pdfs_convenios()
    return JSONResponse({"ok": True, "subidos": total})