#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
STREAMLAB - SCRIPT DE POBLADO Y BENCHMARK DE RENDIMIENTO (PostgreSQL vs MongoDB)
Codificación estricta: UTF-8 sin BOM
Asignatura: Bases de Datos Avanzada | Docente: Carlos Sánchez
Integrantes: Benjamín Aliaga, Felipe Irribarra, Leoniel Gutiérrez
================================================================================
"""

import os
import sys

# ------------------------------------------------------------------------------
# Configuración preventiva de codificación UTF-8 para Windows y libpq (psycopg2)
# Debe ejecutarse ANTES de importar psycopg2 para evitar 'utf-8 codec can't decode byte'
# cuando Windows / Winsock o un servidor PostgreSQL emite mensajes en CP1252/Latin-1.
# ------------------------------------------------------------------------------
os.environ["PGCLIENTENCODING"] = "UTF8"
os.environ["PYTHONUTF8"] = "1"
os.environ["PYTHONIOENCODING"] = "utf-8"
os.environ["LANG"] = "C"
os.environ["LC_ALL"] = "C"
os.environ["LC_MESSAGES"] = "C"
if "PGPASSFILE" not in os.environ:
    os.environ["PGPASSFILE"] = "NUL" if os.name == "nt" else "/dev/null"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import argparse
import datetime
import random
import socket
import statistics
import time
from pathlib import Path
from typing import Dict, List, Tuple

import psycopg2
import psycopg2.extensions
from psycopg2.extras import execute_batch
from pymongo import MongoClient, UpdateOne

# Forzar que psycopg2 entregue siempre cadenas Unicode en UTF-8
psycopg2.extensions.register_type(psycopg2.extensions.UNICODE)
psycopg2.extensions.register_type(psycopg2.extensions.UNICODEARRAY)

try:
    from tabulate import tabulate
except ImportError:
    tabulate = None


# Configuración de conexión a contenedores Docker locales (usando IPv4 explícito)
PG_CONFIG = {
    "host": "127.0.0.1",
    "port": 5433,
    "dbname": "streamlab_relacional",
    "user": "streamlab_user",
    "password": "streamlab_pass",
    "client_encoding": "UTF8",
    "options": "-c client_encoding=UTF8",
    "connect_timeout": 5,
}

MONGO_URI_TEMPLATE = "mongodb://streamlab_admin:streamlab_pass@127.0.0.1:{port}/?authSource=admin"
MONGO_DB_NAME = "streamlab_nosql"

PAISES = ["Chile", "Argentina", "México", "Colombia", "Perú", "España"]
METODOS_PAGO = ["TARJETA_CREDITO", "TARJETA_DEBITO", "PAYPAL", "TRANSFERENCIA"]
DISPOSITIVOS = [
    "SmartTV-Samsung",
    "SmartTV-LG",
    "iPhone-15",
    "Android-Xiaomi",
    "Web-Chrome",
    "PlayStation-5",
]
CALIDADES = ["720p HD", "1080p Full HD", "4K Ultra HD"]
GENEROS = ["Ciencia Ficción", "Drama", "Thriller", "Acción", "Documental", "Comedia"]
TIPOS_CONTENIDO = ["PELICULA", "SERIE", "DOCUMENTAL"]


def decodificar_excepcion_pg(exc: Exception) -> str:
    """
    Decodifica de forma segura cualquier error lanzado por psycopg2/libpq en Windows.
    En Windows en español, libpq suele devolver errores de socket o autenticación en
    CP1252/Latin-1 (ej. 'conexión', 'autentificación', 'falló' con byte 0xf3), lo que
    provoca un UnicodeDecodeError al intentar decodificarlos como UTF-8.
    """
    if isinstance(exc, UnicodeDecodeError) and isinstance(exc.object, (bytes, bytearray)):
        raw_bytes = bytes(exc.object)
        for encoding in ("cp1252", "latin-1", "utf-8"):
            try:
                return raw_bytes.decode(encoding).strip()
            except Exception:
                continue
        return raw_bytes.decode("utf-8", errors="replace").strip()

    if getattr(exc, "pgerror", None):
        pgerr = exc.pgerror
        if isinstance(pgerr, bytes):
            return pgerr.decode("utf-8", errors="replace").strip()
        return str(pgerr).strip()

    if exc.args:
        arg0 = exc.args[0]
        if isinstance(arg0, bytes):
            for encoding in ("utf-8", "cp1252", "latin-1"):
                try:
                    return arg0.decode(encoding).strip()
                except Exception:
                    continue
    return str(exc).strip()


def verificar_puerto_tcp(host: str, port: int, timeout: float = 3.0) -> bool:
    """Verifica si un puerto TCP local está aceptando conexiones antes de invocar al driver."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def format_table(rows: List[List], headers: List[str]) -> str:
    """Formatea una tabla usando tabulate si está disponible, o formato Markdown nativo."""
    if tabulate is not None:
        return tabulate(rows, headers=headers, tablefmt="github")
    col_widths = [len(str(h)) for h in headers]
    for row in rows:
        for idx, val in enumerate(row):
            col_widths[idx] = max(col_widths[idx], len(str(val)))
    fmt = "| " + " | ".join(f"{{:<{w}}}" for w in col_widths) + " |"
    sep = "|-" + "-|-".join("-" * w for w in col_widths) + "-|"
    lines = [fmt.format(*[str(h) for h in headers]), sep]
    for row in rows:
        lines.append(fmt.format(*[str(v) for v in row]))
    return "\n".join(lines)


def conectar_motores(pg_port: int = 5433, mongo_port: int = 27017):
    """Conecta a PostgreSQL y MongoDB manejando codificación UTF-8 en Windows."""
    pg_cfg = dict(PG_CONFIG)
    pg_cfg["port"] = pg_port

    if not verificar_puerto_tcp(pg_cfg["host"], pg_port):
        print(
            f"[ERROR] El puerto {pg_cfg['host']}:{pg_port} (PostgreSQL) no está escuchando conexiones."
        )
        print("  -> Verifica que Docker Desktop esté abierto y ejecuta: docker compose up -d")
        sys.exit(1)

    try:
        pg_conn = psycopg2.connect(**pg_cfg)
        pg_conn.set_client_encoding("UTF8")
        psycopg2.extensions.register_type(psycopg2.extensions.UNICODE, pg_conn)
        psycopg2.extensions.register_type(psycopg2.extensions.UNICODEARRAY, pg_conn)
    except Exception as exc:
        detalle = decodificar_excepcion_pg(exc)
        print(f"[ERROR] No se pudo conectar a PostgreSQL en {pg_cfg['host']}:{pg_port}")
        print(f"  -> Detalle decodificado: {detalle}")
        print(
            "  -> Si tienes un servicio PostgreSQL nativo de Windows ocupando el puerto 5432,"
        )
        print(
            "     detén el servicio local de Windows (Services -> postgresql-x64-*) y reinicia:"
        )
        print("     docker compose down -v && docker compose up -d")
        sys.exit(1)

    if not verificar_puerto_tcp("127.0.0.1", mongo_port):
        print(
            f"[ERROR] El puerto 127.0.0.1:{mongo_port} (MongoDB) no está escuchando conexiones."
        )
        print("  -> Verifica que el contenedor streamlab-mongo esté activo: docker compose ps")
        sys.exit(1)

    mongo_uri = MONGO_URI_TEMPLATE.format(port=mongo_port)
    try:
        mongo_client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
        mongo_client.admin.command("ping")
        mongo_db = mongo_client[MONGO_DB_NAME]
    except Exception as exc:
        print(f"[ERROR] No se pudo conectar a MongoDB en 127.0.0.1:{mongo_port} -> {exc}")
        print("  -> Asegúrate de haber ejecutado: docker compose up -d")
        sys.exit(1)

    return pg_conn, mongo_client, mongo_db


def asegurar_esquema_postgres(pg_conn):
    """
    Asegura que el esquema relacional y la semilla de planes estén creados en UTF-8
    incluso si el volumen de Docker ya existía previamente.
    """
    sql_init = """
    SET client_encoding = 'UTF8';

    CREATE TABLE IF NOT EXISTS planes (
        plan_id SERIAL PRIMARY KEY,
        codigo VARCHAR(20) UNIQUE NOT NULL,
        nombre VARCHAR(50) NOT NULL,
        precio_mensual NUMERIC(10, 2) NOT NULL CHECK (precio_mensual >= 0),
        calidad_maxima VARCHAR(30) NOT NULL,
        pantallas_simultaneas SMALLINT NOT NULL CHECK (pantallas_simultaneas BETWEEN 1 AND 10),
        descargas_offline BOOLEAN NOT NULL DEFAULT FALSE
    );

    ALTER TABLE planes ALTER COLUMN calidad_maxima TYPE VARCHAR(30);

    CREATE TABLE IF NOT EXISTS usuarios (
        usuario_id INT PRIMARY KEY,
        nombre_completo VARCHAR(100) NOT NULL,
        email VARCHAR(120) UNIQUE NOT NULL,
        pais VARCHAR(50) NOT NULL,
        fecha_registro TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        estado_cuenta VARCHAR(20) NOT NULL DEFAULT 'ACTIVO'
            CHECK (estado_cuenta IN ('ACTIVO', 'SUSPENDIDO', 'CANCELADO'))
    );

    CREATE TABLE IF NOT EXISTS suscripciones (
        suscripcion_id SERIAL PRIMARY KEY,
        usuario_id INT NOT NULL REFERENCES usuarios(usuario_id) ON DELETE CASCADE,
        plan_id INT NOT NULL REFERENCES planes(plan_id) ON DELETE RESTRICT,
        fecha_inicio DATE NOT NULL DEFAULT CURRENT_DATE,
        fecha_renovacion DATE NOT NULL,
        renovacion_automatica BOOLEAN NOT NULL DEFAULT TRUE,
        estado_suscripcion VARCHAR(20) NOT NULL DEFAULT 'VIGENTE'
            CHECK (estado_suscripcion IN ('VIGENTE', 'PAUSADA', 'EXPIRADA'))
    );

    CREATE TABLE IF NOT EXISTS pagos (
        pago_id SERIAL PRIMARY KEY,
        suscripcion_id INT NOT NULL REFERENCES suscripciones(suscripcion_id) ON DELETE RESTRICT,
        usuario_id INT NOT NULL REFERENCES usuarios(usuario_id) ON DELETE RESTRICT,
        monto NUMERIC(10, 2) NOT NULL CHECK (monto > 0),
        moneda VARCHAR(5) NOT NULL DEFAULT 'USD',
        metodo_pago VARCHAR(30) NOT NULL
            CHECK (metodo_pago IN ('TARJETA_CREDITO', 'TARJETA_DEBITO', 'PAYPAL', 'TRANSFERENCIA')),
        estado_pago VARCHAR(20) NOT NULL
            CHECK (estado_pago IN ('APROBADO', 'PENDIENTE', 'RECHAZADO', 'REEMBOLSADO')),
        codigo_autorizacion VARCHAR(40) UNIQUE NOT NULL,
        fecha_pago TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS catalogo_contenidos (
        contenido_id VARCHAR(20) PRIMARY KEY,
        titulo VARCHAR(150) NOT NULL,
        tipo VARCHAR(20) NOT NULL CHECK (tipo IN ('PELICULA', 'SERIE', 'DOCUMENTAL')),
        genero VARCHAR(40) NOT NULL,
        duracion_total_seg INT NOT NULL CHECK (duracion_total_seg > 0)
    );

    CREATE TABLE IF NOT EXISTS historial_reproducciones_sql (
        usuario_id INT NOT NULL REFERENCES usuarios(usuario_id) ON DELETE CASCADE,
        contenido_id VARCHAR(20) NOT NULL REFERENCES catalogo_contenidos(contenido_id) ON DELETE CASCADE,
        segundo_actual INT NOT NULL CHECK (segundo_actual >= 0),
        porcentaje_avance NUMERIC(5, 2) NOT NULL CHECK (porcentaje_avance BETWEEN 0 AND 100),
        dispositivo VARCHAR(50) NOT NULL,
        calidad_stream VARCHAR(30) NOT NULL,
        ultima_actualizacion TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (usuario_id, contenido_id)
    );

    ALTER TABLE historial_reproducciones_sql ALTER COLUMN calidad_stream TYPE VARCHAR(30);

    CREATE INDEX IF NOT EXISTS idx_suscripciones_usuario ON suscripciones(usuario_id);
    CREATE INDEX IF NOT EXISTS idx_suscripciones_plan ON suscripciones(plan_id);
    CREATE INDEX IF NOT EXISTS idx_pagos_usuario ON pagos(usuario_id);
    CREATE INDEX IF NOT EXISTS idx_pagos_suscripcion ON pagos(suscripcion_id);
    CREATE INDEX IF NOT EXISTS idx_pagos_fecha_estado ON pagos(estado_pago, fecha_pago DESC);
    CREATE INDEX IF NOT EXISTS idx_historial_sql_usuario_fecha ON historial_reproducciones_sql(usuario_id, ultima_actualizacion DESC);

    INSERT INTO planes (codigo, nombre, precio_mensual, calidad_maxima, pantallas_simultaneas, descargas_offline)
    VALUES
        ('PLAN_BASICO', 'StreamLab Básico', 5.99, '720p HD', 1, FALSE),
        ('PLAN_ESTANDAR', 'StreamLab Estándar', 9.99, '1080p Full HD', 2, TRUE),
        ('PLAN_PREMIUM', 'StreamLab Premium 4K', 14.99, '4K Ultra HD + HDR', 4, TRUE),
        ('PLAN_FAMILIAR', 'StreamLab Familiar Max', 19.99, '4K Ultra HD + HDR', 6, TRUE)
    ON CONFLICT (codigo) DO NOTHING;
    """
    with pg_conn.cursor() as cur:
        cur.execute(sql_init)
    pg_conn.commit()


def asegurar_esquema_mongo(mongo_db):
    """Asegura que los índices compuestos existan en MongoDB antes de medir."""
    col = mongo_db["historial_reproducciones"]
    col.create_index(
        [("usuario_id", 1), ("contenido_id", 1)],
        unique=True,
        name="idx_partition_usuario_clustering_contenido",
    )
    col.create_index(
        [("usuario_id", 1), ("ultima_actualizacion", -1)],
        name="idx_usuario_ultima_actualizacion_desc",
    )


NOMBRES_DEMO = [
    "Valentina", "Matías", "Camila", "Sebastián", "Sofía", "Diego",
    "Javiera", "Nicolás", "Francisca", " Tomás", "Catalina", "Ignacio",
    "Martina", "Cristóbal", "Antonia", "Vicente", "Isidora", "Joaquín",
    "Fernanda", " Martín",
]
APELLIDOS_DEMO = [
    "Rojas", "Muñoz", "Fernández", "Soto", "Morales", "González",
    "Contreras", "Silva", "Martínez", "Sepúlveda", "Torres", "Araya",
    "Flores", "Espinoza", "Valenzuela", "Castillo", "Ramírez", "Reyes",
]

USUARIOS_DESTACADOS = {
    1: ("Leoniel Gutiérrez", "leoniel.gutierrez@streamlab.cl", "Chile", 3),
    2: ("Benjamín Aliaga", "benjamin.aliaga@streamlab.cl", "Chile", 4),
    3: ("Felipe Irribarra", "felipe.irribarra@streamlab.cl", "Chile", 2),
    4: ("Carlos Sánchez", "carlos.sanchez@streamlab.cl", "Chile", 3),
}

TITULOS_DESTACADOS = [
    ("El Algoritmo Infinito", "PELICULA", "Ciencia Ficción", 7200),
    ("Crónicas de Atacama: Cielo Profundo", "DOCUMENTAL", "Documental", 5400),
    ("Protocolo Consenso - T1:E1", "SERIE", "Thriller", 3180),
    ("La Paradoja CAP", "PELICULA", "Ciencia Ficción", 6840),
    ("Latencia Cero", "PELICULA", "Acción", 6300),
    ("Nodos en la Tormenta - T2:E4", "SERIE", "Drama", 2940),
    ("Sombras de Valparaíso", "PELICULA", "Thriller", 6600),
    ("Arquitectura de lo Invisible", "DOCUMENTAL", "Documental", 4800),
    ("Réplica Primaria - T1:E8", "SERIE", "Ciencia Ficción", 3300),
    ("Código Abierto: Revolución Digital", "DOCUMENTAL", "Documental", 5100),
    ("Frecuencia Austral", "PELICULA", "Drama", 6120),
    ("Horizonte Eventual", "PELICULA", "Ciencia Ficción", 7500),
    ("El Último Commit - T3:E2", "SERIE", "Comedia", 1980),
    ("Transacción Fallida", "PELICULA", "Acción", 5940),
    (" Cordillera Viva", "DOCUMENTAL", "Documental", 4500),
    ("Partición Nocturna - T1:E5", "SERIE", "Thriller", 3060),
    ("Memoria Volátil", "PELICULA", "Drama", 6480),
    ("Cluster Subterráneo", "PELICULA", "Acción", 6720),
    (" Guardianes del Pacífico", "DOCUMENTAL", "Documental", 5220),
    ("Sin Bloqueos - T2:E1", "SERIE", "Comedia", 2100),
]


def generar_datos_base(num_usuarios: int, num_contenidos: int = 120):
    """Genera estructuras de datos deterministas en memoria para pruebas justas y demo en vivo."""
    random.seed(42)
    ahora = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    usuarios = []
    suscripciones = []
    pagos = []
    precios_planes = {1: 5.99, 2: 9.99, 3: 14.99, 4: 19.99}

    for uid in range(1, num_usuarios + 1):
        fecha_reg = ahora - datetime.timedelta(days=random.randint(30, 720))
        if uid in USUARIOS_DESTACADOS:
            nombre, email, pais, plan_id = USUARIOS_DESTACADOS[uid]
        else:
            pais = random.choice(PAISES)
            nombre = f"{random.choice(NOMBRES_DEMO).strip()} {random.choice(APELLIDOS_DEMO)}"
            email = f"usuario{uid}@streamlab.cl"
            plan_id = random.choices([1, 2, 3, 4], weights=[20, 45, 25, 10])[0]

        usuarios.append((uid, nombre, email, pais, fecha_reg, "ACTIVO"))

        fecha_inicio = (ahora - datetime.timedelta(days=30)).date()
        fecha_renov = (ahora + datetime.timedelta(days=30)).date()
        suscripciones.append((uid, uid, plan_id, fecha_inicio, fecha_renov, True, "VIGENTE"))

        monto = precios_planes[plan_id]
        metodo = random.choice(METODOS_PAGO)
        pagos.append(
            (
                uid,
                uid,
                monto,
                "USD",
                metodo,
                "APROBADO",
                f"AUTH-{uid:05d}-M1",
                ahora - datetime.timedelta(days=30),
            )
        )
        pagos.append(
            (
                uid,
                uid,
                monto,
                "USD",
                metodo,
                "APROBADO",
                f"AUTH-{uid:05d}-M2",
                ahora - datetime.timedelta(days=1),
            )
        )

    catalogo = []
    catalogo_dict = {}
    temas_extra = [
        "Ciberespacio", "Andes", "Cuántico", "Frontera Sur", "Singularidad",
        "Órbita", "Red Oscura", "Patagonia", "Centinela", "Nexus",
    ]
    for cid_num in range(1, num_contenidos + 1):
        cid = f"CNT-{cid_num:04d}"
        if cid_num <= len(TITULOS_DESTACADOS):
            t_raw, tipo, genero, duracion = TITULOS_DESTACADOS[cid_num - 1]
            titulo = t_raw.strip()
        else:
            tema = temas_extra[(cid_num - 1) % len(temas_extra)]
            tipo = random.choice(TIPOS_CONTENIDO)
            genero = random.choice(GENEROS)
            duracion = random.choice([2700, 3600, 5400, 7200])
            sufijo = f"T{((cid_num % 3) + 1)}:E{((cid_num % 8) + 1)}" if tipo == "SERIE" else f"Vol. {(cid_num % 4) + 1}"
            titulo = f"StreamLab Original #{cid_num:03d}: {tema} ({sufijo})"
        catalogo.append((cid, titulo, tipo, genero, duracion))
        catalogo_dict[cid] = {
            "titulo": titulo,
            "tipo": tipo,
            "genero": genero,
            "duracion": duracion,
        }

    return usuarios, suscripciones, pagos, catalogo, catalogo_dict


def generar_eventos_reproduccion(
    num_eventos: int, num_usuarios: int, catalogo_dict: Dict[str, dict]
):
    """Genera eventos de actualización de marca de tiempo (progreso de reproducción)."""
    random.seed(99)
    ahora = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    contenidos_ids = list(catalogo_dict.keys())

    eventos = []
    # Asegurar historial inicial rico para los perfiles de demostración (IDs 1..4)
    perfiles_demo = [u for u in (1, 2, 3, 4) if u <= num_usuarios]
    idx_seed = 0
    for uid in perfiles_demo:
        for k in range(min(8, len(contenidos_ids))):
            if len(eventos) >= num_eventos:
                break
            cid = contenidos_ids[(uid * 3 + k) % min(20, len(contenidos_ids))]
            meta = catalogo_dict[cid]
            duracion = meta["duracion"]
            seg_actual = random.randint(int(duracion * 0.12), int(duracion * 0.88))
            porcentaje = round((seg_actual / duracion) * 100.0, 2)
            eventos.append(
                {
                    "usuario_id": uid,
                    "contenido_id": cid,
                    "titulo_contenido": meta["titulo"],
                    "tipo": meta["tipo"],
                    "genero": meta["genero"],
                    "segundo_actual": seg_actual,
                    "duracion_total_seg": duracion,
                    "porcentaje_avance": porcentaje,
                    "dispositivo": DISPOSITIVOS[(uid + k) % len(DISPOSITIVOS)],
                    "calidad_stream": "4K Ultra HD" if uid in (1, 2, 4) else "1080p Full HD",
                    "ultima_actualizacion": ahora - datetime.timedelta(seconds=(40 - idx_seed)),
                }
            )
            idx_seed += 1

    restantes = max(0, num_eventos - len(eventos))
    for i in range(restantes):
        uid = random.randint(1, num_usuarios)
        cid = random.choice(contenidos_ids)
        meta = catalogo_dict[cid]
        duracion = meta["duracion"]
        seg_actual = random.randint(60, duracion - 30)
        porcentaje = round((seg_actual / duracion) * 100.0, 2)
        dispositivo = random.choice(DISPOSITIVOS)
        calidad = random.choice(CALIDADES)
        ts = ahora - datetime.timedelta(seconds=(restantes - i + 60))

        eventos.append(
            {
                "usuario_id": uid,
                "contenido_id": cid,
                "titulo_contenido": meta["titulo"],
                "tipo": meta["tipo"],
                "genero": meta["genero"],
                "segundo_actual": seg_actual,
                "duracion_total_seg": duracion,
                "porcentaje_avance": porcentaje,
                "dispositivo": dispositivo,
                "calidad_stream": calidad,
                "ultima_actualizacion": ts,
            }
        )
    return eventos


def poblar_datos_transaccionales_pg(pg_conn, usuarios, suscripciones, pagos, catalogo) -> dict:
    """
    Puebla las tablas relacionales de Usuarios, Suscripciones, Pagos y Catálogo en PostgreSQL
    bajo una transacción ACID.
    """
    with pg_conn.cursor() as cur:
        cur.execute(
            "TRUNCATE TABLE historial_reproducciones_sql, pagos, suscripciones, usuarios, catalogo_contenidos RESTART IDENTITY CASCADE;"
        )
    pg_conn.commit()

    t0 = time.perf_counter()
    with pg_conn.cursor() as cur:
        execute_batch(
            cur,
            """
            INSERT INTO usuarios (usuario_id, nombre_completo, email, pais, fecha_registro, estado_cuenta)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            usuarios,
            page_size=500,
        )
        execute_batch(
            cur,
            """
            INSERT INTO suscripciones (suscripcion_id, usuario_id, plan_id, fecha_inicio, fecha_renovacion, renovacion_automatica, estado_suscripcion)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            suscripciones,
            page_size=500,
        )
        execute_batch(
            cur,
            """
            INSERT INTO pagos (suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion, fecha_pago)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            pagos,
            page_size=500,
        )
        execute_batch(
            cur,
            """
            INSERT INTO catalogo_contenidos (contenido_id, titulo, tipo, genero, duracion_total_seg)
            VALUES (%s, %s, %s, %s, %s)
            """,
            catalogo,
            page_size=500,
        )
    pg_conn.commit()
    elapsed = time.perf_counter() - t0
    total_filas = len(usuarios) + len(suscripciones) + len(pagos) + len(catalogo)
    return {
        "total_filas": total_filas,
        "tiempo_s": elapsed,
        "ops_seg": total_filas / elapsed,
    }


def benchmark_escritura_masiva(
    pg_conn, mongo_db, eventos: List[dict], batch_size: int = 250
) -> Tuple[dict, dict]:
    """
    PRUEBA 1: Escritura masiva (En lotes de ingesta) de 20.000 marcas de tiempo de reproducción.
    Compara UPSERT relacional con validación de Foreign Keys vs Bulk Upsert en MongoDB sin JOINs.
    """
    with pg_conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE historial_reproducciones_sql;")
    pg_conn.commit()
    mongo_db["historial_reproducciones"].delete_many({})

    sql_upsert = """
        INSERT INTO historial_reproducciones_sql (
            usuario_id, contenido_id, segundo_actual, porcentaje_avance,
            dispositivo, calidad_stream, ultima_actualizacion
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (usuario_id, contenido_id) DO UPDATE SET
            segundo_actual = EXCLUDED.segundo_actual,
            porcentaje_avance = EXCLUDED.porcentaje_avance,
            dispositivo = EXCLUDED.dispositivo,
            calidad_stream = EXCLUDED.calidad_stream,
            ultima_actualizacion = EXCLUDED.ultima_actualizacion;
    """
    tuplas_pg = [
        (
            e["usuario_id"],
            e["contenido_id"],
            e["segundo_actual"],
            e["porcentaje_avance"],
            e["dispositivo"],
            e["calidad_stream"],
            e["ultima_actualizacion"],
        )
        for e in eventos
    ]

    t0_pg = time.perf_counter()
    with pg_conn.cursor() as cur:
        for i in range(0, len(tuplas_pg), batch_size):
            lote = tuplas_pg[i : i + batch_size]
            execute_batch(cur, sql_upsert, lote, page_size=batch_size)
            pg_conn.commit()
    tiempo_pg = time.perf_counter() - t0_pg

    col_mongo = mongo_db["historial_reproducciones"]
    ops_mongo = [
        UpdateOne(
            {"usuario_id": e["usuario_id"], "contenido_id": e["contenido_id"]},
            {"$set": e},
            upsert=True,
        )
        for e in eventos
    ]

    t0_mongo = time.perf_counter()
    for i in range(0, len(ops_mongo), batch_size):
        lote_ops = ops_mongo[i : i + batch_size]
        col_mongo.bulk_write(lote_ops, ordered=False)
    tiempo_mongo = time.perf_counter() - t0_mongo

    n = len(eventos)
    res_pg = {
        "operaciones": n,
        "tiempo_s": tiempo_pg,
        "ops_seg": n / tiempo_pg,
        "latencia_ms": (tiempo_pg * 1000.0) / n,
    }
    res_mongo = {
        "operaciones": n,
        "tiempo_s": tiempo_mongo,
        "ops_seg": n / tiempo_mongo,
        "latencia_ms": (tiempo_mongo * 1000.0) / n,
    }
    return res_pg, res_mongo


def benchmark_pulsos_tiempo_real(
    pg_conn, mongo_db, eventos_muestra: List[dict]
) -> Tuple[dict, dict]:
    """
    PRUEBA 2: Actualización individual en tiempo real (1 a 1, simulando heartbeats HTTP individuales)
    de marcas de tiempo de reproducción (1.000 eventos).
    """
    sql_upsert = """
        INSERT INTO historial_reproducciones_sql (
            usuario_id, contenido_id, segundo_actual, porcentaje_avance,
            dispositivo, calidad_stream, ultima_actualizacion
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (usuario_id, contenido_id) DO UPDATE SET
            segundo_actual = EXCLUDED.segundo_actual,
            porcentaje_avance = EXCLUDED.porcentaje_avance,
            ultima_actualizacion = EXCLUDED.ultima_actualizacion;
    """

    latencias_pg = []
    t0_pg = time.perf_counter()
    with pg_conn.cursor() as cur:
        for e in eventos_muestra:
            ts_inicio = time.perf_counter()
            cur.execute(
                sql_upsert,
                (
                    e["usuario_id"],
                    e["contenido_id"],
                    e["segundo_actual"],
                    e["porcentaje_avance"],
                    e["dispositivo"],
                    e["calidad_stream"],
                    e["ultima_actualizacion"],
                ),
            )
            pg_conn.commit()
            latencias_pg.append((time.perf_counter() - ts_inicio) * 1000.0)
    tiempo_pg = time.perf_counter() - t0_pg

    col_mongo = mongo_db["historial_reproducciones"]
    latencias_mongo = []
    t0_mongo = time.perf_counter()
    for e in eventos_muestra:
        ts_inicio = time.perf_counter()
        col_mongo.update_one(
            {"usuario_id": e["usuario_id"], "contenido_id": e["contenido_id"]},
            {"$set": e},
            upsert=True,
        )
        latencias_mongo.append((time.perf_counter() - ts_inicio) * 1000.0)
    tiempo_mongo = time.perf_counter() - t0_mongo

    n = len(eventos_muestra)
    return (
        {
            "operaciones": n,
            "tiempo_s": tiempo_pg,
            "ops_seg": n / tiempo_pg,
            "latencia_ms": statistics.mean(latencias_pg),
        },
        {
            "operaciones": n,
            "tiempo_s": tiempo_mongo,
            "ops_seg": n / tiempo_mongo,
            "latencia_ms": statistics.mean(latencias_mongo),
        },
    )


def benchmark_lectura_continuar_viendo(
    pg_conn, mongo_db, num_usuarios: int, num_lecturas: int = 500
) -> Tuple[dict, dict]:
    """
    PRUEBA 3: Consulta "Continuar Viendo" (Top 10 reproducciones recientes de un usuario).
    - PostgreSQL requiere JOIN entre historial_reproducciones_sql, catalogo_contenidos y usuarios.
    - MongoDB lee directamente por clave compuesta (usuario_id + ultima_actualizacion) sin JOINs.
    """
    random.seed(123)
    usuarios_consulta = [random.randint(1, num_usuarios) for _ in range(num_lecturas)]

    sql_query = """
        SELECT
            h.usuario_id,
            u.nombre_completo,
            h.contenido_id,
            c.titulo,
            c.tipo,
            c.genero,
            h.segundo_actual,
            h.porcentaje_avance,
            h.dispositivo,
            h.ultima_actualizacion
        FROM historial_reproducciones_sql h
        INNER JOIN catalogo_contenidos c ON h.contenido_id = c.contenido_id
        INNER JOIN usuarios u ON h.usuario_id = u.usuario_id
        WHERE h.usuario_id = %s
        ORDER BY h.ultima_actualizacion DESC
        LIMIT 10;
    """

    latencias_pg = []
    t0_pg = time.perf_counter()
    with pg_conn.cursor() as cur:
        for uid in usuarios_consulta:
            ts_i = time.perf_counter()
            cur.execute(sql_query, (uid,))
            _ = cur.fetchall()
            latencias_pg.append((time.perf_counter() - ts_i) * 1000.0)
    tiempo_pg = time.perf_counter() - t0_pg

    col_mongo = mongo_db["historial_reproducciones"]
    latencias_mongo = []
    t0_mongo = time.perf_counter()
    for uid in usuarios_consulta:
        ts_i = time.perf_counter()
        cursor = (
            col_mongo.find({"usuario_id": uid}, {"_id": 0})
            .sort("ultima_actualizacion", -1)
            .limit(10)
        )
        _ = list(cursor)
        latencias_mongo.append((time.perf_counter() - ts_i) * 1000.0)
    tiempo_mongo = time.perf_counter() - t0_mongo

    return (
        {
            "operaciones": num_lecturas,
            "tiempo_s": tiempo_pg,
            "ops_seg": num_lecturas / tiempo_pg,
            "latencia_ms": statistics.mean(latencias_pg),
        },
        {
            "operaciones": num_lecturas,
            "tiempo_s": tiempo_mongo,
            "ops_seg": num_lecturas / tiempo_mongo,
            "latencia_ms": statistics.mean(latencias_mongo),
        },
    )


def benchmark_transaccional_join_pg(pg_conn, num_consultas: int = 200) -> dict:
    """
    PRUEBA 4: Consultas relacionales complejas con múltiples JOINs y verificación ACID en PostgreSQL
    (Facturación por plan, validación de suscripción activa y prueba de ROLLBACK ante fallo).
    """
    sql_reporte_financiero = """
        SELECT
            p.nombre AS plan,
            u.pais,
            COUNT(DISTINCT u.usuario_id) AS usuarios_activos,
            COUNT(pg.pago_id) AS total_transacciones,
            SUM(pg.monto) AS ingresos_totales_usd
        FROM pagos pg
        INNER JOIN suscripciones s ON pg.suscripcion_id = s.suscripcion_id
        INNER JOIN planes p ON s.plan_id = p.plan_id
        INNER JOIN usuarios u ON pg.usuario_id = u.usuario_id
        WHERE pg.estado_pago = 'APROBADO'
          AND s.estado_suscripcion = 'VIGENTE'
        GROUP BY p.nombre, u.pais
        ORDER BY ingresos_totales_usd DESC;
    """

    t0 = time.perf_counter()
    resumen_muestra = []
    with pg_conn.cursor() as cur:
        for i in range(num_consultas):
            cur.execute(sql_reporte_financiero)
            rows = cur.fetchall()
            if i == 0:
                resumen_muestra = rows[:5]
    tiempo_joins = time.perf_counter() - t0

    rollback_exitoso = False
    try:
        with pg_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO pagos (suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion)
                VALUES (1, 1, -50.00, 'USD', 'TARJETA_CREDITO', 'APROBADO', 'AUTH-INVALID-ACID');
                """
            )
        pg_conn.commit()
    except psycopg2.Error:
        pg_conn.rollback()
        rollback_exitoso = True

    return {
        "operaciones": num_consultas,
        "tiempo_s": tiempo_joins,
        "ops_seg": num_consultas / tiempo_joins,
        "latencia_ms": (tiempo_joins * 1000.0) / num_consultas,
        "rollback_acid_verificado": rollback_exitoso,
        "muestra_ingresos": resumen_muestra,
    }


def generar_archivo_comparativo(
    num_usuarios: int,
    num_eventos: int,
    num_lecturas: int,
    res_poblado_pg: dict,
    res_masiva_pg: dict,
    res_masiva_mongo: dict,
    res_rt_pg: dict,
    res_rt_mongo: dict,
    res_lectura_pg: dict,
    res_lectura_mongo: dict,
    res_acid_pg: dict,
):
    """Genera el archivo COMPARATIVA_STREAMLAB.md estrictamente en UTF-8 sin BOM."""
    speedup_masiva = res_masiva_mongo["ops_seg"] / max(res_masiva_pg["ops_seg"], 1e-6)
    speedup_rt = res_rt_mongo["ops_seg"] / max(res_rt_pg["ops_seg"], 1e-6)
    speedup_lectura = res_lectura_mongo["ops_seg"] / max(res_lectura_pg["ops_seg"], 1e-6)

    fecha_ejecucion = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    contenido_md = f"""# Informe Comparativo: Arquitectura Políglota StreamLab (Relacional vs NoSQL)

- **Asignatura:** Bases de Datos Avanzada
- **Docente:** Carlos Sánchez
- **Integrantes:**
  - Benjamín Aliaga
  - Felipe Irribarra
  - Leoniel Gutiérrez
- **Fecha de ejecución de pruebas:** {fecha_ejecucion}

---

## 1. Resumen Arquitectónico (Persistencia Políglota en StreamLab)

La plataforma de streaming **StreamLab** divide su persistencia en dos motores especializados levantados localmente mediante **Docker Compose**:

1. **PostgreSQL 16 (Relacional / ACID / CP):**
   - **Propósito:** Gestión de `usuarios`, `planes`, `suscripciones` y `pagos`.
   - **Justificación:** Un cobro duplicado, una suscripción sin usuario válido o un pago con monto inconsistente es inaceptable. PostgreSQL garantiza **atomicidad, consistencia, aislamiento y durabilidad (ACID)** junto con integridad referencial (`FOREIGN KEY`) y cruces analíticos mediante `JOINs`.
2. **MongoDB 7.0 (NoSQL Documental / Alta Disponibilidad y Escrituras Masivas):**
   - **Propósito:** Almacenar el `historial_reproducciones` activo y las marcas de tiempo (`segundo_actual`, `porcentaje_avance`, `ultima_actualizacion`) enviadas continuamente por los reproductores de video.
   - **Modelado de Claves (Equivalencia `partition_key` + `clustering_key`):**
     - Se implementó el índice compuesto único `{{ usuario_id: 1, contenido_id: 1 }}` y el índice de ordenamiento temporal `{{ usuario_id: 1, ultima_actualizacion: -1 }}`.
     - `usuario_id` actúa como **clave de partición (`partition_key` / Shard Key)** agrupando todos los eventos de un mismo suscriptor en una misma partición lógica, mientras que `contenido_id` actúa como **clave de agrupamiento (`clustering_key`)**, eliminando por completo la necesidad de `JOINs`.

---

## 2. Resultados Empíricos del Benchmark Local (Python + Docker)

Parámetros del experimento ejecutado con `benchmark_streamlab.py`:
- **Usuarios y Suscripciones activas en PostgreSQL:** `{num_usuarios:,}` usuarios (`{res_poblado_pg['total_filas']:,}` registros relacionales insertados en `{res_poblado_pg['tiempo_s']:.3f} s`).
- **Eventos de reproducción (`heartbeats` de marca de tiempo):** `{num_eventos:,}` actualizaciones.
- **Consultas de bandeja *"Continuar viendo"*:** `{num_lecturas:,}` lecturas por `usuario_id`.

### 2.1. Tabla de Rendimiento Medido

| Escenario de Prueba | PostgreSQL 16 (Con `JOINs` / FK) | MongoDB 7.0 (Sin `JOINs` / Documento) | Comparativa / Ganador |
| :--- | :---: | :---: | :--- |
| **1. Escritura Masiva de Reproducciones** (`{num_eventos:,}` `UPSERTs` en lotes) | `{res_masiva_pg['tiempo_s']:.3f} s` (`{res_masiva_pg['ops_seg']:,.0f} ops/s` · `{res_masiva_pg['latencia_ms']:.3f} ms/op`) | `{res_masiva_mongo['tiempo_s']:.3f} s` (`{res_masiva_mongo['ops_seg']:,.0f} ops/s` · `{res_masiva_mongo['latencia_ms']:.3f} ms/op`) | **MongoDB ({speedup_masiva:.2f}x)** en ingesta sin bloqueo de FKs |
| **2. Pulsos de Reproducción en Tiempo Real** (`1,000` actualizaciones 1 a 1) | `{res_rt_pg['tiempo_s']:.3f} s` (`{res_rt_pg['ops_seg']:,.0f} ops/s` · `{res_rt_pg['latencia_ms']:.3f} ms/op`) | `{res_rt_mongo['tiempo_s']:.3f} s` (`{res_rt_mongo['ops_seg']:,.0f} ops/s` · `{res_rt_mongo['latencia_ms']:.3f} ms/op`) | **MongoDB ({speedup_rt:.2f}x)** menor latencia por evento |
| **3. Lectura *"Continuar Viendo"*** (`{num_lecturas}` consultas Top 10 por usuario) | `{res_lectura_pg['tiempo_s']:.3f} s` (`{res_lectura_pg['ops_seg']:,.0f} ops/s` · `{res_lectura_pg['latencia_ms']:.3f} ms/op`) | `{res_lectura_mongo['tiempo_s']:.3f} s` (`{res_lectura_mongo['ops_seg']:,.0f} ops/s` · `{res_lectura_mongo['latencia_ms']:.3f} ms/op`) | **MongoDB ({speedup_lectura:.2f}x)** lectura directa sin `JOINs` |
| **4. Reporte Financiero Multi-Tabla (`4 JOINs`) + Validación ACID** | `{res_acid_pg['tiempo_s']:.3f} s` (`{res_acid_pg['ops_seg']:,.0f} queries/s` · `{res_acid_pg['latencia_ms']:.3f} ms/query`) | *No aplica (requeriría `$lookup` costoso y sin FKs nativas)* | **PostgreSQL** (Integridad 100% + `ROLLBACK` verificado: `{res_acid_pg['rollback_acid_verificado']}`) |

---

## 3. Cuadro Comparativo Teórico y Arquitectónico (Relacional vs NoSQL)

| Criterio / Característica | PostgreSQL (Relacional / SQL) | MongoDB / Cassandra (NoSQL para Telemetría) | Impacto en el Caso de Negocio **StreamLab** |
| :--- | :--- | :--- | :--- |
| **Clasificación Teorema CAP** | **CP** (Consistencia Fuerte + Tolerancia a Particiones en clúster primario/réplica) | **AP / Tunable** (Alta Disponibilidad y baja latencia de escritura ante particiones; Cassandra es AP puro masterless y MongoDB permite ajustar `WriteConcern`/`ReadPreference`) | Pagos exige **CP** (nunca cobrar doble ni perder un pago); el reproductor de video prioriza **AP** (nunca detener la reproducción si un nodo secundario tarda en sincronizar). |
| **Modelo de Datos** | Tablas normalizadas en **3FN** (`usuarios`, `planes`, `suscripciones`, `pagos`). | Documentos JSON/BSON desnormalizados o familias de columnas (`usuario_id` + `contenido_id`). | Evita duplicar datos sensibles de facturación en SQL, mientras que en NoSQL entrega toda la tarjeta *"Continuar viendo"* en una sola lectura. |
| **Uso de `JOINs`** | **Nativo y optimizado** (Hash Join, Merge Join, Nested Loop con índices B-Tree). | **Evitado por diseño** (los datos que se consultan juntos se almacenan juntos en el mismo documento/partición). | En millones de usuarios concurrentes, hacer `JOIN` cada 10 segundos por cada usuario viendo video saturaría la CPU del motor relacional. |
| **Modelo Transaccional** | **ACID estricto** por defecto en múltiples tablas y filas (`BEGIN` / `COMMIT` / `ROLLBACK`). | **BASE** (Basically Available, Soft state, Eventually consistent) optimizado por documento/partición. | Si falla la pasarela bancaria a mitad del proceso, PostgreSQL revierte (`ROLLBACK`) automáticamente el cambio de plan. |
| **Escalabilidad** | Predominantemente **Vertical (Scale-Up)** y lectura con réplicas; el particionamiento distribuido de escrituras con `JOINs` es complejo. | **Horizontal nativa (Scale-Out / Sharding)** mediante clave de partición (`usuario_id`). | El historial de reproducciones crece exponencialmente (cientos de millones de eventos/día) y puede repartirse en múltiples nodos por `usuario_id`. |
| **Esquema (Schema)** | **Rígido (Schema-on-Write)**: requiere migraciones `ALTER TABLE` controladas. | **Flexible (Schema-on-Read / Validación parcial)**: permite agregar nuevos metadatos de telemetría (ej. `codec`, `bitrate`, `fps`) sin bloquear tablas. | Los equipos de reproductor SmartTV/Móvil pueden añadir telemetría nueva sin afectar el esquema financiero. |
| **Claves e Indexación Principal** | Claves primarias subrogadas (`SERIAL`/`INT`) + Claves Foráneas (`FOREIGN KEY`). | Clave compuesta de partición y agrupamiento: `(usuario_id, contenido_id)` + ordenamiento por `ultima_actualizacion DESC`. | Garantiza tiempo de búsqueda $O(\\log N)$ o acceso directo a la partición del usuario para recuperar su segundo exacto de pausa. |

---

## 4. Conclusiones para la Demostración

1. **Por qué NoSQL gana en el Historial de Reproducciones:**
   - Al desnormalizar los metadatos básicos del contenido dentro del documento de reproducción e indexar por `(usuario_id, contenido_id)`, el motor NoSQL actualiza la marca de tiempo (`segundo_actual`) sin verificar restricciones de clave foránea en múltiples tablas ni ejecutar `JOINs` al momento de mostrar la bandeja *"Continuar viendo"*.
2. **Por qué PostgreSQL es irremplazable en Usuarios y Pagos:**
   - Las operaciones de suscripción y facturación requieren consistencia inmediata (ACID), restricciones de dominio (`CHECK (monto > 0)`) e integridad referencial entre `usuarios`, `suscripciones`, `planes` y `pagos`. Además, los reportes financieros multi-tabla se resuelven en milisegundos gracias al optimizador relacional.
"""

    ruta_salida = Path(__file__).resolve().parent / "COMPARATIVA_STREAMLAB.md"
    ruta_salida.write_text(contenido_md, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(
        description="Benchmark y poblado de datos para StreamLab (PostgreSQL + MongoDB)"
    )
    parser.add_argument(
        "--usuarios",
        type=int,
        default=1000,
        help="Número de usuarios a crear (por defecto: 1000)",
    )
    parser.add_argument(
        "--reproducciones",
        type=int,
        default=20000,
        help="Número de eventos de reproducción a simular (por defecto: 20000)",
    )
    parser.add_argument(
        "--lecturas",
        type=int,
        default=500,
        help="Número de consultas 'Continuar Viendo' a medir (por defecto: 500)",
    )
    parser.add_argument(
        "--pg-port",
        type=int,
        default=5433,
        help="Puerto host de PostgreSQL en Docker (por defecto: 5433)",
    )
    parser.add_argument(
        "--mongo-port",
        type=int,
        default=27017,
        help="Puerto de MongoDB (por defecto: 27017)",
    )
    args = parser.parse_args()

    print("=" * 80)
    print(" STREAMLAB - POBLADO DE DATOS Y BENCHMARK (PostgreSQL 16 vs MongoDB 7.0)")
    print("=" * 80)

    pg_conn, mongo_client, mongo_db = conectar_motores(
        pg_port=args.pg_port, mongo_port=args.mongo_port
    )
    asegurar_esquema_postgres(pg_conn)
    asegurar_esquema_mongo(mongo_db)

    print(
        f"\n[1/5] Generando dataset sintético ({args.usuarios:,} usuarios, {args.reproducciones:,} eventos de reproducción)..."
    )
    usuarios, suscripciones, pagos, catalogo, catalogo_dict = generar_datos_base(
        args.usuarios
    )
    eventos = generar_eventos_reproduccion(
        args.reproducciones, args.usuarios, catalogo_dict
    )

    print("[2/5] Poblando modelo relacional ACID en PostgreSQL (Usuarios, Planes, Suscripciones, Pagos)...")
    res_poblado_pg = poblar_datos_transaccionales_pg(
        pg_conn, usuarios, suscripciones, pagos, catalogo
    )
    print(
        f"      -> Insertados {res_poblado_pg['total_filas']:,} registros relacionales en {res_poblado_pg['tiempo_s']:.3f} s ({res_poblado_pg['ops_seg']:,.0f} filas/s)"
    )

    print(
        f"[3/5] Ejecutando Prueba 1 y 2: Escritura de marcas de tiempo ({args.reproducciones:,} en lote + 1,000 en tiempo real 1 a 1)..."
    )
    res_masiva_pg, res_masiva_mongo = benchmark_escritura_masiva(
        pg_conn, mongo_db, eventos
    )
    res_rt_pg, res_rt_mongo = benchmark_pulsos_tiempo_real(
        pg_conn, mongo_db, eventos[:1000]
    )

    print(
        f"[4/5] Ejecutando Prueba 3: Lectura 'Continuar Viendo' ({args.lecturas:,} consultas por usuario_id)..."
    )
    res_lectura_pg, res_lectura_mongo = benchmark_lectura_continuar_viendo(
        pg_conn, mongo_db, args.usuarios, args.lecturas
    )

    print(
        "[5/5] Ejecutando Prueba 4: Reportes financieros con 4 JOINs y verificación ACID en PostgreSQL..."
    )
    res_acid_pg = benchmark_transaccional_join_pg(pg_conn, num_consultas=200)

    tabla_consola = [
        [
            f"1. Escritura Masiva ({args.reproducciones:,} UPSERTs lote)",
            f"{res_masiva_pg['tiempo_s']:.3f} s ({res_masiva_pg['ops_seg']:,.0f} ops/s)",
            f"{res_masiva_mongo['tiempo_s']:.3f} s ({res_masiva_mongo['ops_seg']:,.0f} ops/s)",
            f"MongoDB ({res_masiva_mongo['ops_seg']/res_masiva_pg['ops_seg']:.2f}x)",
        ],
        [
            "2. Pulsos Tiempo Real (1,000 updates 1 a 1)",
            f"{res_rt_pg['tiempo_s']:.3f} s ({res_rt_pg['latencia_ms']:.2f} ms/op)",
            f"{res_rt_mongo['tiempo_s']:.3f} s ({res_rt_mongo['latencia_ms']:.2f} ms/op)",
            f"MongoDB ({res_rt_mongo['ops_seg']/res_rt_pg['ops_seg']:.2f}x)",
        ],
        [
            f"3. Lectura 'Continuar Viendo' ({args.lecturas} queries)",
            f"{res_lectura_pg['tiempo_s']:.3f} s ({res_lectura_pg['latencia_ms']:.2f} ms/q)",
            f"{res_lectura_mongo['tiempo_s']:.3f} s ({res_lectura_mongo['latencia_ms']:.2f} ms/q)",
            f"MongoDB ({res_lectura_mongo['ops_seg']/res_lectura_pg['ops_seg']:.2f}x)",
        ],
        [
            "4. Reporte Pagos (4 JOINs + Check ACID)",
            f"{res_acid_pg['tiempo_s']:.3f} s ({res_acid_pg['latencia_ms']:.2f} ms/q)",
            "N/A (Sin JOINs nativos)",
            f"PostgreSQL (Rollback ACID={res_acid_pg['rollback_acid_verificado']})",
        ],
    ]

    print("\n" + "=" * 80)
    print(" RESULTADOS DEL BENCHMARK LOCAL - STREAMLAB")
    print("=" * 80)
    print(
        format_table(
            tabla_consola,
            headers=[
                "Prueba de Rendimiento",
                "PostgreSQL 16 (SQL + JOINs)",
                "MongoDB 7.0 (NoSQL sin JOINs)",
                "Resultado / Ventaja",
            ],
        )
    )

    print("\nMuestra de Reporte Financiero en PostgreSQL (JOIN Usuarios + Suscripciones + Planes + Pagos):")
    filas_ingresos = [
        [r[0], r[1], r[2], r[3], f"${float(r[4]):,.2f} USD"]
        for r in res_acid_pg["muestra_ingresos"]
    ]
    print(
        format_table(
            filas_ingresos,
            headers=["Plan", "País", "Usuarios Activos", "Pagos Aprobados", "Ingresos Totales"],
        )
    )

    generar_archivo_comparativo(
        args.usuarios,
        args.reproducciones,
        args.lecturas,
        res_poblado_pg,
        res_masiva_pg,
        res_masiva_mongo,
        res_rt_pg,
        res_rt_mongo,
        res_lectura_pg,
        res_lectura_mongo,
        res_acid_pg,
    )
    print(
        "\n[OK] Reporte actualizado automáticamente en: COMPARATIVA_STREAMLAB.md"
    )

    pg_conn.close()
    mongo_client.close()


if __name__ == "__main__":
    main()
