# core/corte_semanal/pdf_corte.py
"""Generador de reporte PDF semanal idéntico a la plantilla Excel de Corte Semanal."""
from __future__ import annotations
import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.corte_semanal import expr
from shared.fechas import rango_semana_legible
from shared.texto import fmt_monto

DIAS_CORTO = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

EGRESOS_KEYS = [
    ("nomina_efectivo", "Nómina efectivo"),
    ("gasolina", "Gasolina"),
    ("hemograma", "Hemograma"),
    ("patologia", "Patología"),
    ("varios", "Varios"),
    ("servicios", "Servicios"),
    ("capacitacion", "Capacitación"),
]

POR_COBRAR_LABELS = [
    ("colaboradores", "Colaboradores"),
    ("clientes_tienda", "Clientes Tienda"),
    ("clientes_cirugia", "Clientes Cirugía"),
    ("clientes_hospitalizacion", "Clientes Hospitalización"),
    ("clientes_estetica", "Clientes Estética"),
    ("clientes_farmacia", "Clientes Farmacia"),
    ("clientes_consulta", "Clientes Consulta"),
    ("clientes_laboratorio", "Clientes Laboratorio"),
    ("clientes_rayos_x", "Clientes Rayos X"),
    ("clientes_pension", "Clientes Pensión"),
    ("tratamiento", "Tratamiento"),
    ("transporte", "Transporte"),
]


def _fmt(val: float) -> str:
    return fmt_monto(val) if abs(val) > 0.001 else ""


def generar_pdf_corte(anio: int, semana: int, dias: list[str], datos: dict, totales: dict) -> io.BytesIO:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(letter),
        leftMargin=0.8 * cm,
        rightMargin=0.8 * cm,
        topMargin=0.65 * cm,
        bottomMargin=0.65 * cm,
    )
    styles = getSampleStyleSheet()
    obs_style = ParagraphStyle(
        "ObsCelda",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=6.3,
        leading=7.5,
        textColor=colors.HexColor("#1e293b"),
    )
    elementos = []

    titulo = f"<b>Corte Semanal — W{semana:02d} ({anio})</b> · {rango_semana_legible(anio, semana)}"
    elementos.append(Paragraph(titulo, styles["Heading3"]))
    elementos.append(Spacer(1, 0.12 * cm))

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
    t_res = Table(resumen_data, colWidths=[5.2 * cm, 4.9 * cm, 4.9 * cm, 4.9 * cm, 4.9 * cm])
    t_res.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#f8fafc")),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]))
    elementos.append(t_res)
    elementos.append(Spacer(1, 0.2 * cm))

    encabezado_dias = [f"{DIAS_CORTO[i]} {d[8:10]}/{d[5:7]}" for i, d in enumerate(dias)]
    col_w = [4.4 * cm] + [2.55 * cm] * 7 + [2.55 * cm]

    for idx_suc, suc in enumerate(("Baalak", "Prado")):
        if idx_suc > 0:
            elementos.append(PageBreak())

        tot_s = totales["por_sucursal"][suc]
        tabla_rows = [[f"SUCURSAL: {suc.upper()}"] + encabezado_dias + ["Total"]]
        estilos_extra = []

        # --- BLOQUE 1: INGRESOS ---
        ing_filas = [
            ("efectivo_depositado", "Efectivo depositado"),
            ("efectivo_cobrado", "Efectivo cobrado"),
            ("tarjeta_debito", "Tarjeta débito"),
            ("tarjeta_credito", "Tarjeta crédito"),
            ("transferencia", "Transferencia"),
        ]
        tot_ing_dia = [0.0] * 7
        for clave, etiqueta in ing_filas:
            fila = [etiqueta]
            suma_sem = 0.0
            for i, d in enumerate(dias):
                dia_obj = datos[suc][d]
                if clave == "efectivo_cobrado":
                    dep = expr.evaluar_expr(dia_obj.get("efectivo_depositado"))
                    egr_d = sum(expr.evaluar_expr(dia_obj.get(k)) for k, _ in EGRESOS_KEYS)
                    val = dep + egr_d
                else:
                    val = expr.evaluar_expr(dia_obj.get(clave))
                tot_ing_dia[i] += val
                suma_sem += val
                fila.append(_fmt(val))
            fila.append(fmt_monto(suma_sem))
            tabla_rows.append(fila)

        r_tot_ing = len(tabla_rows)
        tabla_rows.append(["TOTAL INGRESOS"] + [fmt_monto(v) for v in tot_ing_dia] + [fmt_monto(tot_s["ingreso"])])
        estilos_extra.append(("BACKGROUND", (0, r_tot_ing), (-1, r_tot_ing), colors.HexColor("#dcfce7")))
        estilos_extra.append(("FONTNAME", (0, r_tot_ing), (-1, r_tot_ing), "Helvetica-Bold"))

        # --- BLOQUE 2: EGRESOS ---
        r_cab_egr = len(tabla_rows)
        tabla_rows.append(["EGRESOS"] + [""] * 8)
        estilos_extra.append(("BACKGROUND", (0, r_cab_egr), (-1, r_cab_egr), colors.HexColor("#e2e8f0")))
        estilos_extra.append(("FONTNAME", (0, r_cab_egr), (-1, r_cab_egr), "Helvetica-Bold"))

        tot_egr_dia = [0.0] * 7
        for clave, etiqueta in EGRESOS_KEYS:
            fila = [etiqueta]
            suma_sem = 0.0
            for i, d in enumerate(dias):
                val = expr.evaluar_expr(datos[suc][d].get(clave))
                tot_egr_dia[i] += val
                suma_sem += val
                fila.append(_fmt(val))
            fila.append(fmt_monto(suma_sem))
            tabla_rows.append(fila)

        r_tot_egr = len(tabla_rows)
        tabla_rows.append(["TOTAL EGRESOS"] + [fmt_monto(v) for v in tot_egr_dia] + [fmt_monto(tot_s["egreso"])])
        estilos_extra.append(("BACKGROUND", (0, r_tot_egr), (-1, r_tot_egr), colors.HexColor("#fee2e2")))
        estilos_extra.append(("FONTNAME", (0, r_tot_egr), (-1, r_tot_egr), "Helvetica-Bold"))

        # --- BLOQUE 3: POR COBRAR (12 rubros exactos de Excel) ---
        r_cab_pc = len(tabla_rows)
        tabla_rows.append(["POR COBRAR"] + [""] * 8)
        estilos_extra.append(("BACKGROUND", (0, r_cab_pc), (-1, r_cab_pc), colors.HexColor("#e2e8f0")))
        estilos_extra.append(("FONTNAME", (0, r_cab_pc), (-1, r_cab_pc), "Helvetica-Bold"))

        tot_pc_dia = [0.0] * 7
        for clave, etiqueta in POR_COBRAR_LABELS:
            fila = [etiqueta]
            suma_sem = 0.0
            for i, d in enumerate(dias):
                val = expr.evaluar_expr((datos[suc][d].get("por_cobrar") or {}).get(clave))
                tot_pc_dia[i] += val
                suma_sem += val
                fila.append(_fmt(val))
            fila.append(fmt_monto(suma_sem))
            tabla_rows.append(fila)

        r_tot_pc = len(tabla_rows)
        tabla_rows.append(["TOTAL POR COBRAR"] + [fmt_monto(v) for v in tot_pc_dia] + [fmt_monto(tot_s["por_cobrar"])])
        estilos_extra.append(("BACKGROUND", (0, r_tot_pc), (-1, r_tot_pc), colors.HexColor("#fef3c7")))
        estilos_extra.append(("FONTNAME", (0, r_tot_pc), (-1, r_tot_pc), "Helvetica-Bold"))

        # --- OBSERVACIONES POR COLUMNA DE DÍA (igual que en Excel) ---
        r_obs = len(tabla_rows)
        fila_obs = ["Observaciones"]
        for d in dias:
            txt = (datos[suc][d].get("observaciones") or "").strip()
            if txt:
                html_txt = "<br/>".join(escape(line) for line in txt.splitlines())
                fila_obs.append(Paragraph(html_txt, obs_style)) # type: ignore
            else:
                fila_obs.append("")
        fila_obs.append("")
        tabla_rows.append(fila_obs)

        estilos_extra.append(("BACKGROUND", (0, r_obs), (-1, r_obs), colors.HexColor("#f8fafc")))
        estilos_extra.append(("FONTNAME", (0, r_obs), (0, r_obs), "Helvetica-Bold"))
        estilos_extra.append(("VALIGN", (0, r_obs), (-1, r_obs), "TOP"))
        estilos_extra.append(("ALIGN", (1, r_obs), (-1, r_obs), "LEFT"))

        t_suc = Table(tabla_rows, colWidths=col_w)
        base_style = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.0),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("ALIGN", (0, 0), (0, -1), "LEFT"),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
            ("FONTNAME", (-1, 1), (-1, r_tot_pc), "Helvetica-Bold"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.0),
            ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
        ]
        t_suc.setStyle(TableStyle(base_style + estilos_extra))
        elementos.append(t_suc)

    doc.build(elementos)
    buf.seek(0)
    return buf