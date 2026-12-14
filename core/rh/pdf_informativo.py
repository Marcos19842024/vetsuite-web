# core/rh/pdf_informativo.py
"""Generador de PDFs informativos (comunicados, circulares, avisos) para RH."""
from __future__ import annotations
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

MESES_ES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]

def _fecha_larga_es(fecha_iso: str) -> str:
    try:
        d = date.fromisoformat(fecha_iso[:10])
        return f"{d.day} de {MESES_ES[d.month - 1]} de {d.year}"
    except Exception:
        return fecha_iso

def generar_pdf_informativo(
    ruta_destino: Path,
    tipo_documento: str,
    titulo: str,
    destinatario: str,
    fecha_iso: str,
    cuerpo: str,
    emisor: str = "Dirección / Administración — Clínica Veterinaria Baalak",
) -> Path:
    ruta_destino.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(ruta_destino),
        pagesize=letter,
        leftMargin=2.2 * cm,
        rightMargin=2.2 * cm,
        topMargin=2.0 * cm,
        bottomMargin=2.0 * cm,
    )
    styles = getSampleStyleSheet()

    st_clinica = ParagraphStyle(
        "ClinicaHeader",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=14,
        textColor=colors.HexColor("#1e293b"),
        spaceAfter=2,
    )
    st_sub = ParagraphStyle(
        "ClinicaSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        textColor=colors.HexColor("#64748b"),
        spaceAfter=8,
    )
    st_tipo = ParagraphStyle(
        "DocTipo",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        alignment=1,  # centrado
        textColor=colors.HexColor("#0f172a"),
        spaceBefore=8,
        spaceAfter=4,
    )
    st_asunto = ParagraphStyle(
        "DocAsunto",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11,
        alignment=1,
        textColor=colors.HexColor("#1e40af"),
        spaceAfter=14,
    )
    st_meta = ParagraphStyle(
        "DocMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        leading=14,
        spaceAfter=12,
    )
    st_cuerpo = ParagraphStyle(
        "DocCuerpo",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10.5,
        leading=15.5,
        alignment=4,  # justificado
        spaceAfter=10,
    )
    st_firma = ParagraphStyle(
        "DocFirma",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10,
        alignment=1,
        spaceBefore=36,
    )

    elementos = [
        Paragraph("CLÍNICA VETERINARIA BAALAK · ANIMALIA PRADO", st_clinica),
        Paragraph("Departamento de Recursos Humanos y Administración · San Francisco de Campeche, Campeche", st_sub),
        HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1e293b"), spaceAfter=10),
        Paragraph(escape(tipo_documento.upper()), st_tipo),
        Paragraph(escape(titulo), st_asunto),
        Paragraph(
            f"<b>Lugar y fecha:</b> San Francisco de Campeche, Camp., a {_fecha_larga_es(fecha_iso)}<br/>"
            f"<b>Dirigido a:</b> {escape(destinatario or 'Todo el personal')}",
            st_meta,
        ),
    ]

    for parrafo in (cuerpo or "").strip().split("\n"):
        linea = parrafo.strip()
        if linea:
            elementos.append(Paragraph(escape(linea), st_cuerpo))
        else:
            elementos.append(Spacer(1, 0.25 * cm))

    elementos.append(Spacer(1, 0.8 * cm))
    elementos.append(Paragraph("A T E N T A M E N T E", st_firma))
    elementos.append(Spacer(1, 0.9 * cm))
    elementos.append(Paragraph(f"________________________________________<br/>{escape(emisor)}", st_firma))

    doc.build(elementos)
    return ruta_destino