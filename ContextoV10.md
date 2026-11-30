shared/
├── __init__.py
├── rutas.py             # Única fuente de verdad de rutas y carpetas
├── json_store.py        # Lectura/escritura atómica thread-safe para todos los JSON
├── texto.py             # Normalización única (acentos, mayúsculas, espacios)
├── fechas.py            # Meses, formatos ISO/DD-MM-YYYY, fechas en español y semanas ISO
├── whatsapp.py          # Normalización +52, placeholders y URLs wa.me unificadas
├── arbol.py             # Constructor genérico para todos los reportes jerárquicos
├── excel_styles.py      # Estilos, formatos y helpers compartidos de openpyxl
├── archivos.py          # Gestión unificada de uploads (reemplaza uploads_manager y egresos/manager)
├── db.py                # Esquema SQLite limpio con migraciones idempotentes
└── templates_shared.py  # Instancia Jinja2 con globales y filtros de formato