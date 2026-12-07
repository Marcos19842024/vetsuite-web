# core/corte_semanal/pdf_corte.py
"""Generador de reporte PDF semanal para Corte Semanal."""
from __future__ import annotations
import io
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from core.corte_semanal import expr
from shared.texto import fmt_monto
from shared.fechas import rango_semana_legible
from shared.texto import fmt_monto

DIAS_CORTO = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


FILAS_REPORTE = [
    ("efectivo_cobrado", "Efectivo cobrado (auto)"),
    ("efectivo_depositado", "Efectivo depositado"),
    ("tarjeta_debito", "Tarjeta débito"),
    ("tarjeta_credito", "Tarjeta crédito"),
    ("transferencia", "Transferencia"),
    ("nomina_efectivo", "Nómina efectivo"),
    ("gasolina", "Gasolina"),
    ("hemograma", "Hemograma"),
    ("patologia", "Patología"),
    ("varios", "Varios"),
    ("servicios", "Servicios"),
    ("capacitacion", "Capacitación"),
]

FILAS_POR_COBRAR = [
    ("clientes", "Por cobrar — Clientes"),
    ("colaboradores", "Por cobrar — Colaboradores"),
    ("institucional", "Por cobrar — Institucional"),
]


def generar_pdf_corte(anio: int, semana: int, dias: list[str], datos: dict, totales: dict) -> io.BytesIO:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(letter),
        leftMargin=1.0 * cm,
        rightMargin=1.0 * cm,
        topMargin=1.0 * cm,
        bottomMargin=1.0 * cm,
    )
    styles = getSampleStyleSheet()
    elementos = []

    titulo = f"<b>Corte Semanal — W{semana:02d} ({anio})</b> · {rango_semana_legible(anio, semana)}"
    elementos.append(Paragraph(titulo, styles["Heading2"]))
    elementos.append(Spacer(1, 0.2 * cm))

    # Resumen Global Superior
    g = totales["global"]
    resumen_data = [
        ["RESUMEN GLOBAL", "Total Ingresos", "Total Egresos", "Utilidad Neta", "Por Cobrar"],
        [
            "Baalak + Prado",
            fmt_monto(g["ingreso"]),
            fmt_monto(g["egreso"]),
            fmt_monto(g["utilidad"]),
            fmt_monto(g["por_cobrar"]),
        ],
    ]
    t_res = Table(resumen_data, colWidths=[5.5 * cm, 4.5 * cm, 4.5 * cm, 4.5 * cm, 4.5 * cm])
    t_res.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#f8fafc")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    elementos.append(t_res)
    elementos.append(Spacer(1, 0.35 * cm))

    # Tablas por Sucursal
    encabezado_dias = [f"{DIAS_CORTO[i]} {d[8:10]}/{d[5:7]}" for i, d in enumerate(dias)]

    for suc in ("Baalak", "Prado"):
        tot_s = totales["por_sucursal"][suc]
        elementos.append(Paragraph(f"<b>Sucursal: {suc}</b>", styles["Heading3"]))

        tabla_rows = [["Concepto"] + encabezado_dias + ["Total Semana"]]

        # Conceptos principales
        for clave, etiqueta in FILAS_REPORTE:
            fila = [etiqueta]
            for d in dias:
                dia_obj = datos[suc][d]
                if clave == "efectivo_cobrado":
                    dep = expr.evaluar_expr(dia_obj.get("efectivo_depositado"))
                    egr_d = sum(expr.evaluar_expr(dia_obj.get(k)) for k in ("nomina_efectivo", "gasolina", "hemograma", "patologia", "varios", "servicios", "capacitacion"))
                    val = dep + egr_d
                else:
                    val = expr.evaluar_expr(dia_obj.get(clave))
                fila.append(fmt_monto(val) if val > 0 else "—")
            fila.append(fmt_monto(tot_s["conceptos"].get(clave, 0)))
            tabla_rows.append(fila)

        # Por cobrar
        for sub_k, etiqueta in FILAS_POR_COBRAR:
            fila = [etiqueta]
            for d in dias:
                val = expr.evaluar_expr((datos[suc][d].get("por_cobrar") or {}).get(sub_k))
                fila.append(fmt_monto(val) if val > 0 else "—")
            fila.append(fmt_monto(tot_s["conceptos"].get(sub_k, 0)))
            tabla_rows.append(fila)

        # Fila resumen sucursal
        tabla_rows.append([
            f"TOTAL {suc.upper()} (Ing: {fmt_monto(tot_s['ingreso'])} | Egr: {fmt_monto(tot_s['egreso'])})",
            "", "", "", "", "", "", "",
            f"Utilidad: {fmt_monto(tot_s['utilidad'])}",
        ])

        col_w = [5.2 * cm] + [2.4 * cm] * 7 + [3.5 * cm]
        t_suc = Table(tabla_rows, colWidths=col_w)
        t_suc.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.8),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("ALIGN", (0, 0), (0, -1), "LEFT"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#f8fafc")]),
            ("FONTNAME", (-1, 1), (-1, -1), "Helvetica-Bold"),
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#e2e8f0")),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("SPAN", (0, -1), (6, -1)),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        elementos.append(t_suc)

        # Observaciones de la semana si existen
        obs_list = []
        for i, d in enumerate(dias):
            txt = (datos[suc][d].get("observaciones") or "").strip()
            if txt:
                obs_list.append(f"<b>{DIAS_CORTO[i]} {d[8:10]}/{d[5:7]}:</b> {txt.replace(chr(10), ' · ')}")
        if obs_list:
            elementos.append(Spacer(1, 0.12 * cm))
            elementos.append(Paragraph(f"<font size=8><b>Observaciones {suc}:</b> {' | '.join(obs_list)}</font>", styles["Normal"]))

        elementos.append(Spacer(1, 0.35 * cm))

    doc.build(elementos)
    buf.seek(0)
    return buf