# -*- coding: utf-8 -*-
"""Conexión SQLite e inicialización idempotente del esquema de VetSuite Web."""
import sqlite3
from shared.rutas import DB_FILE


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def agregar_columna_si_falta(
    conn: sqlite3.Connection, tabla: str, columna: str, definicion: str
) -> None:
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tabla})").fetchall()}
    if columna not in cols:
        conn.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}")


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS ingresos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                folio TEXT,
                folio_fiscal TEXT,
                cliente TEXT,
                rfc TEXT,
                total REAL NOT NULL DEFAULT 0,
                sucursal TEXT,
                notas TEXT,
                datos_json TEXT
            );

            CREATE TABLE IF NOT EXISTS egresos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                folio TEXT,
                uuid TEXT,
                proveedor TEXT,
                rfc TEXT,
                total REAL NOT NULL DEFAULT 0,
                sucursal TEXT,
                metodo_pago TEXT,
                forma_pago TEXT,
                notas TEXT,
                serie TEXT
            );

            CREATE TABLE IF NOT EXISTS recordatorios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                hora TEXT,
                cliente TEXT,
                mascota TEXT,
                telefono TEXT,
                tipo TEXT,
                mensaje TEXT,
                enviado INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS plantillas_libres (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                cuerpo TEXT NOT NULL,
                activa INTEGER NOT NULL DEFAULT 1,
                creada_en TEXT DEFAULT CURRENT_TIMESTAMP,
                actualizada_en TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS cortes_diarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                sucursal TEXT NOT NULL,
                efectivo_depositado TEXT DEFAULT '',
                efectivo_cobrado    TEXT DEFAULT '',
                tarjeta_debito      TEXT DEFAULT '',
                tarjeta_credito     TEXT DEFAULT '',
                transferencia       TEXT DEFAULT '',
                nomina_efectivo     TEXT DEFAULT '',
                gasolina            TEXT DEFAULT '',
                hemograma           TEXT DEFAULT '',
                patologia           TEXT DEFAULT '',
                varios              TEXT DEFAULT '',
                servicios           TEXT DEFAULT '',
                capacitacion        TEXT DEFAULT '',
                por_cobrar_json     TEXT DEFAULT '{}',
                obs_celdas_json     TEXT DEFAULT '{}',
                observaciones       TEXT DEFAULT '',
                creado_en           TEXT DEFAULT CURRENT_TIMESTAMP,
                actualizado_en      TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(fecha, sucursal)
            );

            CREATE TABLE IF NOT EXISTS cortes_semanas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                anio INTEGER NOT NULL,
                semana INTEGER NOT NULL,
                desde TEXT NOT NULL,
                hasta TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'abierta',
                excel_path TEXT,
                cerrado_en TEXT,
                UNIQUE(anio, semana)
            );
        
            CREATE TABLE IF NOT EXISTS servicios_semanas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                anio INTEGER NOT NULL,
                semana INTEGER NOT NULL,
                desde TEXT NOT NULL,
                hasta TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'abierta',
                cerrado_en TEXT,
                total_pendiente REAL NOT NULL DEFAULT 0,
                total_pagado REAL NOT NULL DEFAULT 0,
                n_registros INTEGER NOT NULL DEFAULT 0,
                UNIQUE(anio, semana)
            );
        
            CREATE INDEX IF NOT EXISTS idx_serv_sem_estado ON servicios_semanas(estado);

            CREATE TABLE IF NOT EXISTS servicios_externos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                concepto TEXT NOT NULL DEFAULT '',
                fecha TEXT NOT NULL,
                cliente TEXT NOT NULL,
                mascota TEXT DEFAULT '',
                recuperacion TEXT DEFAULT '',
                fecha_entrega TEXT DEFAULT '',
                total REAL NOT NULL DEFAULT 0,
                fecha_pago TEXT DEFAULT '',
                tipo_pago TEXT DEFAULT '',
                notas TEXT DEFAULT '',
                creado_en TEXT DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP
            );
        
            CREATE INDEX IF NOT EXISTS idx_serv_ext_fecha ON servicios_externos(fecha);
            CREATE INDEX IF NOT EXISTS idx_serv_ext_pago ON servicios_externos(fecha_pago);
            CREATE INDEX IF NOT EXISTS idx_serv_ext_concepto ON servicios_externos(concepto);

            CREATE TABLE IF NOT EXISTS convenios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                folio TEXT UNIQUE,
                fecha TEXT NOT NULL,
                propietario TEXT NOT NULL,
                telefono TEXT DEFAULT '',
                direccion TEXT DEFAULT '',
                mascota TEXT DEFAULT '',
                nhc TEXT DEFAULT '',
                monto_total REAL NOT NULL DEFAULT 0,
                monto_letra TEXT DEFAULT '',
                fecha_vencimiento TEXT DEFAULT '',
                lugar_pago TEXT DEFAULT 'recepcion',
                cuenta_bancaria TEXT DEFAULT '',
                ingreso_id INTEGER,
                albaran TEXT DEFAULT '',
                factura_numero TEXT DEFAULT '',
                factura_uuid TEXT DEFAULT '',
                pagado_con_tarjeta INTEGER DEFAULT 0,
                estado TEXT NOT NULL DEFAULT 'borrador',
                notas TEXT DEFAULT '',
                otorga TEXT DEFAULT '',
                autoriza TEXT DEFAULT '',
                id_cliente TEXT DEFAULT '',
                creado_en TEXT DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS convenios_pagos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                convenio_id INTEGER NOT NULL,
                numero INTEGER NOT NULL,
                fecha TEXT NOT NULL,
                importe REAL NOT NULL DEFAULT 0,
                efectuado INTEGER NOT NULL DEFAULT 0,
                fecha_pago TEXT DEFAULT '',
                albaran TEXT DEFAULT '',
                factura_numero TEXT DEFAULT '',
                factura_uuid TEXT DEFAULT '',
                tipo_pago TEXT DEFAULT '',
                pagado_con_tarjeta INTEGER DEFAULT 0,
                FOREIGN KEY (convenio_id) REFERENCES convenios(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS cpc_clientes (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                idcliente_qvet    TEXT NOT NULL UNIQUE,
                nombre            TEXT NOT NULL,
                telefono          TEXT DEFAULT '',
                telefono_origen   TEXT DEFAULT '',
                email             TEXT DEFAULT '',
                email_origen      TEXT DEFAULT '',
                rfc               TEXT DEFAULT '',
                sucursal          TEXT DEFAULT '',
                es_institucional  INTEGER NOT NULL DEFAULT 0,
                es_convenio       INTEGER NOT NULL DEFAULT 0,
                convenio_folio    TEXT DEFAULT '',
                monto_total       REAL NOT NULL DEFAULT 0,
                monto_cobrado     REAL NOT NULL DEFAULT 0,
                saldo             REAL NOT NULL DEFAULT 0,
                n_albaranes       INTEGER NOT NULL DEFAULT 0,
                fecha_mas_antigua TEXT DEFAULT '',
                dias_antiguedad   INTEGER NOT NULL DEFAULT 0,
                semaforo          TEXT NOT NULL DEFAULT 'verde',
                estado            TEXT NOT NULL DEFAULT 'pendiente',
                prioridad         TEXT NOT NULL DEFAULT 'normal',
                ultimo_contacto   TEXT DEFAULT '',
                proximo_contacto  TEXT DEFAULT '',
                notas_internas    TEXT DEFAULT '',
                importado_en      TEXT DEFAULT CURRENT_TIMESTAMP,
                actualizado_en    TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS cpc_albaranes (
                id                    INTEGER PRIMARY KEY AUTOINCREMENT,
                cpc_cliente_id        INTEGER NOT NULL,
                codigo_albaran        TEXT NOT NULL UNIQUE,
                num_albaran           TEXT DEFAULT '',
                idmascota_qvet        TEXT DEFAULT '',
                paciente              TEXT DEFAULT '',
                nhc                   TEXT DEFAULT '',
                fecha_albaran         TEXT NOT NULL,
                fecha_factura         TEXT DEFAULT '',
                numero_factura        TEXT DEFAULT '',
                observaciones_factura TEXT DEFAULT '',
                total_importe         REAL NOT NULL DEFAULT 0,
                cobrado_linea         REAL NOT NULL DEFAULT 0,
                a_cuenta              REAL NOT NULL DEFAULT 0,
                vales                 INTEGER NOT NULL DEFAULT 0,
                deuda                 REAL NOT NULL DEFAULT 0,
                importado_en          TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (cpc_cliente_id) REFERENCES cpc_clientes(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS cpc_bitacora (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                cpc_cliente_id  INTEGER NOT NULL,
                fecha           TEXT NOT NULL,
                hora            TEXT DEFAULT '',
                tipo_contacto   TEXT NOT NULL DEFAULT 'llamada',
                resultado       TEXT NOT NULL DEFAULT '',
                promesa_fecha   TEXT DEFAULT '',
                promesa_monto   REAL DEFAULT 0,
                observaciones   TEXT DEFAULT '',
                adjunto         TEXT DEFAULT '',
                usuario         TEXT DEFAULT '',
                creado_en       TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (cpc_cliente_id) REFERENCES cpc_clientes(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS cpc_importaciones (
                id                     INTEGER PRIMARY KEY AUTOINCREMENT,
                archivo                TEXT NOT NULL,
                fecha                  TEXT NOT NULL,
                filas_leidas           INTEGER NOT NULL DEFAULT 0,
                clientes_nuevos        INTEGER NOT NULL DEFAULT 0,
                clientes_actualizados  INTEGER NOT NULL DEFAULT 0,
                albaranes_nuevos       INTEGER NOT NULL DEFAULT 0,
                albaranes_actualizados INTEGER NOT NULL DEFAULT 0,
                clientes_desaparecidos INTEGER NOT NULL DEFAULT 0,
                omitidos               INTEGER NOT NULL DEFAULT 0,
                notas                  TEXT DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_cpc_clientes_idqvet ON cpc_clientes(idcliente_qvet);
            CREATE INDEX IF NOT EXISTS idx_cpc_clientes_estado ON cpc_clientes(estado);
            CREATE INDEX IF NOT EXISTS idx_cpc_clientes_semaforo ON cpc_clientes(semaforo);
            CREATE INDEX IF NOT EXISTS idx_cpc_albaranes_cliente ON cpc_albaranes(cpc_cliente_id);
            CREATE INDEX IF NOT EXISTS idx_cpc_bitacora_cliente ON cpc_bitacora(cpc_cliente_id);

            CREATE TABLE IF NOT EXISTS rh_empleados (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                numero_empleado TEXT NOT NULL DEFAULT '',
                nombre_completo TEXT NOT NULL,
                puesto TEXT NOT NULL DEFAULT '',
                area TEXT NOT NULL DEFAULT '',
                fecha_ingreso TEXT NOT NULL DEFAULT '',
                estatus TEXT NOT NULL DEFAULT 'ACTIVO',
                creado_en TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS rh_banco_horas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                empleado_id INTEGER NOT NULL,
                fecha TEXT NOT NULL,
                tipo TEXT NOT NULL,
                horas REAL NOT NULL DEFAULT 0,
                motivo TEXT NOT NULL DEFAULT '',
                creado_en TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (empleado_id) REFERENCES rh_empleados(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS rh_documentos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                empleado_id INTEGER,
                tipo_documento TEXT NOT NULL,
                fecha_emision TEXT NOT NULL,
                motivo_resumen TEXT NOT NULL DEFAULT '',
                ruta_local TEXT NOT NULL DEFAULT '',
                url_archivo TEXT NOT NULL DEFAULT '',
                firmado INTEGER NOT NULL DEFAULT 0,
                creado_en TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (empleado_id) REFERENCES rh_empleados(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS rh_roles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                empleado_id INTEGER NOT NULL,
                fecha TEXT NOT NULL,
                turno TEXT NOT NULL DEFAULT '',
                es_festivo INTEGER NOT NULL DEFAULT 0,
                UNIQUE(empleado_id, fecha),
                FOREIGN KEY (empleado_id) REFERENCES rh_empleados(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS rh_vacaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                empleado_id INTEGER NOT NULL,
                fecha_inicio TEXT NOT NULL,
                fecha_fin TEXT NOT NULL,
                dias REAL NOT NULL DEFAULT 1,
                tipo TEXT NOT NULL DEFAULT 'Vacaciones Tomadas',
                notas TEXT NOT NULL DEFAULT '',
                creado_en TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (empleado_id) REFERENCES rh_empleados(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS fp_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                presupuesto_semanal REAL NOT NULL DEFAULT 2205.0,
                bono_mensual REAL NOT NULL DEFAULT 1500.0,
                semana_bono INTEGER NOT NULL DEFAULT 1
            );
            INSERT OR IGNORE INTO fp_config (id, presupuesto_semanal, bono_mensual, semana_bono)
            VALUES (1, 2205.0, 1500.0, 1);

            CREATE TABLE IF NOT EXISTS fp_cuentas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                categoria TEXT NOT NULL, -- 'tarjeta', 'pago_unico', 'prestamo', 'convenio'
                saldo_inicial REAL NOT NULL DEFAULT 0,
                saldo_pendiente REAL NOT NULL DEFAULT 0,
                cuota_referencia REAL NOT NULL DEFAULT 0, -- Pago mínimo (TC) o monto de cada pago
                frecuencia TEXT DEFAULT 'semanal', -- 'semanal', 'quincenal', 'mensual', 'unico'
                num_pagos INTEGER NOT NULL DEFAULT 1,
                dia_corte INTEGER,
                dia_vencimiento INTEGER,
                fecha_primer_pago TEXT,
                estado TEXT NOT NULL DEFAULT 'activa', -- 'activa', 'congelada', 'liquidada'
                notas TEXT DEFAULT '',
                creado_en TEXT DEFAULT (datetime('now', 'localtime'))
            );

            CREATE TABLE IF NOT EXISTS fp_cuotas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cuenta_id INTEGER NOT NULL,
                num_pago INTEGER NOT NULL DEFAULT 1,
                fecha_vencimiento TEXT NOT NULL,     -- Fecha real en que vence el pago
                fecha_apartado TEXT NOT NULL,        -- Viernes en que debes apartar este monto
                monto REAL NOT NULL DEFAULT 0,       -- Monto apartado ese viernes
                pagado INTEGER NOT NULL DEFAULT 0,
                fecha_pago TEXT,
                FOREIGN KEY (cuenta_id) REFERENCES fp_cuentas(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_fp_cuotas_apartado ON fp_cuotas(fecha_apartado);

            CREATE TABLE IF NOT EXISTS inv_ventas_crudas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                id_linea_albaran TEXT UNIQUE NOT NULL,
                fecha TEXT NOT NULL,
                sucursal TEXT NOT NULL,
                id_propietario TEXT DEFAULT '',
                cliente TEXT NOT NULL,
                telefono TEXT DEFAULT '',
                mascota TEXT DEFAULT '',
                cod_articulo TEXT DEFAULT '',
                producto TEXT NOT NULL,
                seccion TEXT DEFAULT '',
                familia TEXT DEFAULT '',
                subfamilia TEXT DEFAULT '',
                cantidad REAL NOT NULL DEFAULT 1,
                costo_unitario REAL NOT NULL DEFAULT 0,
                total_importe REAL NOT NULL DEFAULT 0,
                importado_en TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_inv_cliente_prod
                ON inv_ventas_crudas(cliente, producto, fecha);
            CREATE INDEX IF NOT EXISTS idx_inv_cliente_marca
                ON inv_ventas_crudas(cliente, familia, subfamilia, fecha);
            CREATE INDEX IF NOT EXISTS idx_inv_prod_sucursal
                ON inv_ventas_crudas(producto, sucursal, fecha);

            CREATE TABLE IF NOT EXISTS inv_conteo_sesiones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                sucursal TEXT NOT NULL,
                archivo_original TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'abierta',
                creado_en TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS inv_conteo_lineas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sesion_id INTEGER NOT NULL,
                fila_excel INTEGER NOT NULL,
                codigo TEXT NOT NULL,
                codigo_barras TEXT DEFAULT '',
                descripcion TEXT NOT NULL,
                factor_conversion REAL DEFAULT 1,
                unidad_venta TEXT DEFAULT '',
                unidad_compra TEXT DEFAULT '',
                tipo_control TEXT DEFAULT '',
                lote TEXT DEFAULT '',
                caducidad TEXT DEFAULT '',
                stock_inicial REAL DEFAULT 0,
                cantidad_inventario REAL DEFAULT 0,
                contado INTEGER DEFAULT 0,
                observaciones TEXT DEFAULT '',
                FOREIGN KEY (sesion_id) REFERENCES inv_conteo_sesiones(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_conteo_sesion_cb ON inv_conteo_lineas(sesion_id, codigo_barras);
            CREATE INDEX IF NOT EXISTS idx_conteo_sesion_cod ON inv_conteo_lineas(sesion_id, codigo);

        """)

        cols_emp = [r["name"] for r in conn.execute("PRAGMA table_info(rh_empleados)").fetchall()]
        if "nombre_corto" not in cols_emp:
            conn.execute("ALTER TABLE rh_empleados ADD COLUMN nombre_corto TEXT NOT NULL DEFAULT ''")

        migraciones = [
            ("ingresos", "datos_json", "TEXT"),
            ("egresos", "serie", "TEXT"),
            ("cortes_diarios", "obs_celdas_json", "TEXT DEFAULT '{}'"),
            ("convenios", "otorga", "TEXT DEFAULT ''"),
            ("convenios", "autoriza", "TEXT DEFAULT ''"),
            ("convenios", "id_cliente", "TEXT DEFAULT ''"),
            ("convenios_pagos", "albaran", "TEXT DEFAULT ''"),
            ("convenios_pagos", "factura_numero", "TEXT DEFAULT ''"),
            ("convenios_pagos", "factura_uuid", "TEXT DEFAULT ''"),
            ("convenios_pagos", "tipo_pago", "TEXT DEFAULT ''"),
            ("convenios_pagos", "pagado_con_tarjeta", "INTEGER DEFAULT 0"),
            ("cpc_clientes", "sucursal", "TEXT DEFAULT ''"),
            ("cpc_clientes", "telefono_origen", "TEXT DEFAULT ''"),
            ("cpc_clientes", "email_origen", "TEXT DEFAULT ''"),
            ("cpc_albaranes", "num_albaran", "TEXT DEFAULT ''"),
            ("cpc_albaranes", "nhc", "TEXT DEFAULT ''"),
            ("cpc_albaranes", "numero_factura", "TEXT DEFAULT ''"),
            ("cpc_albaranes", "observaciones_factura", "TEXT DEFAULT ''"),
            ("cpc_clientes", "es_colaborador", "INTEGER NOT NULL DEFAULT 0"),
            ("cpc_albaranes", "sucursal", "TEXT DEFAULT ''"),
            ("servicios_externos", "cliente_fecha_pago", "TEXT DEFAULT ''"),
            ("servicios_externos", "cliente_monto_pago", "REAL DEFAULT 0"),
            ("servicios_externos", "cliente_tipo_pago", "TEXT DEFAULT ''"),
            ("servicios_externos", "remision", "TEXT DEFAULT ''"),
            ("servicios_externos", "factura", "TEXT DEFAULT ''"),
            ("servicios_externos", "medico_responsable", "TEXT DEFAULT ''"),
        ]

        for tabla, col, defn in migraciones:
            agregar_columna_si_falta(conn, tabla, col, defn)

        conn.execute(
            "UPDATE cpc_clientes SET sucursal = 'baalak' WHERE sucursal IS NULL OR TRIM(sucursal) = ''"
        )

        conn.execute(
            """UPDATE cpc_albaranes
               SET sucursal = COALESCE(
                   NULLIF((SELECT c.sucursal FROM cpc_clientes c WHERE c.id = cpc_albaranes.cpc_cliente_id), ''),
                   'baalak'
               )
               WHERE sucursal IS NULL OR TRIM(sucursal) = ''"""
        )

        conn.commit()
    finally:
        conn.close()


def borrar_todos_ingresos() -> int:
    conn = get_conn()
    try:
        count = conn.execute("SELECT COUNT(*) FROM ingresos").fetchone()[0]
        conn.execute("DELETE FROM ingresos")
        conn.commit()
        return count
    finally:
        conn.close()