# Contexto Técnico — VetSuite Web

## 1. Stack y Entorno

* **Backend:** Python 3.14 + FastAPI + Uvicorn + SQLite3 (`vetsuite.db` en la raíz).
* **Frontend:** Jinja2 + Tabler CSS/JS 1.4.0 + Tabler Icons 3.31.0 servidos 100% en local desde `static/vendor/` (sin dependencia de CDNs externos).
* **Integración Cloud / App Android:** Supabase (`shared/supabase_client.py`) para sincronización de tarifas hacia la aplicación móvil Android.
* **Arranque:** `uvicorn main:app --host 0.0.0.0 --port 8000 --reload`
* **Sucursales activas:** Baalak (Central) y Prado (Animalia).

---

## 2. Arquitectura y Módulos Compartidos (`shared/`)

Toda la lógica transversal vive en `shared/` para evitar duplicación:

| Archivo | Responsabilidad |
| :--- | :--- |
| `shared/rutas.py` | Única fuente de verdad de rutas (`BASE_DIR`, `DB_PATH`, `UPLOADS_DIR`, `CONFIG_DIR`, `INGRESOS_DIR`, `EGRESOS_DIR`, `EGRESOS_CONTABILIDAD_DIR`, `SAT_HISTORIAL_DIR`, `EFIRMA_DIR`, `CPC_DIR`, `COSTOS_CONFIG`, etc.). |
| `shared/db.py` | Conexión SQLite con WAL, `busy_timeout=5000`, `row_factory=sqlite3.Row` e inicialización completa del esquema y migraciones idempotentes. |
| `shared/json_store.py` | Lectura y escritura atómica de archivos JSON (`leer_json`, `guardar_json`). |
| `shared/fechas.py` | `MESES_ES`, `MESES_CARPETA`, `normalizar_fecha_iso`, `fecha_larga`, `semana_actual`, `rango_semana_iso`, `dias_semana_iso`. |
| `shared/texto.py` | `normalizar_texto`, `limpiar_nombre_archivo`, `clasificar_sucursal_por_texto`. |
| `shared/whatsapp.py` | `limpiar_telefono`, `construir_url_wa`, `renderizar_plantilla`. |
| `shared/arbol.py` | `construir_arbol(filas, extractor_ruta, extractor_metricas)` que genera la estructura recursiva `{n, total, hijos}` consumida por `VetUI.renderizarArbol`. |
| `shared/excel_styles.py` | Estilos `openpyxl` unificados (`FORMATO_MONEDA`, `estilizar_encabezado`, `autoajustar_columnas`). |
| `shared/archivos.py` | `resolver_path_seguro` y `resetear_directorio`. |
| `shared/jobs.py` | Gestor en memoria con lock y TTL de trabajos en segundo plano (descargas de Gmail y SAT). |
| `shared/semanas.py` | Control unificado de semanas ISO 8601 (`abierta`/`cerrada`) en SQLite. |
| `shared/supabase_client.py` | Cliente asíncrono de Supabase (`get_supabase()`) para sincronización de precios con la app Android. |
| `shared/templates_shared.py` | Instancia única de `Jinja2Templates` con filtro `moneda` y helpers globales `modulos_ip` y `es_admin_ip`. |

---

## 3. Estándares de Interfaz (UI / UX)

* **Base y Componentes:** Todas las vistas heredan de `templates/base.html` e importan `templates/components/ui.html` (`ui.header`, `ui.boton`, `ui.menu_mas`, `ui.modal`, `ui.modal_arbol`).
* **Estilos y JS Global:** `static/style.css` y `static/app.js` exponen el objeto global `VetUI` (`VetUI.api`, `VetUI.toast`, `VetUI.abrirModal`, `VetUI.cerrarModal`, `VetUI.renderizarArbol`, `VetUI.vincularBuscadorTabla`, `VetUI.fmtMonto`, `VetUI.escapeHtml`).
* **Convenciones de diseño obligatorias:**
  1. **Botones:** Todos los botones del sistema usan estilo `btn-outline-*` (`btn-sm`), sin botones sólidos rellenos.
  2. **Inputs numéricos / montos:** Usar `type="text" inputmode="decimal"` en formularios financieros para evitar modificaciones accidentales con las flechas o la rueda del ratón.
  3. **Ubicación fija en barras de herramientas (`.vet-toolbar`):**
     * **Izquierda:** Acción principal del módulo (`Descargar de Gmail`, `Descargar del SAT`, `< Semana >`, `Nuevo convenio`, `Importar Excel QVET`, `Enviar WhatsApp`, `Guardar cambios` / `Sincronizar Supabase`).
     * **Derecha:** `Ver registros` (`btn-outline-secondary`) -> `Descargar ZIP / Exportar Excel` (`btn-outline-success`) -> menú desplegable `⋯ Más` (`ui.menu_mas`).
  4. **Interacción por doble clic:**
     * **Corte Semanal:** 1 clic selecciona celda; doble clic abre modal de captura (`data-*` con delegación de eventos).
     * **Servicios Externos:** 1 clic selecciona fila; doble clic abre modal de edición (sin botones de acción en fila; estado pagado validado por fecha y tipo de pago; recuperación con `N/A`, `No`, `Sí`).
     * **Convenios:** 1 clic selecciona fila; doble clic abre `/convenios/{id}/editar` (sin botones Editar/Imprimir en fila; columna Acciones solo visible si hay borradores eliminables).
     * **Cuentas por Cobrar:** 1 clic selecciona fila; doble clic abre expediente y bitácora (módulo exclusivo de administración con visibilidad total de clientes, convenios, institucionales y colaboradores).
     * **Permisos IP:** 1 clic selecciona fila; doble clic edita permisos; la IP principal (`127.0.0.1` o `ip_actual`) está protegida contra edición/eliminación.
  5. **Recordatorios:** Un único botón superior `Enviar WhatsApp` envía la fila seleccionada o el siguiente registro pendiente visible. En la pestaña `Cuentas por Cobrar`, recepción cuenta con botón `Bitácora` para registrar respuestas y promesas de pago directamente en SQLite.

---

## 4. Módulos del Sistema (`routers/` y `core/`)

1. **Ingresos (`routers/ingresos.py`, `ingresos/`):** Descarga CFDI 4.0 desde Gmail IMAP en background, parser XML, almacenamiento ordenado en `uploads/ingresos/`, Excel mensual, ZIP mensual y configuración de Gmail en modal.
2. **Egresos (`routers/egresos.py`, `egresos/`):** Descarga masiva SAT con e.firma en background (`sat_wrapper.py`), clasificación PUE/PPD, snapshot histórico (`core/sat_historial.py`), ZIP mensual y configuración e.firma dentro de `⋯ Más`.
3. **Corte Semanal (`routers/corte_semanal.py`, `core/corte_semanal/`):** Matriz diaria tipo Excel con expresiones matemáticas (`1200+350`), cálculo automático de efectivo cobrado y exportación a Excel oficial al cerrar semana.
4. **Servicios Externos (`routers/servicios_externos.py`, `core/servicios_externos/`):** Control semanal de servicios externos, edición por doble clic, estados `pagado`/`pendiente` validados en modal y cierre de semana.
5. **Convenios (`routers/convenios.py`, `core/convenios/`):** Pagarés con conversión de monto a letra, plan de pagos en abonos, alertas de vencimiento e impresión directa silenciosa vía `<iframe>` oculto.
6. **Cuentas por Cobrar (`routers/cuentas_por_cobrar.py`, `core/cuentas_por_cobrar/`):** Importación multi-sucursal (`Baalak` / `Prado` / `Baalak + Prado`) de cartera QVET validando columna `CLÍNICA`, semáforo de antigüedad, aviso fijo en pantalla cuando se detectan albaranes de convenios saldados en QVET, clasificación de clientes (`normal`, `institucional`, `colaborador`), envío editable de estados de cuenta por WhatsApp y bitácora de respuestas.
7. **Costos de Servicios (`routers/costos_servicios.py`, `core/costos_servicios/`):** Calculadora en tiempo real de costos operativos para **Transporte** (`$/km`, depreciación, chofer, gasolina, mantenimiento, horas extra, comisiones y tabla de tarifas por zona sincronizable con `zonas_precios` en Supabase para la app Android) y **Estética** (cotizador por raza, peso, 5 tamaños y 5 tipos de pelo con exportación a Excel).
8. **Recordatorios (`routers/recordatorios.py`, `core/recordatorios/`):** Importación de citas, vacunas y listas libres desde Excel, CRUD de plantillas libres, puente en vivo con `cpc_clientes` para captura de bitácora por recepción y generación de enlaces `wa.me`.
9. **Permisos IP (`routers/admin_ips.py`, `core/permisos_ip.py`):** Middleware de control de acceso por dirección IP en red local.

Estructura de carpetas y archivos (vetsuite_web/)

vetsuite_web/
├── core/                                # Lógica de negocio de módulos operativos
│   ├── convenios/
│   │   ├── helpers.py                   # Folios, búsqueda en ingresos, estado de pagos y seguridad
│   │   └── numero_a_letras.py           # Conversión exacta de montos MXN a texto legal
│   │
│   ├── corte_semanal/
│   │   ├── excel_corte.py               # Generador del Excel oficial al cerrar semana   
│   │   └──  expr.py                      # Evaluación segura de sumas (1200+350) y totales diarios/semanales
│   │
│   ├── costos_servicios/
│   │   └──  calculos.py                 # Cálculo editable de costos operativos y tarifas sugeridas para Transporte y Estética
│   │
│   ├── inventarios/
│   │   ├── parser_ventas.py             # Lee el Excel crudo diario de QVET (deduplica líneas ya importadas)
│   │   ├── analisis_demanda.py          # Detecta recurrencia por cliente, ciclo de días y punto de reorden
│   │   └── excel_pedido.py              # Exporta la orden de compra sugerida para proveedor (15 o 30 días)
│   │
│   ├── cuentas_por_cobrar/
│   │   ├── bitacora.py                  # Seguimiento de llamadas, promesas y verificación QVET
│   │   ├── calculos.py                  # Antigüedad en días, semáforo y normalización
│   │   ├── config.py                    # Semáforo, clientes institucionales y plantillas CPC
│   │   ├── cruce_convenios.py           # Cruce automático entre cartera CPC y convenios activos
│   │   ├── parser_qvet.py               # Importador del reporte de deuda Excel de QVET
│   │   └── whatsapp.py                  # Renderizado y validación de mensajes CPC
│   │
│   ├── recordatorios/
│   │   ├── clientes_libres.py           # Cargar, guardar, borrar clientes
│   │   ├── convenios_cache.py           # Cargar clientes con convenios
│   │   ├── convenios_generator.py       # Generador de mensages para clientes con convenios
│   │   ├── cpc_service.py               # Puente entre el módulo Cuentas por Cobrar (SQLite) y Recordatorios
│   │   ├── envio.py                     # Construcción de enlaces wa.me
│   │   ├── historial.py                 # Control de envíos realizados y desmarcados
│   │   ├── parser_excel.py              # Detección e importación de Citas, Vacunas y Libres
│   │   ├── plantillas.py                # Listar, obtener y crear plantillas para mensajes libres
│   │   ├── procesar_excel.py            # Procesa los excel cargados
│   │   └── sucursales.py                # Manejo de clínica activa (Baalak / Animalia)
│   │
│   ├── servicios_externos/
│   │   ├── config.py                    # Catálogo de conceptos y tipos de pago
│   │   └── parser.py                    # Parcer de fechas y metodos de pago
│   │
│   ├── permisos_ip.py                   # Evaluación de permisos y middleware por IP
│   ├── rutas_egresos.py                 # Rutas auxiliares de historial SAT
│   ├── rutas_recordatorios.py           # Rutas de datos e historial de recordatorios
│   └── sat_historial.py                 # Snapshots de descargas SAT para reprocesamiento
│
├── egresos/                             # Lógica de negocio de Egresos
│   ├── config_egresos.py                # Configuración de egresos
│   ├── excel_egresos.py                 # Generadores de Excel PUE y PPD      
│   ├── manager.py                       # Gestión de carpetas XML/PDF por sucursal y método
│   └── sat_wrapper.py                   # Integración con descarga masiva SAT (satcfdi)
│
├── ingresos/                            # Lógica de negocio de Ingresos
│   ├── almacen.py                       # Organización de archivos y registros en BD
│   ├── correo_facturas.py               # Cliente IMAP para descarga de adjuntos CFDI
│   ├── correo_utils.py                  # Agrupador de facturas
│   ├── excel_web.py                     # Generador de relación mensual de ingresos
│   ├── lector_facturas.py               # Lector de XML CFDI 4.0
│   └── zip_generador.py                 # Generador de zip
│
├── json/                                # Almacenamiento persistente en JSON (recordatorios / alertas)
│   ├── catalogo_qvet.json               # Catalogo de productos y servicios
│   ├── categorias_manuales.json         # ediciones y anexiones del catalogo de productos y servicios
│   ├── convenios_alertas_vistas.json    # Alertas ocultadas temporalmente por día
│   ├── convenios_config.json            # Datos de clínica, días de alerta y contraseña de desbloqueo
│   ├── costos_servicios_config.json     # Datos de costos servicios
│   ├── cuentas_por_cobrar_config.json   # Reglas de semáforo, institucionales y plantillas CPC
│   ├── egresos_config.json              # Rutas de .cer/.key, RFC y contraseña de e.firma
│   ├── gmail_config.json                # Credenciales IMAP y etiqueta de Gmail
│   ├── ip_permisos.json                 # Control de acceso por IP y módulos permitidos
│   ├── jobs_state.json                  # Seguimiento en vivo de descarga Gmail y SAT
│   ├── proveedores_sucursal.json        # Mapeo RFC -> sucursal para egresos
│   ├── recordatorios_config.json        # Sucursal activa y datos de clínicas
│   ├── inventarios_config.json          # Ventana de recurrencia (días), % stock seguridad y proveedores por marca
│   └── servicios_externos.json          # Conceptos y tipos de pago
│
├── routers/                             # Endpoints HTTP (HTML y JSON API)
│   ├── admin_ips.py                     # Administración de permisos por IP
│   ├── config_gmail.py                  # Configuración de Gmail
│   ├── convenios.py                     # Pagarés, abonos, estados, Excel e impresión
│   ├── corte_semanal.py                 # Captura diaria tipo Excel y cierre semanal
│   ├── costos_servicios.py              # Router para el cálculo y edición de costos operativos de Transporte y Estética
│   ├── cuentas_por_cobrar.py            # Cartera QVET, semáforo, cruce convenios y bitácora
│   ├── egresos.py                       # Módulo Egresos (SAT, e.firma, ZIP, historial)
│   ├── ingresos.py                      # Módulo Ingresos (Gmail, XML, ZIP, Excel, edición)
│   ├── rechazados.py                    # Facturas rechazadas o duplicadas
│   ├── recordatorios.py                 # Citas, vacunas, convenios, libres y plantillas WA
│   ├── servicios_externos.py            # Registro y cierre semanal de servicios externos
│   ├── inventarios.py                   # Endpoints HTML, importación Excel, configuración y API JSON
│   └── uploads.py                       # Visor seguro de PDFs y XMLs almacenados
│
├── sat/
│   ├── conversion.py                    # Convierte los archivos de la e.firma del SAT (.cer y .key)
│   ├── descarga.py                      # Engancha core.sat_historial para guardar todo lo que viene del SAT
│   └── procesar_xml.py                  # Procesa los XML CFDI 4.0 descargados del SAT para Egresos
│
├── scripts/
│   ├── limpiar_facturas.py              # borra de uploads/facturas/ cualquier archivo que no sea<folio>.xml o <folio>.pdf
│   └── reparar_archivos.py              # Reparación de archivos de Ingresos
│
├── shared/                              # Núcleo compartido (cero duplicación)
│   ├── arbol.py                         # Constructor genérico de árboles jerárquicos (Año/Mes/...)
│   ├── archivos.py                      # Validación segura de rutas y limpieza de directorios
│   ├── campos.py                        # Campos del formulario, reglas de auto-cálculo
│   ├── db.py                            # Conexión SQLite, migraciones y esquema completo
│   ├── excel_styles.py                  # Estilos openpyxl unificados
│   ├── fechas.py                        # Calendario en español, semanas ISO y normalización de fechas
│   ├── jobs_convenios.py                # Gestor de tareas asíncronas en segundo plano (Convenios)
│   ├── jobs.py                          # Gestor de tareas asíncronas en segundo plano (Gmail / SAT)
│   ├── json_store.py                    # Lectura y escritura atómica de JSON
│   ├── rutas.py                         # Única fuente de verdad de todas las rutas del proyecto
│   ├── supabase_client.py               # Cliente supabase
│   ├── semanas.py                       # Control unificado de semanas ISO 8601 (abierta/cerrada) en SQLite
│   ├── templates_shared.py              # Instancia única de Jinja2Templates y filtros globales
│   ├── texto.py                         # Normalización de texto y clasificación de sucursales
│   ├── uploads_manager.py               # Gestor de archivos (carga/descarga)
│   └── whatsapp.py                      # Limpieza de teléfonos, plantillas y URLs wa.me
│
├── static/                              # Recursos estáticos servidos localmente
│   ├── style.css                        # Estilos unificados (toolbars, tablas, modales, badges)
│   ├── app.js                           # Librería global VetUI (API, toasts, modales, árboles)
│   ├── favicon.ico                      # Ícono de la aplicación
│   └── vendor/                          # Tabler CSS/JS 1.4.0 y Tabler Icons 3.31.0 locales
│       ├── tabler.min.css
│       ├── tabler.min.js
│       ├── tabler-icons.min.css
│       └── fonts/tabler-icons.woff2
│
├── templates/                           # Vistas Jinja2 estandarizadas
│   ├── components/
│   │   └── ui.html                      # Macros reutilizables (header, boton, menu_mas, modal)
│   ├── admin_ips.html
│   ├── base.html                        # Layout principal con menú lateral
│   ├── catalogo.html
│   ├── convenios_form.html
│   ├── convenios_print.html
│   ├── convenios.html
│   ├── corte_semanal.html
│   ├── costos_servicios.html
│   ├── cuentas_por_cobrar.html
│   ├── egresos_historial.html
│   ├── egresos_rechazados.html
│   ├── egresos.html
│   ├── index.html                       # Pantalla de inicio
│   ├── ingresos.html
│   ├── rechazados_rescatar.html
│   ├── rechazados.html
│   ├── reclasificar.html
│   ├── recordatorios.html
│   ├── inventarios.html                 # Vista con 3 pestañas, toolbar estándar y modal de detalle por doble clic
│   └── servicios_externos.html
│
├── uploads/                             # Almacenamiento local de documentos (ignorado en Git)
│   ├── convenios/
│   ├── corte_semanal/                   # Aqui está la plantilla excel para corte semanal 
│   ├── cpc/
│   ├── egresos/                         # Aqui esta la efirma
│   ├── ingresos/
│   └── recordatorios/
│
├── venv/
│
├── .gitignore
├── Contexto_V1.md                       # Documentación técnica y estándares de diseño
├── main.py                              # Punto de entrada FastAPI, middleware de IP y registro de routers
├── README.md
├── requirements.txt
└── vetsuite.db                          # Base de datos SQLite principal (WAL)

Contexto General del Proyecto: VetSuite Web


1. Descripción y Entorno

• Propósito: Sistema web integral de gestión administrativa, operativa y contable para Clínica Veterinaria Baalak (sucursales Baalak Central y Baalak Prado, ubicadas en San Francisco de Campeche, Campeche, México).
• Arquitectura y Red: Aplicación local privada ejecutándose sobre macOS (/Users/marcos/Applications/vetsuite_web/), servida con FastAPI + Uvicorn (--host 0.0.0.0 --port 8000) mediante LaunchAgent (com.vetsuite.web.plist, recargable con el alias vet-reload y logs en vet-logs).
• Control de Acceso: Restringido por dirección IP privada (core/permisos_ip.py), permitiendo acceso en red local LAN y desde la sucursal remota (Windows en Prado) mediante red privada punto a punto Tailscale (100.x.y.z) sin exponer puertos a internet.

2. Stack Tecnológico

• Backend: Python 3.14 ( venv), FastAPI, Uvicorn, Jinja2.
• Base de Datos Principal: SQLite local (vetsuite.db, inicializada en shared/db.py vía get_conn() y init_db()).
• Generación de Reportes: openpyxl (Excel) y reportlab (PDFs institucionales con membrete y logo en static/Logo.jpg).
• Frontend: HTML5 + Jinja2 ( templates/base.htmly macros en templates/components/ui.html), Tabler CSS/JS + Tabler Icons ( ti ti-*), JavaScript modular ( static/app.js, objeto global window.VetUI).

3. Estructura de Directorios y Fuente Única de Verdad (shared/rutas.py)

• main.py: Punto de entrada, registro de routers y middleware de permisos por IP.
• shared/:
	• rutas.py: Fuente única de verdad para todas las rutas (ROOT, JSON_DIR, UPLOADS_DIR, DB_FILE, INGRESOS_DIR, EGRESOS_DIR, CORTE_SEMANAL_DIR, SERVICIOS_EXTERNOS_DIR, RECORDATORIOS_DIR, CONVENIOS_DIR, CPC_DIR, RH_DIR, RH_DOCS_DIR, RH_CONFIG).
	• db.py: Conexión SQLite y esquema completo (init_db()).
	• fechas.py: Semanas ISO, formatos legibles y rangos operativos.
	• texto.py: Normalización de texto y formato moneda MXN (fmt_monto).
	• excel_styles.py: Estilos uniformes para exportaciones Excel.
	• arbol.py: Construcción de árboles jerárquicos (Año -> Mes -> Semana).
• routers/: Endpoints FastAPI por módulo (ingresos.py, egresos.py, recordatorios.py, corte_semanal.py, servicios_externos.py, convenios.py, cuentas_por_cobrar.py, rh.py, uploads.py, permisos_ip.py).
• core/: Lógica de negocio, parsers de Excel/XML y generadores de PDF por módulo.
• templates/: Vistas Jinja2 heredando de base.html.
• uploads/: Almacenamiento físico organizado por módulo (servido de forma segura vía /uploads/ver/{ruta_relativa}).
• json/: Archivos de configuración JSON por módulo (rh_config.json, configuraciones de convenios, CPC, etc.).

4. Módulos Activos del Sistema

1. Ingresos (/ingresos): Ingesta y consulta de CFDI emitidos (XML/PDF), desglose por sucursal y árbol histórico.
2. Egresos (/egresos): Descarga automática del SAT y carga manual múltiple de XML/PDF, clasificación PUE/PPD y árbol histórico.
3. Corte Semanal (/corte_semanal): Captura diaria por sucursal (Baalak y Prado), cálculo de efectivo cobrado/depositado, egresos, 12 rubros por cobrar, cierre semanal, árbol histórico y descarga simultánea de Excel + PDF con estructura idéntica.
4. Servicios Externos (/servicios_externos): Control semanal de estudios/servicios externos, pagos, liquidaciones y árbol histórico.
5. Convenios (/convenios): Creación, impresión de pagarés/convenios, seguimiento de pagos parciales y Expediente Digital (uploads/convenios/{FOLIO}_{PROPIETARIO}/) con carga múltiple de pagarés firmados e identificaciones.
6. Cuentas por Cobrar (/cuentas_por_cobrar): Importación desde reportes QVET, semáforo de antigüedad, cruce automático con convenios, envío de estados de cuenta por WhatsApp y bitácora de seguimiento.
7. Recordatorios (/recordatorios): Importación de citas, vacunas/seguimiento y listas libres desde QVET, generación de mensajes personalizados para WhatsApp y vista móvil responsiva con cabecera fija (sticky) y tarjetas táctiles.
8. Recursos Humanos ( /rh— 100% SQLite local):
	• Banco de Horas: Control de horas extras acumuladas y canjeadas en formato exacto Xh Ym, corte semanal Jueves a Miércoles (para nómina de viernes) y reporte PDF con desglose y motivos por colaborador.
	• Vacaciones: Cálculo automático de días por antigüedad según la Ley Federal del Trabajo (LFT) cruzado con fecha_ingreso, soporte para saldo inicial y días sueltos, corte semanal Jueves–Miércoles y reporte PDF.
	• Roles de Trabajo: Matriz semanal invertida (Puestos a la izquierda × Fechas arriba × Colaboradores adentro) dividida en Baalak Central, Baalak Prado y tabla opcional de Eventos / Stand Externo, con edición de puestos en json/rh_config.json, alta/edición de colaboradores y reporte PDF.
	• Documentos: Generador de formatos legales con membrete y logo (Actas Administrativas, Llamadas de Atención, Cambios de Horario, Comisiones Temporales, Comunicados, Circulares, Avisos, Memorándums y Lineamientos), guardado de borradores locales en uploads/rh/ y carga del documento escaneado firmado (eliminando automáticamente el borrador sin firmar).

5. Convenciones de Diseño y Código (Strict Rules)

• Consistencia Visual: Todas las vistas usan {{ ui.header(...) }}, barra .vet-toolbar con botones btn-outline-*, pestañas nav-tabs compactas (py-1 px-3 small), tablas .vet-tabla dentro de .vet-tabla-wrap y modales {% call ui.modal(...) %} gestionados con VetUI.abrirModal / VetUI.cerrarModal.
• Interacción: Un clic selecciona o filtra; doble clic sobre una fila o celda abre el modal de edición o detalle.
• Backend & Frontend: Usar VetUI.api(url, opciones, boton) para peticiones fetch con bloqueo anti-doble clic y notificaciones VetUI.toast(msg, tipo). Nunca definir rutas de carpetas fuera de shared/rutas.py.