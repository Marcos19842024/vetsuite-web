# core/convenios/pdf_convenio.py
"""Generador de PDF del Pagaré y Convenio de Reconocimiento de Adeudo (para consulta en Android/Supabase)."""
from __future__ import annotations
import io
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import HRFlowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.convenios.helpers import fecha_legible
from shared.json_store import leer_json
from shared.rutas import CONVENIOS_CONFIG

def generar_pdf_convenio(conv: dict, pagos: list[dict]) -> io.BytesIO:
    cfg = leer_json(CONVENIOS_CONFIG, {"clinica": {}})
    clin = cfg.get("clinica") or {}

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.4 * cm,
        bottomMargin=1.5 * cm,
    )
    styles = getSampleStyleSheet()

    st_clin = ParagraphStyle("ConvClin", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=11.5, textColor=colors.HexColor("#0f172a"), spaceAfter=1)
    st_sub = ParagraphStyle("ConvSub", parent=styles["Normal"], fontName="Helvetica", fontSize=8, textColor=colors.HexColor("#475569"), leading=10.5)
    st_folio = ParagraphStyle("ConvFolio", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9.5, alignment=2, textColor=colors.HexColor("#1e293b"), leading=13)
    st_tit = ParagraphStyle("ConvTit", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=11, alignment=1, textColor=colors.HexColor("#0f172a"), spaceBefore=4, spaceAfter=6)
    st_h3 = ParagraphStyle("ConvH3", parent=styles["Heading3"], fontName="Helvetica-Bold", fontSize=9.5, textColor=colors.HexColor("#0f172a"), spaceBefore=4, spaceAfter=4, keepWithNext=True)
    st_p = ParagraphStyle("ConvP", parent=styles["Normal"], fontName="Helvetica", fontSize=8.6, leading=12.2, alignment=4, spaceAfter=5, allowSplitting=0)
    st_firma = ParagraphStyle("ConvFirma", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8.3, alignment=1, leading=11)

    nombre_clin = escape(clin.get("nombre") or "Clínica Veterinaria Baalak")
    dom_clin = escape(clin.get("domicilio") or "")
    mvz_clin = escape(clin.get("mvz") or "")
    ciudad_clin = escape(clin.get("ciudad") or "San Francisco de Campeche, Campeche")

    folio_txt = escape(str(conv.get("folio") or f"CONV-{conv.get('id')}"))
    monto_tot = float(conv.get("monto_total") or 0)
    monto_letra = escape(conv.get("monto_letra") or "")
    estado_txt = escape(str(conv.get("estado") or "borrador").upper())

    logo_path = Path(__file__).resolve().parents[2] / "static" / "logo.png"
    ...
    if logo_path.exists():
        img = Image(str(logo_path), width=1.6 * cm, height=1.6 * cm, kind="proportional", mask="auto")
        t_head = Table([[img, info_izq, info_der]], colWidths=[1.9 * cm, 10.6 * cm, 5.4 * cm]) # type: ignore

    info_izq = Paragraph(
        f"<b>{nombre_clin}</b><br/>"
        f"<font size=7.8 color='#475569'>{dom_clin}<br/>Titular / Representante: {mvz_clin}</font>",
        st_clin,
    )
    info_der = Paragraph(
        f"FOLIO: <b>{folio_txt}</b><br/>"
        f"BUENO POR: <b>${monto_tot:,.2f} MXN</b><br/>"
        f"<font size=8 color='#2563eb'>ESTATUS: {estado_txt}</font>",
        st_folio,
    )

    if logo_path.exists():
        img = Image(str(logo_path), width=1.6 * cm, height=1.6 * cm, kind="proportional")
        t_head = Table([[img, info_izq, info_der]], colWidths=[1.9 * cm, 10.6 * cm, 5.4 * cm])
    else:
        t_head = Table([[info_izq, info_der]], colWidths=[12.5 * cm, 5.4 * cm])

    t_head.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))

    elementos = [
        t_head,
        HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#1e293b"), spaceBefore=4, spaceAfter=6),
        Paragraph("PAGARÉ Y CONVENIO DE RECONOCIMIENTO DE ADEUDO", st_tit),
    ]

    rfc_part = f", con Registro Federal de Contribuyentes <b>{escape(conv['rfc'])}</b>" if conv.get("rfc") else ""
    dir_txt = escape(conv.get("direccion") or "________________________________________")
    tel_txt = escape(conv.get("telefono") or "________________")
    prop_txt = escape(conv.get("propietario") or "")
    masc_txt = escape(conv.get("mascota") or "")
    nhc_txt = escape(conv.get("nhc") or "S/N")
    f_conv = escape(fecha_legible(conv.get("fecha") or ""))
    f_venc = escape(fecha_legible(conv.get("fecha_vencimiento") or ""))

    proemio = (
        f"En la ciudad de <b>{ciudad_clin}</b>, siendo el día <b>{f_conv}</b>, el(la) C. <b>{prop_txt}</b>{rfc_part}, "
        f"con domicilio en <b>{dir_txt}</b> y teléfono de contacto <b>{tel_txt}</b>, en su carácter de propietario(a) y "
        f"responsable legal del paciente (mascota) de nombre <b>{masc_txt}</b> (NHC: <b>{nhc_txt}</b>), a quien en lo sucesivo "
        f"se le denominará <b>\"EL SUSCRIPTOR\"</b>, por medio del presente título de crédito <b>DEBE Y PAGARÁ INCONDICIONALMENTE</b> "
        f"a la orden de <b>{mvz_clin}</b>, en representación de <b>\"{nombre_clin}\"</b>, a quien en adelante se le denominará "
        f"<b>\"EL ACREEDOR\"</b>, la cantidad principal de <b>${monto_tot:,.2f} MXN ({monto_letra})</b>, sujetándose ambas partes a las siguientes:"
    )
    elementos.append(Paragraph(proemio, st_p))
    elementos.append(Paragraph("CLÁUSULAS", st_h3))

    elementos.append(Paragraph(
        f"<b>PRIMERA. OBJETO Y RECONOCIMIENTO DE ADEUDO:</b> \"EL SUSCRIPTOR\" reconoce expresamente adeudar a \"EL ACREEDOR\" "
        f"la suma señalada en el proemio del presente documento por concepto de servicios médico-veterinarios, hospitalización, "
        f"insumos y/o tratamientos brindados al paciente <b>{masc_txt}</b>, manifestando su entera conformidad con los cargos realizados.",
        st_p,
    ))
    elementos.append(Paragraph(
        f"<b>SEGUNDA. PLAZO Y FECHA DE VENCIMIENTO:</b> La totalidad del adeudo deberá quedar liquidada a más tardar el día "
        f"<b>{f_venc}</b>, conforme al calendario de parcialidades pactado en la cláusula cuarta.",
        st_p,
    ))

    lugar = (conv.get("lugar_pago") or "recepcion").strip()
    banco = escape(clin.get("banco") or "________")
    cuenta = escape(clin.get("cuenta_bancaria") or conv.get("cuenta_bancaria") or "____________________")
    titular = f" <b>Titular:</b> {escape(clin['titular_cuenta'])}," if clin.get("titular_cuenta") else ""
    ref_tr = escape(clin.get("referencia_transferencia") or folio_txt)
    conc_tr = f"{prop_txt} - {masc_txt}"

    if lugar == "recepcion":
        txt_lugar = f"directamente en la <b>recepción de \"{nombre_clin}\"</b>, ubicada en {dom_clin}."
    elif lugar == "transferencia":
        txt_lugar = (
            f"mediante <b>transferencia electrónica bancaria</b> bajo los siguientes datos: <b>Banco:</b> {banco}, "
            f"<b>Cuenta / CLABE:</b> {cuenta},{titular} <b>Referencia:</b> {ref_tr} ({folio_txt}), <b>Concepto:</b> {conc_tr}."
        )
    else:
        txt_lugar = (
            f"ya sea en la <b>recepción de \"{nombre_clin}\"</b> ({dom_clin}) o mediante <b>transferencia electrónica bancaria</b>: "
            f"<b>Banco:</b> {banco}, <b>Cuenta / CLABE:</b> {cuenta},{titular} <b>Referencia:</b> {ref_tr} ({folio_txt}), <b>Concepto:</b> {conc_tr}."
        )

    elementos.append(Paragraph(
        f"<b>TERCERA. LUGAR Y FORMA DE PAGO:</b> Todos los pagos derivados del presente pagaré deberán realizarse sin necesidad de previo cobro {txt_lugar}",
        st_p,
    ))
    elementos.append(Paragraph(
        f"<b>CUARTA. PLAN DE PAGOS:</b> El importe total se cubrirá en <b>{len(pagos)}</b> parcialidad(es) sucesiva(s), conforme al siguiente calendario:",
        st_p,
    ))

    # Tabla de Parcialidades con estado de pago actualizado
    filas_pagos = [["#", "Fecha Acordada", "Importe", "Estatus", "Fecha Pago", "Comprobante", "Forma Pago"]]
    pagado_acum = 0.0
    for p in pagos:
        ef = bool(p.get("efectuado"))
        imp = float(p.get("importe") or 0)
        if ef:
            pagado_acum += imp
        filas_pagos.append([
            str(p.get("numero") or ""),
            fecha_legible(p.get("fecha") or ""),
            f"${imp:,.2f}",
            "PAGADO" if ef else "Pendiente",
            (p.get("fecha_pago") or "—") if ef else "—",
            p.get("factura_numero") or p.get("albaran") or "—",
            p.get("tipo_pago") or "—",
        ])

    saldo_rest = max(0.0, round(monto_tot - pagado_acum, 2))
    filas_pagos.append(["", "TOTAL CONVENIO", f"${monto_tot:,.2f}", f"Pagado: ${pagado_acum:,.2f}", "", f"Saldo: ${saldo_rest:,.2f}", ""])

    t_pagos = Table(filas_pagos, colWidths=[0.8 * cm, 3.6 * cm, 2.3 * cm, 2.3 * cm, 2.3 * cm, 3.5 * cm, 3.1 * cm])
    t_pagos.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.6),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (2, 0), (2, -1), "RIGHT"),
        ("ALIGN", (3, 0), (4, -1), "CENTER"),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f1f5f9")),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    elementos.append(t_pagos)
    elementos.append(Spacer(1, 0.25 * cm))

    elementos.append(Paragraph(
        "<b>QUINTA. VENCIMIENTO ANTICIPADO E INTERESES MORATORIOS:</b> La falta de pago puntual de cualquiera de las parcialidades "
        "acordadas dará derecho a \"EL ACREEDOR\" a dar por vencido anticipadamente el plazo total del presente pagaré y exigir de inmediato "
        "el saldo insoluto, generando a partir de la fecha de mora un interés moratorio del <b>3% (tres por ciento) mensual</b> hasta su total liquidación.",
        st_p,
    ))
    elementos.append(Paragraph(
        f"<b>SEXTA. JURISDICCIÓN Y COMPETENCIA:</b> Para la interpretación, cumplimiento y ejecución judicial del presente título de crédito, "
        f"las partes se someten expresamente a las leyes mercantiles aplicables y a la jurisdicción de los tribunales competentes de la ciudad de "
        f"<b>{ciudad_clin}</b>, renunciando a cualquier otro fuero que pudiera corresponderles por razón de sus domicilios presentes o futuros.",
        st_p,
    ))
    p_cierre = Paragraph(
        f"Leído que fue el presente documento y enteradas las partes de su contenido y alcance legal, lo firman de conformidad en "
        f"<b>{ciudad_clin}</b>, el día <b>{f_conv}</b>.",
        st_p,
    )
    t_firmas = Table(
        [
            [
                Paragraph(f"____________________________<br/>{escape(conv.get('otorga') or 'Otorga')}<br/>Otorga el Crédito · {nombre_clin}", st_firma),
                Paragraph(f"____________________________<br/>{escape(conv.get('autoriza') or 'Autoriza')}<br/>Autoriza · Administración", st_firma),
                Paragraph(f"____________________________<br/>{prop_txt}<br/>\"EL SUSCRIPTOR\" (Tutor / Deudor)", st_firma),
            ]
        ],
        colWidths=[5.9 * cm, 5.9 * cm, 6.1 * cm],
    )
    t_firmas.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    elementos.append(KeepTogether([p_cierre, Spacer(1, 0.9 * cm), t_firmas]))

    doc.build(elementos)
    buf.seek(0)
    return buf