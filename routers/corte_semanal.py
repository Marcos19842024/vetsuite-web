# -*- coding: utf-8 -*-
"""Router del módulo Corte Semanal."""
from __future__ import annotations
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

from core.corte_semanal import expr
from core.corte_semanal.pdf_corte import generar_pdf_corte
from core.corte_semanal.excel_corte import POR_COBRAR_KEYS, generar_excel, nombre_archivo
from shared.arbol import construir_arbol
from shared.db import get_conn
from shared.fechas import dias_de, rango_semana_legible, semana_actual, semana_de_fecha
from shared.rutas import CORTE_SEMANAL_DIR
from shared.semanas import asegurar_semana, verificar_semana_abierta
from shared.templates_shared import templates
from shared.texto import fmt_monto


router = APIRouter(prefix="/corte_semanal", tags=["corte semanal"])

CAMPOS_CAPTURA = [
    "efectivo_depositado", "tarjeta_debito", "tarjeta_credito", "transferencia",
    "nomina_efectivo", "gasolina", "hemograma", "patologia", "varios",
    "servicios", "capacitacion",
]
EGRESOS_CAMPOS = {
    "nomina_efectivo", "gasolina", "hemograma", "patologia",
    "varios", "servicios", "capacitacion",
}
CAMPOS_VALIDOS = set(CAMPOS_CAPTURA) | {"por_cobrar", "observaciones"}
SUCURSALES = ["Baalak", "Prado"]
INGRESOS_CAMPOS = {
    "efectivo_depositado", "tarjeta_debito", "tarjeta_credito", "transferencia",
}


def _formatear_obs_celda(campo: str, subcampo: str | None, valor_str: str, obs_texto: str) -> str:
    texto = (obs_texto or "").strip()
    if not texto:
        return ""
    monto_fmt = fmt_monto(expr.evaluar_expr(valor_str or ""))
    if campo == "por_cobrar" and subcampo == "colaboradores":
        return f"Deuda de {monto_fmt}: {texto}"
    if campo in EGRESOS_CAMPOS:
        return f"Gasto de {monto_fmt}: {texto}"
    return ""


def _regenerar_observaciones(obs_celdas: dict, dia: dict) -> str:
    lineas = []
    manual = (obs_celdas.get("__manual__") or "").strip()
    if manual:
        lineas.append(manual)
    for key, texto in obs_celdas.items():
        if key in ("__manual__", "__cajas__") or not texto:
            continue
        campo, sub = key.split(":", 1) if ":" in key else (key, None)
        valor = (dia.get("por_cobrar") or {}).get(sub, "") if campo == "por_cobrar" and sub else dia.get(campo, "")
        generado = _formatear_obs_celda(campo, sub, valor, texto)
        if generado:
            lineas.append(generado)
    return "\n".join(lineas)


def _cargar_obs_celdas(row) -> dict:
    try:
        return json.loads(row["obs_celdas_json"] or "{}")
    except Exception:
        return {}


def _fila_vacia(sucursal: str, fecha: str) -> dict:
    d = {k: "" for k in CAMPOS_CAPTURA}
    d["por_cobrar"] = {k: "" for k in POR_COBRAR_KEYS} # type: ignore
    d["observaciones"] = ""
    d["obs_celdas"] = {} # type: ignore
    d["sucursal"] = sucursal
    d["fecha"] = fecha
    return d


def _cargar_semana(conn, anio: int, semana: int) -> dict:
    meta = asegurar_semana(conn, "cortes_semanas", anio, semana)
    dias = dias_de(anio, semana)
    datos = {s: {f: _fila_vacia(s, f) for f in dias} for s in SUCURSALES}

    filas = conn.execute(
        "SELECT * FROM cortes_diarios WHERE fecha BETWEEN ? AND ?",
        (dias[0], dias[6]),
    ).fetchall()

    for row in filas:
        r = dict(row)
        s, f = r["sucursal"], r["fecha"]
        if s not in datos or f not in datos[s]:
            continue
        for k in CAMPOS_CAPTURA:
            datos[s][f][k] = r.get(k) or ""
        datos[s][f]["observaciones"] = r.get("observaciones") or ""
        datos[s][f]["obs_celdas"] = _cargar_obs_celdas(r)
        try:
            pc = json.loads(r.get("por_cobrar_json") or "{}")
        except Exception:
            pc = {}
        for k in POR_COBRAR_KEYS:
            pc.setdefault(k, "")
        datos[s][f]["por_cobrar"] = pc

    return {"meta": meta, "dias": dias, "datos": datos}


def _calcular_totales(dias: list[str], datos: dict) -> dict:
    totales = {
        "por_sucursal": {},
        "por_dia": {f: {"ingreso": 0.0, "egreso": 0.0, "por_cobrar": 0.0} for f in dias},
        "global": {"ingreso": 0.0, "egreso": 0.0, "por_cobrar": 0.0, "utilidad": 0.0},
    }

    for s in SUCURSALES:
        tot_s = {
            "ingreso": 0.0, "egreso": 0.0, "por_cobrar": 0.0, "utilidad": 0.0,
            "conceptos": {k: 0.0 for k in CAMPOS_CAPTURA + ["efectivo_cobrado"] + POR_COBRAR_KEYS},
        }
        for f in dias:
            d = datos[s][f]
            dep = expr.evaluar_expr(d.get("efectivo_depositado"))
            td = expr.evaluar_expr(d.get("tarjeta_debito"))
            tc = expr.evaluar_expr(d.get("tarjeta_credito"))
            tr = expr.evaluar_expr(d.get("transferencia"))
            egr = sum(expr.evaluar_expr(d.get(k)) for k in EGRESOS_CAMPOS)
            cob = round(dep + egr, 2)
            pc_dia = sum(expr.evaluar_expr(v) for v in d.get("por_cobrar", {}).values())
            ing_dia = round(cob + td + tc + tr, 2)

            tot_s["ingreso"] += ing_dia
            tot_s["egreso"] += egr
            tot_s["por_cobrar"] += pc_dia

            tot_s["conceptos"]["efectivo_depositado"] += dep
            tot_s["conceptos"]["efectivo_cobrado"] += cob
            tot_s["conceptos"]["tarjeta_debito"] += td
            tot_s["conceptos"]["tarjeta_credito"] += tc
            tot_s["conceptos"]["transferencia"] += tr
            for k in EGRESOS_CAMPOS:
                tot_s["conceptos"][k] += expr.evaluar_expr(d.get(k))
            for k in POR_COBRAR_KEYS:
                tot_s["conceptos"][k] += expr.evaluar_expr(d["por_cobrar"].get(k))

            totales["por_dia"][f]["ingreso"] += ing_dia
            totales["por_dia"][f]["egreso"] += egr
            totales["por_dia"][f]["por_cobrar"] += pc_dia

        tot_s["utilidad"] = round(tot_s["ingreso"] - tot_s["egreso"], 2)
        totales["por_sucursal"][s] = tot_s
        totales["global"]["ingreso"] += tot_s["ingreso"]
        totales["global"]["egreso"] += tot_s["egreso"]
        totales["global"]["por_cobrar"] += tot_s["por_cobrar"]

    totales["global"]["utilidad"] = round(totales["global"]["ingreso"] - totales["global"]["egreso"], 2)
    return totales


def _construir_payload_semana(conn, anio: int, semana: int) -> dict:
    data = _cargar_semana(conn, anio, semana)
    totales = _calcular_totales(data["dias"], data["datos"])
    out_datos = {}
    for s in SUCURSALES:
        out_datos[s] = {}
        for f in data["dias"]:
            d = data["datos"][s][f]
            row = dict(d)
            row["_totales"] = {k: fmt_monto(expr.evaluar_expr(d.get(k))) for k in CAMPOS_CAPTURA}
            dep = expr.evaluar_expr(d.get("efectivo_depositado"))
            egr = sum(expr.evaluar_expr(d.get(k)) for k in EGRESOS_CAMPOS)
            row["_totales"]["efectivo_cobrado"] = fmt_monto(dep + egr)
            for k in POR_COBRAR_KEYS:
                row["_totales"][k] = fmt_monto(expr.evaluar_expr(d["por_cobrar"].get(k)))
            out_datos[s][f] = row
    return {"meta": data["meta"], "dias": data["dias"], "datos": out_datos, "totales": totales}


@router.get("", response_class=HTMLResponse)
def home(request: Request, anio: int | None = None, semana: int | None = None):
    if anio is None or semana is None:
        anio, semana = semana_actual()
    conn = get_conn()
    try:
        data = _cargar_semana(conn, anio, semana)
    finally:
        conn.close()

    return templates.TemplateResponse(
        "corte_semanal.html",
        {
            "request": request,
            "anio": anio,
            "semana": semana,
            "dias": data["dias"],
            "meta": data["meta"],
            "rango_legible": rango_semana_legible(anio, semana),
            "sucursales": SUCURSALES,
            "por_cobrar_keys": POR_COBRAR_KEYS,
            "campos_captura": CAMPOS_CAPTURA,
        },
    )


@router.get("/datos")
def datos(anio: int, semana: int):
    conn = get_conn()
    try:
        payload = _construir_payload_semana(conn, anio, semana)
    finally:
        conn.close()
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


@router.post("/actualizar")
async def actualizar(request: Request):
    body = await request.json()
    fecha = body.get("fecha", "")
    sucursal = body.get("sucursal", "")
    campo = body.get("campo", "")
    valor = str(body.get("valor", ""))
    subcampo = body.get("subcampo")
    obs_texto = (body.get("obs") or "").strip()
    val_clinica = str(body.get("clinica") or "").strip()
    val_tienda = str(body.get("tienda") or "").strip()

    if sucursal not in SUCURSALES:
        raise HTTPException(400, "Sucursal inválida")
    if campo not in CAMPOS_VALIDOS:
        raise HTTPException(400, "Campo inválido")

    # Si es un campo de ingreso y vienen separados Clínica / Tienda, armar la expresión suma
    tiene_cajas = campo in INGRESOS_CAMPOS and ("clinica" in body or "tienda" in body)
    if tiene_cajas:
        partes_expr = [x for x in (val_clinica, val_tienda) if x]
        valor = "+".join(partes_expr)

    conn = get_conn()
    try:
        meta = verificar_semana_abierta(conn, "cortes_semanas", fecha)
        anio, semana = meta["anio"], meta["semana"]

        conn.execute("INSERT OR IGNORE INTO cortes_diarios (fecha, sucursal) VALUES (?, ?)", (fecha, sucursal))
        row = conn.execute("SELECT * FROM cortes_diarios WHERE fecha=? AND sucursal=?", (fecha, sucursal)).fetchone()
        obs_celdas = _cargar_obs_celdas(row)

        if tiene_cajas:
            cajas_map = obs_celdas.get("__cajas__") or {}
            if val_clinica or val_tienda:
                cajas_map[campo] = {"clinica": val_clinica, "tienda": val_tienda}
            else:
                cajas_map.pop(campo, None)
            obs_celdas["__cajas__"] = cajas_map

        if campo == "observaciones":
            obs_celdas["__manual__"] = valor
        elif campo == "por_cobrar":
            if subcampo not in POR_COBRAR_KEYS:
                raise HTTPException(400, "Subcampo inválido")
            pc = json.loads(row["por_cobrar_json"] or "{}")
            pc[subcampo] = valor
            conn.execute(
                "UPDATE cortes_diarios SET por_cobrar_json=? WHERE fecha=? AND sucursal=?",
                (json.dumps(pc, ensure_ascii=False), fecha, sucursal),
            )
        else:
            conn.execute(f"UPDATE cortes_diarios SET {campo}=? WHERE fecha=? AND sucursal=?", (valor, fecha, sucursal))

        if campo in EGRESOS_CAMPOS or (campo == "por_cobrar" and subcampo == "colaboradores"):
            key = f"{campo}:{subcampo}" if subcampo else campo
            if obs_texto:
                obs_celdas[key] = obs_texto
            else:
                obs_celdas.pop(key, None)

        row2 = conn.execute("SELECT * FROM cortes_diarios WHERE fecha=? AND sucursal=?", (fecha, sucursal)).fetchone()
        dia_actual = _fila_vacia(sucursal, fecha)
        for k in CAMPOS_CAPTURA:
            dia_actual[k] = row2[k] or ""
        dia_actual["por_cobrar"] = json.loads(row2["por_cobrar_json"] or "{}")

        nuevas_obs = _regenerar_observaciones(obs_celdas, dia_actual)
        conn.execute(
            "UPDATE cortes_diarios SET obs_celdas_json=?, observaciones=?, actualizado_en=CURRENT_TIMESTAMP WHERE fecha=? AND sucursal=?",
            (json.dumps(obs_celdas, ensure_ascii=False), nuevas_obs, fecha, sucursal),
        )
        conn.commit()

        payload = _construir_payload_semana(conn, anio, semana)
        payload["ok"] = True
        payload["total_celda"] = fmt_monto(expr.evaluar_expr(valor)) if campo != "observaciones" else ""
        return JSONResponse(payload, headers={"Cache-Control": "no-store"})
    finally:
        conn.close()


@router.get("/excel")
def excel(anio: int, semana: int):
    conn = get_conn()
    try:
        meta = asegurar_semana(conn, "cortes_semanas", anio, semana)
        if meta.get("estado") == "cerrada" and meta.get("excel_path"):
            p = Path(meta["excel_path"])
            if p.exists():
                return StreamingResponse(
                    open(p, "rb"),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{p.name}"', "Cache-Control": "no-store"},
                )
        data = _cargar_semana(conn, anio, semana)
    finally:
        conn.close()

    try:
        buf = generar_excel(anio, semana, data["dias"], data["datos"])
    except FileNotFoundError as e:
        raise HTTPException(500, str(e))

    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre_archivo(data["dias"])}"', "Cache-Control": "no-store"},
    )


@router.get("/pdf")
def pdf_corte(anio: int, semana: int):
    conn = get_conn()
    try:
        data = _cargar_semana(conn, anio, semana)
        totales = _calcular_totales(data["dias"], data["datos"])
    finally:
        conn.close()

    buf = generar_pdf_corte(anio, semana, data["dias"], data["datos"], totales)
    filename = nombre_archivo(data["dias"]).replace(".xlsx", ".pdf")
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.post("/cerrar")
async def cerrar(request: Request):
    body = await request.json()
    anio, semana = int(body["anio"]), int(body["semana"])
    conn = get_conn()
    try:
        meta = asegurar_semana(conn, "cortes_semanas", anio, semana)
        if meta["estado"] == "cerrada":
            raise HTTPException(409, "La semana ya está cerrada")
        data = _cargar_semana(conn, anio, semana)
        hay_datos = any(
            any(fila.get(k) for k in CAMPOS_CAPTURA) or any((fila.get("por_cobrar") or {}).values()) or fila.get("observaciones")
            for suc in SUCURSALES
            for fila in data["datos"][suc].values()
        )
        if not hay_datos:
            raise HTTPException(400, "La semana no tiene datos capturados")

        buf = generar_excel(anio, semana, data["dias"], data["datos"])
        CORTE_SEMANAL_DIR.mkdir(parents=True, exist_ok=True)
        nombre_final = f"{anio}-W{semana:02d} - {nombre_archivo(data['dias'])}"
        ruta_final = CORTE_SEMANAL_DIR / nombre_final
        ruta_final.write_bytes(buf.getvalue())

        conn.execute(
            "UPDATE cortes_semanas SET estado='cerrada', excel_path=?, cerrado_en=CURRENT_TIMESTAMP WHERE anio=? AND semana=?",
            (str(ruta_final), anio, semana),
        )
        conn.commit()
        return JSONResponse({"ok": True, "estado": "cerrada", "archivo": nombre_final}, headers={"Cache-Control": "no-store"})
    finally:
        conn.close()


@router.post("/reabrir")
async def reabrir(request: Request):
    body = await request.json()
    anio, semana = int(body["anio"]), int(body["semana"])
    conn = get_conn()
    try:
        meta = asegurar_semana(conn, "cortes_semanas", anio, semana)
        if meta["estado"] != "cerrada":
            raise HTTPException(400, "La semana no está cerrada")
        if meta.get("excel_path"):
            Path(meta["excel_path"]).unlink(missing_ok=True)
        conn.execute(
            "UPDATE cortes_semanas SET estado='abierta', excel_path=NULL, cerrado_en=NULL WHERE anio=? AND semana=?",
            (anio, semana),
        )
        conn.commit()
        return JSONResponse({"ok": True, "estado": "abierta"}, headers={"Cache-Control": "no-store"})
    finally:
        conn.close()


@router.get("/arbol")
def arbol():
    conn = get_conn()
    try:
        filas = conn.execute("SELECT * FROM cortes_diarios WHERE fecha IS NOT NULL AND fecha != ''").fetchall()
    finally:
        conn.close()

    def _ruta(r):
        try:
            a, s = semana_de_fecha(r["fecha"])
            lunes_semana = dias_de(a, s)[0]
            mes_str = lunes_semana[5:7]
            return [f"{a:04d}", mes_str, f"Semana {s:02d}", r["sucursal"] or "Sin sucursal"]
        except Exception:
            return None

    def _metricas(r):
        egr = sum(expr.evaluar_expr(r[k]) for k in EGRESOS_CAMPOS)
        dep = expr.evaluar_expr(r["efectivo_depositado"])
        cob = round(dep + egr, 2)
        ing = round(cob + expr.evaluar_expr(r["tarjeta_debito"]) + expr.evaluar_expr(r["tarjeta_credito"]) + expr.evaluar_expr(r["transferencia"]), 2)
        return {"total": ing, "ingreso": ing, "egreso": egr, "utilidad": round(ing - egr, 2)}


    return JSONResponse(construir_arbol(filas, _ruta, _metricas), headers={"Cache-Control": "no-store"})