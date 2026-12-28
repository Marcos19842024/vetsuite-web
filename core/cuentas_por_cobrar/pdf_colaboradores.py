# core/cuentas_por_cobrar/pdf_colaboradores.py
"""Generador de PDF consolidado de adeudos de colaboradores seleccionados en Cuentas por Cobrar."""
from __future__ import annotations
from datetime import datetime
import io
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import HRFlowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

def generar_pdf_deudas_colaboradores(colaboradores_data: list[dict]) -> io.BytesIO:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=1.4 * cm,
        rightMargin=1.4 * cm,
        topMargin=1.3 * cm,
        bottomMargin=1.4 * cm,
    )
    styles = getSampleStyleSheet()
    st_sec = ParagraphStyle(
        "ColabSec", parent=styles["Heading4"],
        fontName="Helvetica-Bold", fontSize=9.5, textColor=colors.HexColor("#0f172a"),
        spaceBefore=8, spaceAfter=3, keepWithNext=True,
    )
    st_celda = ParagraphStyle("ColabCelda", parent=styles["Normal"], fontName="Helvetica", fontSize=7.8, leading=9.5)

    logo_path = Path(__file__).resolve().parents[2] / "static" / "logo.png"
    titulo_head = Paragraph(
        "<b>CLÍNICA VETERINARIA BAALAK · ANIMALIA PRADO</b><br/>"
        "<font size=8.5 color='#64748b'>Cuentas por Cobrar · Estado de Cuenta Consolidado de Colaboradores</font>",
        styles["Normal"],
    )

    if logo_path.exists():
        img = Image(str(logo_path), width=1.8 * cm, height=1.8 * cm, kind="proportional", mask="auto")
        t_h = Table([[img, titulo_head]], colWidths=[2.1 * cm, 16.5 * cm])
        t_h.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        elementos = [t_h, HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#2563eb"), spaceAfter=6)]
    else:
        elementos = [titulo_head, HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#2563eb"), spaceAfter=6)]

    elementos.append(Paragraph(
        f"<b>Reporte Consolidado de Adeudos — Colaboradores</b><br/>"
        f"<font size=8.5 color='#475569'>Emitido: {datetime.now().strftime('%d/%m/%Y %H:%M')} · Total colaboradores incluidos: <b>{len(colaboradores_data)}</b></font>",
        styles["Normal"],
    ))
    elementos.append(Spacer(1, 0.25 * cm))

    # 1. Tabla Resumen Ejecutivo
    resumen_rows = [["Colaborador", "Sucursal", "Albaranes", "Importe Total", "Abonado", "Saldo Pendiente"]]
    gran_total = 0.0
    gran_abonado = 0.0
    gran_saldo = 0.0

    for item in colaboradores_data:
        c = item["cliente"]
        tot = float(c.get("monto_total") or 0)
        abo = float(c.get("monto_cobrado") or 0)
        sal = float(c.get("saldo") or 0)
        gran_total += tot
        gran_abonado += abo
        gran_saldo += sal

        resumen_rows.append([
            c.get("nombre") or "",
            (c.get("sucursal") or "—").capitalize(),
            str(len(item["albaranes"])),
            f"${tot:,.2f}",
            f"${abo:,.2f}",
            f"${sal:,.2f}",
        ])

    resumen_rows.append([
        "TOTAL GENERAL", "",
        str(sum(len(x["albaranes"]) for x in colaboradores_data)),
        f"${gran_total:,.2f}",
        f"${gran_abonado:,.2f}",
        f"${gran_saldo:,.2f}",
    ])

    t_res = Table(resumen_rows, colWidths=[6.2 * cm, 2.3 * cm, 1.9 * cm, 2.7 * cm, 2.7 * cm, 2.9 * cm], repeatRows=1)
    t_res.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (1, 0), (1, -1), "CENTER"),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f1f5f9")),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("FONTNAME", (-1, 1), (-1, -1), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#f8fafc")]),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    elementos.append(t_res)
    elementos.append(Spacer(1, 0.35 * cm))

    # 2. Desglose de albaranes pendientes por cada colaborador
    elementos.append(Paragraph("<b>DESGLOSE DE ALBARANES PENDIENTES POR COLABORADOR</b>", styles["Heading4"]))

    for item in colaboradores_data:
        c = item["cliente"]
        albs = item["albaranes"]
        enc_colab = Paragraph(
            f"{escape(c.get('nombre') or '')} — "
            f"<font size=8 color='#475569'>Saldo pendiente: <b>${float(c.get('saldo') or 0):,.2f}</b> ({len(albs)} albarán(es))</font>",
            st_sec,
        )

        det_rows = [["Fecha", "Albarán", "Sucursal", "Paciente / Mascota", "Total", "Abonado", "Deuda"]]
        for a in albs:
            det_rows.append([
                (a.get("fecha_albaran") or "")[:10],
                a.get("num_albaran") or a.get("codigo_albaran") or "—",
                (a.get("sucursal") or "").capitalize(),
                Paragraph(escape(a.get("paciente") or "—"), st_celda), # type: ignore
                f"${float(a.get('total_importe') or 0):,.2f}",
                f"${float(a.get('cobrado_linea') or 0):,.2f}",
                f"${float(a.get('deuda') or 0):,.2f}",
            ])

        if len(det_rows) == 1:
            det_rows.append(["—", "Sin albaranes pendientes", "—", "—", "$0.00", "$0.00", "$0.00"])

        t_det = Table(det_rows, colWidths=[2.1 * cm, 2.5 * cm, 2.0 * cm, 4.9 * cm, 2.4 * cm, 2.4 * cm, 2.4 * cm], repeatRows=1)
        t_det.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.8),
            ("ALIGN", (4, 0), (-1, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        elementos.append(KeepTogether([enc_colab, t_det]))

    doc.build(elementos)
    buf.seek(0)
    return buf