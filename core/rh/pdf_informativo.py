# core/rh/pdf_informativo.py
"""Generador de PDFs legales de RH compatible con la app de escritorio."""
from __future__ import annotations
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape
import io
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether

PLANTILLAS_TEXTO = {
    "Llamada de Atención": (
        "ASUNTO: AMONESTACIÓN ESCRITA Y LLAMADA DE ATENCIÓN FORMAL.\n\n"
        "Con fundamento en lo dispuesto por los artículos 134 fracciones I, II y III, y 135 de la Ley Federal del Trabajo, "
        "así como en las disposiciones vigentes del Reglamento Interior de Trabajo y las Políticas Operativas de esta "
        "institución, se emite la presente LLAMADA DE ATENCIÓN derivada de los siguientes hechos:\n\n"
        "[DESCRIBIR AQUÍ LA FALTA, RETARDO, OMISIÓN OPERATIVA O INCUMPLIMIENTO DETECTADO]\n\n"
        "Lo anterior constituye una contravención a sus obligaciones laborales de desempeñar el servicio bajo la dirección "
        "del patrón con la intensidad, cuidado y esmero apropiados. Se le exhorta formalmente a corregir de inmediato su "
        "conducta y apegarse estrictamente a los protocolos internos.\n\n"
        "Se hace de su conocimiento que la presente constancia se integrará a su expediente laboral y que la reincidencia "
        "en estas conductas dará lugar al levantamiento de un Acta Administrativa y a la aplicación de las medidas "
        "disciplinarias correspondientes conforme a la Ley Federal del Trabajo."
    ),
    "Acta Administrativa": (
        "En la ciudad de San Francisco de Campeche, Campeche, siendo las ___:___ horas del día de su fecha, reunidos en las "
        "instalaciones que ocupa el Departamento de Recursos Humanos, comparecen el representante de la Administración, el "
        "colaborador señalado al rubro y dos testigos de asistencia, con el objeto de instrumentar la presente ACTA "
        "ADMINISTRATIVA en términos de los artículos 47, 134, 135 y 422 de la Ley Federal del Trabajo y el Reglamento "
        "Interior de Trabajo vigente.\n\n"
        "HECHOS QUE MOTIVAN LA PRESENTE ACTA:\n"
        "[DETALLAR CON PRECISIÓN FECHA, HORA, LUGAR, CIRCUNSTANCIAS DE MODO Y PRUEBAS DE LA FALTA COMETIDA]\n\n"
        "USO DE LA PALABRA AL COLABORADOR (GARANTÍA DE AUDIENCIA):\n"
        "Acto seguido, se concede el uso de la voz al colaborador para que manifieste lo que a su derecho convenga respecto "
        "a los hechos imputados, quien declara: '[ESCRIBIR AQUÍ LA DECLARACIÓN DEL COLABORADOR]'.\n\n"
        "DECLARACIÓN DE LOS TESTIGOS:\n"
        "Los testigos presentes ratifican haber presenciado los hechos asentados en el cuerpo de la presente actuación.\n\n"
        "No habiendo más hechos que hacer constar, se cierra la presente Acta Administrativa previa lectura de su contenido, "
        "firmando al margen y al calce los que en ella intervinieron para los efectos legales y administrativos a que haya lugar."
    ),
    "Cambio de Horario": (
        "ASUNTO: NOTIFICACIÓN DE MODIFICACIÓN DE JORNADA Y HORARIO DE LABORES.\n\n"
        "Con fundamento en los artículos 25 fracción V, 59 y 60 de la Ley Federal del Trabajo, y de conformidad con las "
        "cláusulas establecidas en su Contrato Individual de Trabajo y el Reglamento Interior vigente, por medio de la "
        "presente se le notifica formalmente la actualización de su horario laboral, el cual entrará en vigor a partir "
        "del día [DD/MM/AAAA], quedando establecido bajo las siguientes condiciones:\n\n"
        "- Jornada y Horario Asignado: [EJ. LUNES A VIERNES DE 09:00 A 17:00 HRS / SÁBADO DE 09:00 A 14:00 HRS]\n"
        "- Tiempo de descanso / alimentos: [EJ. 30 MINUTOS INTERMEDIOS]\n"
        "- Día de descanso semanal: [EJ. DOMINGO]\n"
        "- Motivo operativo: [REORGANIZACIÓN DE ÁREAS / NECESIDADES DEL SERVICIO / ACUERDO ENTRE PARTES]\n\n"
        "El presente ajuste respeta íntegramente los límites máximos de la jornada legal establecidos en la Ley Federal del "
        "Trabajo. Agradecemos su puntualidad y compromiso en el cumplimiento de esta nueva programación."
    ),
    "Comunicado General": (
        "COMUNICADO OFICIAL DE RECURSOS HUMANOS Y ADMINISTRACIÓN.\n\n"
        "A todo el personal colaborador de la institución:\n\n"
        "Con fundamento en las facultades de organización y dirección previstas en la Ley Federal del Trabajo y el "
        "Reglamento Interior de Trabajo vigente, se hace de su conocimiento la siguiente disposición interna de observancia "
        "obligatoria para todas las áreas operativas y administrativas:\n\n"
        "[REDACTAR AQUÍ EL AVISO, POLÍTICA INTERNA, PROTOCOLO O DISPOSICIÓN OFICIAL]\n\n"
        "El cumplimiento puntual de estas medidas garantiza la seguridad, el orden operativo y la calidad en nuestro "
        "servicio. Cualquier duda respecto a la aplicación del presente comunicado deberá canalizarse directamente con el "
        "Departamento de Recursos Humanos."
    ),
    "Circular": (
        "CIRCULAR INTERNA DE RECURSOS HUMANOS Y ADMINISTRACIÓN.\n\n"
        "A todo el personal colaborador de la clínica:\n\n"
        "Por medio de la presente circular se comunica la siguiente instrucción operativa que deberá observarse "
        "a partir de la fecha de emisión:\n\n"
        "[REDACTAR AQUÍ LAS INSTRUCCIONES O PROCEDIMIENTOS DE LA CIRCULAR]\n\n"
        "Agradecemos su colaboración y estricto apego a lo dispuesto en este documento."
    ),
    "Aviso": (
        "AVISO INFORMATIVO.\n\n"
        "Se hace del conocimiento de todo el personal colaborador lo siguiente:\n\n"
        "[REDACTAR AQUÍ EL AVISO GENERAL, FECHA DE EVENTO, SUSPENSIÓN O RECORDATORIO]\n\n"
        "Para cualquier aclaración favor de acudir con la Administración."
    ),
    "Memorándum": (
        "MEMORÁNDUM INTERNO.\n\n"
        "Por medio del presente memorándum se le solicita atender de manera puntual la siguiente indicación "
        "relacionada con sus actividades y responsabilidades dentro de su área:\n\n"
        "[DETALLAR AQUÍ LA INDICACIÓN, SEGUIMIENTO O REQUERIMIENTO ESPECÍFICO]\n\n"
        "Sin más por el momento, quedo atento(a) al cumplimiento de lo aquí señalado."
    ),
    "Lineamiento": (
        "LINEAMIENTO OPERATIVO Y DE CONDUCTA.\n\n"
        "Con fundamento en el Reglamento Interior de Trabajo vigente, se establece el siguiente lineamiento "
        "de observancia general para el correcto desempeño de las funciones en la clínica:\n\n"
        "[DESCRIBIR AQUÍ LAS REGLAS, POLÍTICAS O ESTÁNDARES DE OPERACIÓN]\n\n"
        "La supervisión y cumplimiento del presente lineamiento queda a cargo de las jefaturas de área y Administración."
    ),
    "Comisión Temporal": (
        "ASUNTO: ASIGNACIÓN TEMPORAL DE FUNCIONES Y/O AJUSTE OPERATIVO DE HORARIO.\n\n"
        "Con fundamento en las facultades de organización operativa previstas en la Ley Federal del Trabajo y en el "
        "Reglamento Interior de Trabajo vigente, derivado de la incapacidad temporal de {ausente}, "
        "por medio de la presente se le notifica su comisión temporal para apoyar en las actividades del área de "
        "{area_cubrir} durante los días {fecha_inicio} al {fecha_fin} (un total de {dias} día(s)).\n\n"
        "CONDICIONES DE LA COBERTURA Y HORARIO:\n"
        "- Modalidad de cobertura: {modalidad}\n"
        "- Horario asignado durante la comisión: {horario}\n"
        "- Fecha de reincorporación a sus funciones y horario habituales: {fecha_regreso}\n\n"
        "Se hace constar que la presente medida responde estrictamente a una contingencia operativa temporal, "
        "respeta los límites máximos de su jornada legal y no modifica su puesto titular, antigüedad, salario base "
        "ni prestaciones vigentes. Agradecemos de antemano su disposición y trabajo en equipo."
    ),
}

def generar_pdf_borrador_rh(
    ruta_destino: Path,
    empleado: dict | None,
    tipo_documento: str,
    cuerpo_texto: str,
    empleados_activos: list[dict] | None = None,
    alcance_comunicado: str = "TODO EL PERSONAL COLABORADOR",
) -> Path:
    ruta_destino.parent.mkdir(parents=True, exist_ok=True)
    TIPOS_GENERALES = {"Comunicado General", "Circular", "Aviso", "Lineamiento"}
    es_comunicado = empleado is None or tipo_documento in TIPOS_GENERALES

    doc = SimpleDocTemplate(
        str(ruta_destino),
        pagesize=letter,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.8 * cm,
    )
    styles = getSampleStyleSheet()

    st_emp = ParagraphStyle("EmpH", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=13, textColor=colors.HexColor("#1e293b"), spaceAfter=1)
    st_sub = ParagraphStyle("EmpSub", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, textColor=colors.HexColor("#64748b"), spaceAfter=6)
    st_tit = ParagraphStyle("DocTit", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=12, alignment=1, textColor=colors.HexColor("#0f172a"), spaceBefore=6, spaceAfter=8)
    st_cuerpo = ParagraphStyle("DocCuerpo", parent=styles["Normal"], fontName="Helvetica", fontSize=10, leading=14.5, alignment=4, spaceAfter=8, allowSplitting=0,)
    st_firma = ParagraphStyle("DocFirma", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9, alignment=1, leading=12)
    st_firma_sub = ParagraphStyle("DocFirmaSub", parent=styles["Normal"], fontName="Helvetica", fontSize=8, alignment=1, textColor=colors.HexColor("#475569"))

    fecha_actual = datetime.now().strftime("%d/%m/%Y")

    logo_path = Path(__file__).resolve().parents[2] / "static" / "logo.png"
    ...
    if logo_path.exists():
        img_logo = Image(str(logo_path), width=2.0 * cm, height=2.0 * cm, kind="proportional", mask="auto")

    texto_header = Paragraph(
        "<b>CLÍNICA VETERINARIA BAALAK · PRADO</b><br/>"
        "<font size=8.5 color='#64748b'>Departamento de Recursos Humanos · San Francisco de Campeche, Campeche</font>",
        st_emp,
    )

    if logo_path.exists():
        img_logo = Image(str(logo_path), width=2.1 * cm, height=2.1 * cm, kind="proportional")
        t_head = Table([[img_logo, texto_header]], colWidths=[2.4 * cm, 15.5 * cm])
        t_head.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        elementos = [
            t_head,
            HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#2563eb"), spaceAfter=8),
            Paragraph(escape(tipo_documento.upper()), st_tit),
        ]
    else:
        elementos = [
            Paragraph("CLÍNICA VETERINARIA BAALAK · PRADO", st_emp),
            Paragraph("Departamento de Recursos Humanos · San Francisco de Campeche, Campeche", st_sub),
            HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#2563eb"), spaceAfter=8),
            Paragraph(escape(tipo_documento.upper()), st_tit),
        ]

    if es_comunicado:
        elementos.append(Paragraph(f"<para align='right'><b>San Francisco de Campeche, Campeche a {fecha_actual}</b></para>", st_sub))
        elementos.append(Paragraph(f"<b>DIRIGIDO A: {escape(alcance_comunicado.upper())}</b>", styles["Normal"]))
        elementos.append(Spacer(1, 0.35 * cm))
    else:
        assert empleado is not None
        ficha_data = [
            [
                Paragraph(f"<b>Colaborador:</b> {escape(empleado.get('nombre_completo', ''))}", styles["Normal"]),
                Paragraph(f"<b>Fecha:</b> {fecha_actual}", styles["Normal"]),
            ],
            [
                Paragraph(f"<b>Puesto:</b> {escape(empleado.get('puesto', ''))}  |  <b>Área:</b> {escape(empleado.get('area', ''))}", styles["Normal"]),
                Paragraph(f"<b>ID Empleado:</b> {escape(str(empleado.get('numero_empleado', '')))}", styles["Normal"]),
            ],
        ]
        t_ficha = Table(ficha_data, colWidths=[11.5 * cm, 6.4 * cm])
        t_ficha.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ]))
        elementos.append(t_ficha)
        elementos.append(Spacer(1, 0.45 * cm))

    for linea in (cuerpo_texto or "").strip().split("\n"):
        txt = linea.strip()
        if txt:
            elementos.append(Paragraph(escape(txt), st_cuerpo))
        else:
            elementos.append(Spacer(1, 0.2 * cm))

    elementos.append(Spacer(1, 0.9 * cm))

    if es_comunicado:
        elementos.append(KeepTogether([
            Spacer(1, 0.9 * cm),
            Paragraph("_________________________________________", st_firma),
            Paragraph("Departamento de Recursos Humanos / Administración", st_firma),
        ]))
        elementos.append(Spacer(1, 0.6 * cm))

        activos = empleados_activos or []
        if activos:
            elementos.append(Paragraph("<b>LISTA DE COLABORADORES ENTERADOS (FIRMA DE CONFORMIDAD)</b>", styles["Normal"]))
            elementos.append(Spacer(1, 0.2 * cm))
            filas_tabla = [["ID", "Nombre Completo", "Área", "Firma de Enterado"]]
            for emp_item in activos:
                filas_tabla.append([
                    str(emp_item.get("numero_empleado") or ""),
                    emp_item.get("nombre_completo") or "",
                    emp_item.get("area") or "",
                    "",
                ])
            t_ent = Table(filas_tabla, colWidths=[2.2 * cm, 7.2 * cm, 3.5 * cm, 5.0 * cm], repeatRows=1)
            t_ent.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (0, 0), (0, -1), "CENTER"),
                ("ALIGN", (2, 0), (2, -1), "CENTER"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]))
            elementos.append(t_ent)
    else:
        assert empleado is not None
        t_firmas = Table(
            [
                [
                    Paragraph("___________________________________", st_firma),
                    Paragraph("___________________________________", st_firma),
                ],
                [
                    Paragraph(escape(empleado.get("nombre_completo", "")), st_firma),
                    Paragraph("Departamento de Recursos Humanos", st_firma),
                ],
                [
                    Paragraph("Firma de Enterado del Colaborador", st_firma_sub),
                    Paragraph("Representante Patronal / Administración", st_firma_sub),
                ],
            ],
            colWidths=[8.95 * cm, 8.95 * cm],
        )
        t_firmas.setStyle(TableStyle([
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        elementos.append(t_firmas)

        if "acta" in tipo_documento.lower():
            elementos.append(Spacer(1, 1.1 * cm))
            t_testigos = Table(
                [
                    [
                        Paragraph("___________________________________", st_firma),
                        Paragraph("___________________________________", st_firma),
                    ],
                    [
                        Paragraph("Testigo de Asistencia 1", st_firma),
                        Paragraph("Testigo de Asistencia 2", st_firma),
                    ],
                ],
                colWidths=[8.95 * cm, 8.95 * cm],
            )
            t_testigos.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER")]))
            elementos.append(t_testigos)

    doc.build(elementos)
    return ruta_destino

def _fmt_hm(horas_dec: float) -> str:
    signo = "-" if horas_dec < -0.0001 else ""
    total_min = round(abs(float(horas_dec or 0)) * 60)
    if total_min == 0:
        return "0m"
    h, m = divmod(total_min, 60)
    if h > 0 and m > 0:
        return f"{signo}{h}h {m}m"
    if h > 0:
        return f"{signo}{h}h"
    return f"{signo}{m}m"

def _rango_jueves_miercoles(hoy: date | None = None) -> tuple[date, date]:
    """Devuelve (jueves_inicio, miercoles_fin) de la semana operativa más reciente/actual."""
    ref = hoy or date.today()
    # weekday(): Lun=0, Mar=1, Mié=2, Jue=3, Vie=4, Sáb=5, Dom=6
    dias_desde_jueves = (ref.weekday() - 3) % 7
    jueves = ref - timedelta(days=dias_desde_jueves)
    miercoles = jueves + timedelta(days=6)
    return jueves, miercoles

def generar_pdf_reporte_rh(vista: str, data: dict) -> io.BytesIO:
    buf = io.BytesIO()
    es_roles = (vista == "roles")
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(letter) if es_roles else letter,
        leftMargin=1.2 * cm,
        rightMargin=1.2 * cm,
        topMargin=1.2 * cm,
        bottomMargin=1.2 * cm,
    )
    styles = getSampleStyleSheet()
    st_celda = ParagraphStyle("CeldaWrap", parent=styles["Normal"], fontName="Helvetica", fontSize=7.8, leading=9.5)
    st_sec = ParagraphStyle("SecEmp", parent=styles["Heading4"], fontName="Helvetica-Bold", fontSize=9.5, textColor=colors.HexColor("#0f172a"), spaceBefore=8, spaceAfter=3)

    logo_path = Path(__file__).resolve().parents[2] / "static" / "logo.png"
    ...
    if logo_path.exists():
        img_logo = Image(str(logo_path), width=2.0 * cm, height=2.0 * cm, kind="proportional", mask="auto")

    if vista == "roles":
        subtitulo_rep = "Rol de Trabajo"
    elif vista == "vacaciones":
        subtitulo_rep = "Control de Vacaciones"
    else:
        subtitulo_rep = "Reporte de Horas Devolutivas"

    titulo_head = Paragraph(
        f"<b>CLÍNICA VETERINARIA BAALAK · PRADO</b><br/>"
        f"<font size=8.5 color='#64748b'>Departamento de Recursos Humanos · {subtitulo_rep}</font>",
        styles["Normal"],
    )

    if logo_path.exists():
        img = Image(str(logo_path), width=1.8 * cm, height=1.8 * cm, kind="proportional")
        t_h = Table([[img, titulo_head]], colWidths=[2.1 * cm, 16.5 * cm])
        t_h.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        elementos = [t_h, HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#2563eb"), spaceAfter=6)]
    else:
        elementos = [titulo_head, HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#2563eb"), spaceAfter=6)]

    if es_roles:
        elementos.append(Paragraph(f"<b>Rol de Turnos Semanal — W{data['semana']:02d} ({data['anio']}) · {data['rango_legible']}</b>", styles["Normal"]))
        elementos.append(Spacer(1, 0.2 * cm))
        dias_nom = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
        dias_sem = data["dias_semana"]
        th_dias = [f"{dias_nom[i]} {d[8:10]}/{d[5:7]}" for i, d in enumerate(dias_sem)]

        cfg = data.get("config_rh") or {}
        puestos_cfg = cfg.get("puestos") or {}
        secciones = ["Baalak Central", "Baalak Prado"]
        if cfg.get("mostrar_eventos"):
            secciones.append("Eventos")

        for sec in secciones:
            lista_puestos = puestos_cfg.get(sec) or []
            if not lista_puestos:
                continue
            elementos.append(Paragraph(f"<b>{escape(sec.upper())}</b>", styles["Heading4"]))
            rows = [["Puesto"] + th_dias]
            for puesto in lista_puestos:
                clv_base = f"{sec}::{puesto}".lower()
                fila = [puesto]
                for d in dias_sem:
                    lineas_celda = []
                    for f in data.get("filas_roles") or []:
                        cel = next((c for c in f.get("celdas") or [] if c["fecha"] == d), None)
                        if not cel:
                            continue
                        alias = (f.get("nombre_corto") or "").strip() or f["nombre"].split()[0]
                        for t_raw in (cel.get("turno") or "").split("|"):
                            t_clean = t_raw.strip()
                            t_low = t_clean.lower()
                            if t_low.startswith(f"{clv_base}::m") or t_low.startswith(f"{clv_base}::v"):
                                partes_t = t_clean.split("::")
                                hor = partes_t[3].strip() if len(partes_t) >= 4 else ""
                                lineas_celda.append(f"{hor} · {alias}" if hor else alias)
                            elif t_low == clv_base:
                                lineas_celda.append(alias)
                    fila.append("\n".join(lineas_celda) if lineas_celda else "—")
                rows.append(fila)

            t = Table(rows, colWidths=[3.8 * cm] + [3.05 * cm] * 7, repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("ALIGN", (1, 0), (-1, -1), "CENTER"),
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]))
            elementos.append(KeepTogether([t, Spacer(1, 0.3 * cm)]))

        doc.build(elementos)
        buf.seek(0)
        return buf

    if vista == "vacaciones":
        ref_fecha = date.fromisoformat(data["corte_hasta"]) if data.get("corte_hasta") else None
        jue_ini, mie_fin = _rango_jueves_miercoles(ref_fecha)
        jue_iso, mie_iso = jue_ini.isoformat(), mie_fin.isoformat()

        elementos.append(Paragraph(
            f"<b>Reporte Semanal de Control de Vacaciones</b><br/>"
            f"<font size=8.5 color='#475569'>Corte semanal: <b>Jueves {jue_ini.strftime('%d/%m/%Y')} al Miércoles {mie_fin.strftime('%d/%m/%Y')}</b> · Emitido: {datetime.now().strftime('%d/%m/%Y %H:%M')}</font>",
            styles["Normal"],
        ))
        elementos.append(Spacer(1, 0.25 * cm))

        def _fmt_d(v: float) -> str:
            return f"{v:g} d"

        res_rows = [["Colaborador", "Ingreso / Antig.", "Por Ley", "Tomados", "Restantes"]]
        for r in data.get("resumen_vacaciones") or []:
            if (r.get("estatus") or "").upper() == "BAJA" and r["dias_tomados"] == 0:
                continue
            ant_txt = f"{r['fecha_ingreso']} ({r['anios_antiguedad']}a)" if r["fecha_ingreso"] else "Sin fecha"
            res_rows.append([
                r["nombre"],
                ant_txt,
                _fmt_d(r["dias_correspondientes"]),
                _fmt_d(r["dias_tomados"]),
                _fmt_d(r["dias_restantes"]),
            ])

        t_vac = Table(res_rows, colWidths=[6.2 * cm, 4.4 * cm, 2.6 * cm, 2.6 * cm, 2.8 * cm], repeatRows=1)
        t_vac.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
            ("FONTNAME", (-1, 1), (-1, -1), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        elementos.append(t_vac)
        elementos.append(Spacer(1, 0.35 * cm))

        movs_vac = data.get("movimientos_vacaciones") or []
        movs_sem = [m for m in movs_vac if jue_iso <= m["fecha_inicio"] <= mie_iso or jue_iso <= m["fecha_fin"] <= mie_iso]
        lista_mostrar = movs_sem if movs_sem else movs_vac[:25]
        titulo_det = "DÍAS TOMADOS EN LA SEMANA DEL CORTE (JUE–MIÉ)" if movs_sem else "HISTORIAL DE DÍAS TOMADOS / AJUSTES"

        elementos.append(Paragraph(f"<b>{titulo_det}</b>", styles["Heading4"]))
        det_rows = [["Colaborador", "Del", "Al", "Días", "Tipo / Observaciones"]]
        for m in lista_mostrar:
            det_rows.append([
                m["empleado_nombre"],
                m["fecha_inicio"],
                m["fecha_fin"],
                _fmt_d(m["dias"]),
                Paragraph(escape(f"{m['tipo']}{': ' + m['notas'] if m['notas'] else ''}"), st_celda), # type: ignore
            ])
        if len(det_rows) == 1:
            det_rows.append(["Sin días de vacaciones tomados en este periodo", "—", "—", "0 d", "—"])

        t_det_v = Table(det_rows, colWidths=[5.2 * cm, 2.2 * cm, 2.2 * cm, 1.8 * cm, 7.2 * cm], repeatRows=1)
        t_det_v.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.8),
            ("ALIGN", (3, 0), (3, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        elementos.append(t_det_v)

        doc.build(elementos)
        buf.seek(0)
        return buf

    # --- REPORTE SEMANAL DE BANCO DE HORAS (CORTE JUEVES A MIÉRCOLES) ---
    ref_fecha = date.fromisoformat(data["corte_hasta"]) if data.get("corte_hasta") else None
    jue_ini, mie_fin = _rango_jueves_miercoles(ref_fecha)
    jue_iso, mie_iso = jue_ini.isoformat(), mie_fin.isoformat()

    elementos.append(Paragraph(
        f"<b>Reporte Semanal de Banco de Horas Devolutivas</b><br/>"
        f"<font size=8.5 color='#475569'>Periodo semanal: <b>Jueves {jue_ini.strftime('%d/%m/%Y')} al Miércoles {mie_fin.strftime('%d/%m/%Y')}</b> · Emitido: {datetime.now().strftime('%d/%m/%Y %H:%M')}</font>",
        styles["Normal"],
    ))
    elementos.append(Spacer(1, 0.25 * cm))

    movs_todos = data.get("movimientos_horas") or []
    movs_por_emp: dict[int, list[dict]] = {}
    for m in movs_todos:
        movs_por_emp.setdefault(m["empleado_id"], []).append(m)

    # 1. Tabla Resumen Ejecutivo por Colaborador
    resumen_rows = [["Colaborador", "Área", "Saldo Anterior", "Acum. Semana", "Canj. Semana", "Saldo Total"]]
    empleados_con_detalle = []

    for emp in data.get("resumen_horas") or []:
        eid = emp["empleado_id"]
        movs_e = sorted(movs_por_emp.get(eid, []), key=lambda x: (x["fecha"], x["id"]))

        saldo_ant = 0.0
        acum_sem = 0.0
        canj_sem = 0.0
        movs_semana = []
        movs_previos = []

        for m in movs_e:
            f = (m.get("fecha") or "")[:10]
            delta = m["horas"] if m["signo"] > 0 else -m["horas"]
            if f < jue_iso:
                saldo_ant += delta
                movs_previos.append(m)
            elif jue_iso <= f <= mie_iso:
                if m["signo"] > 0:
                    acum_sem += m["horas"]
                else:
                    canj_sem += m["horas"]
                movs_semana.append(m)

        saldo_fin = round(saldo_ant + acum_sem - canj_sem, 6)

        # Incluir en el reporte a quienes tengan saldo pendiente o actividad esta semana
        if abs(saldo_fin) > 0.0001 or acum_sem > 0 or canj_sem > 0:
            resumen_rows.append([
                emp["nombre"],
                emp["area"] or emp["puesto"] or "—",
                _fmt_hm(saldo_ant),
                f"+{_fmt_hm(acum_sem)}" if acum_sem > 0 else "0m",
                f"-{_fmt_hm(canj_sem)}" if canj_sem > 0 else "0m",
                _fmt_hm(saldo_fin),
            ])
            empleados_con_detalle.append({
                "emp": emp,
                "saldo_ant": saldo_ant,
                "acum_sem": acum_sem,
                "canj_sem": canj_sem,
                "saldo_fin": saldo_fin,
                "movs_previos": movs_previos,
                "movs_semana": movs_semana,
            })

    if len(resumen_rows) == 1:
        resumen_rows.append(["Sin saldos ni movimientos pendientes en este corte", "", "0m", "0m", "0m", "0m"])

    t_res = Table(resumen_rows, colWidths=[5.6 * cm, 3.6 * cm, 2.4 * cm, 2.4 * cm, 2.4 * cm, 2.4 * cm], repeatRows=1)
    t_res.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (1, -1), "LEFT"),
        ("FONTNAME", (-1, 1), (-1, -1), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    elementos.append(t_res)
    elementos.append(Spacer(1, 0.35 * cm))

    # 2. Desglose Detallado por Empleado (Semana Actual + Acumulado Anterior con Motivos)
    if empleados_con_detalle:
        elementos.append(Paragraph("<b>DESGLOSE DE MOVIMIENTOS Y MOTIVOS POR COLABORADOR</b>", styles["Heading4"]))

    for item in empleados_con_detalle:
        emp = item["emp"]
        encabezado_emp = Paragraph(
            f"{escape(emp['nombre'])} <font size=8 color='#64748b'>({escape(emp['area'] or emp['puesto'] or 'General')})</font> — "
            f"<font size=8>Anterior: <b>{_fmt_hm(item['saldo_ant'])}</b> · Esta semana: <b>+{_fmt_hm(item['acum_sem'])} / -{_fmt_hm(item['canj_sem'])}</b> · "
            f"Total a favor: <b>{_fmt_hm(item['saldo_fin'])}</b></font>",
            st_sec,
        )

        det_rows = [["Periodo", "Fecha", "Tipo de movimiento", "Tiempo", "Motivo / Justificación"]]

        # Mostrar historial previo si tiene saldo acumulado de semanas pasadas
        if abs(item["saldo_ant"]) > 0.0001 and item["movs_previos"]:
            for m in item["movs_previos"]:
                s_txt = "+" if m["signo"] > 0 else "-"
                det_rows.append([
                    "Sem. anterior",
                    m["fecha"],
                    m["tipo"],
                    f"{s_txt}{_fmt_hm(m['horas'])}",
                    Paragraph(escape(m.get("motivo") or "—"), st_celda), # type: ignore
                ])

        # Mostrar movimientos de la semana actual (Jue a Mié)
        for m in item["movs_semana"]:
            s_txt = "+" if m["signo"] > 0 else "-"
            det_rows.append([
                "Esta semana",
                m["fecha"],
                m["tipo"],
                f"{s_txt}{_fmt_hm(m['horas'])}",
                Paragraph(escape(m.get("motivo") or "—"), st_celda), # type: ignore
            ])

        t_det = Table(det_rows, colWidths=[2.3 * cm, 2.1 * cm, 4.0 * cm, 2.0 * cm, 8.4 * cm], repeatRows=1)
        t_det.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.8),
            ("ALIGN", (3, 0), (3, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        elementos.append(KeepTogether([encabezado_emp, t_det]))

    doc.build(elementos)
    buf.seek(0)
    return buf