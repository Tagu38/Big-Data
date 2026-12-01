#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
STREAMLAB - SERVIDOR WEB INTERACTIVO DE PERSISTENCIA POLÍGLOTA (DEMO EN VIVO)
Arquitectura: PostgreSQL 16 (ACID / JOINs) + MongoDB 7.0 (NoSQL / Sin JOINs)
Asignatura: Bases de Datos Avanzada | Docente: Carlos Sánchez
Integrantes: Benjamín Aliaga, Felipe Irribarra, Leoniel Gutiérrez
================================================================================
"""

import os
import sys

# Configuración preventiva UTF-8 para Windows y libpq antes de importar psycopg2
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
import decimal
import json
import mimetypes
import random
import statistics
import threading
import time
import urllib.parse
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psycopg2
import psycopg2.extensions
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool
from pymongo import MongoClient

from benchmark_streamlab import (
    CALIDADES,
    DISPOSITIVOS,
    MONGO_DB_NAME,
    MONGO_URI_TEMPLATE,
    PG_CONFIG,
    asegurar_esquema_mongo,
    asegurar_esquema_postgres,
    benchmark_escritura_masiva,
    benchmark_lectura_continuar_viendo,
    benchmark_pulsos_tiempo_real,
    benchmark_transaccional_join_pg,
    decodificar_excepcion_pg,
    generar_archivo_comparativo,
    generar_datos_base,
    generar_eventos_reproduccion,
    poblar_datos_transaccionales_pg,
    verificar_puerto_tcp,
)

psycopg2.extensions.register_type(psycopg2.extensions.UNICODE)
psycopg2.extensions.register_type(psycopg2.extensions.UNICODEARRAY)

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"

# Estado global con pool acotado de conexiones PostgreSQL (evita saturar max_connections)
_req_local = threading.local()
_pg_pool = None
_pg_pool_lock = threading.Lock()
_pg_sem = threading.BoundedSemaphore(8)
_benchmark_lock = threading.Lock()
_app_cfg = {"pg_port": 5433, "mongo_port": 27017}
_mongo_client = None


def json_serializer(obj):
    """Serializador JSON compatible con Decimal, datetime y date."""
    if isinstance(obj, decimal.Decimal):
        return float(obj)
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.isoformat()
    return str(obj)


def get_mongo_db():
    """Obtiene la instancia compartida y thread-safe de MongoDB."""
    global _mongo_client
    if _mongo_client is None:
        uri = MONGO_URI_TEMPLATE.format(port=_app_cfg["mongo_port"])
        _mongo_client = MongoClient(uri, serverSelectionTimeoutMS=4000, maxPoolSize=16)
    return _mongo_client[MONGO_DB_NAME]


def _ensure_pg_pool():
    global _pg_pool
    if _pg_pool is None:
        with _pg_pool_lock:
            if _pg_pool is None:
                cfg = dict(PG_CONFIG)
                cfg["port"] = _app_cfg["pg_port"]
                _pg_pool = ThreadedConnectionPool(minconn=1, maxconn=8, **cfg)
    return _pg_pool


def get_pg_conn():
    """Toma prestada 1 conexión del pool acotado para la petición HTTP actual."""
    conn = getattr(_req_local, "pg_conn", None)
    if conn is not None and conn.closed == 0:
        return conn

    pool = _ensure_pg_pool()
    _pg_sem.acquire()
    try:
        conn = pool.getconn()
        if conn.closed != 0:
            pool.putconn(conn, close=True)
            conn = pool.getconn()
        conn.set_client_encoding("UTF8")
        psycopg2.extensions.register_type(psycopg2.extensions.UNICODE, conn)
        psycopg2.extensions.register_type(psycopg2.extensions.UNICODEARRAY, conn)
        _req_local.pg_conn = conn
        _req_local.has_sem = True
        return conn
    except Exception:
        _pg_sem.release()
        raise


def release_pg_conn():
    """Devuelve inmediatamente la conexión PostgreSQL al pool al finalizar cada petición."""
    conn = getattr(_req_local, "pg_conn", None)
    has_sem = getattr(_req_local, "has_sem", False)
    _req_local.pg_conn = None
    _req_local.has_sem = False

    if conn is not None and _pg_pool is not None:
        try:
            if conn.closed == 0:
                conn.rollback()
            _pg_pool.putconn(conn, close=(conn.closed != 0))
        except Exception:
            try:
                _pg_pool.putconn(conn, close=True)
            except Exception:
                pass
    if has_sem:
        try:
            _pg_sem.release()
        except ValueError:
            pass


def inicializar_datos_si_vacio():
    """Verifica ambos motores al arrancar y puebla automáticamente si están vacíos."""
    print("[Init] Verificando conexión a PostgreSQL 16 y MongoDB 7.0...")
    if not verificar_puerto_tcp("127.0.0.1", _app_cfg["pg_port"]):
        raise RuntimeError(
            f"PostgreSQL no responde en 127.0.0.1:{_app_cfg['pg_port']}. Ejecuta: docker compose up -d"
        )
    if not verificar_puerto_tcp("127.0.0.1", _app_cfg["mongo_port"]):
        raise RuntimeError(
            f"MongoDB no responde en 127.0.0.1:{_app_cfg['mongo_port']}. Ejecuta: docker compose up -d"
        )

    try:
        pg_conn = get_pg_conn()
        mongo_db = get_mongo_db()
        mongo_db.command("ping")

        asegurar_esquema_postgres(pg_conn)
        asegurar_esquema_mongo(mongo_db)

        with pg_conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM usuarios;")
            total_usuarios = cur.fetchone()[0]
            cur.execute("SELECT usuario_id, nombre_completo FROM usuarios WHERE usuario_id = 1;")
            u1 = cur.fetchone()

        total_docs_mongo = mongo_db["historial_reproducciones"].count_documents({})

        necesita_semilla = (
            total_usuarios == 0
            or total_docs_mongo == 0
            or (u1 is not None and str(u1[1]).startswith("Usuario StreamLab"))
        )

        if necesita_semilla:
            print("[Init] Poblando dataset inicial de demostración (1,000 usuarios + 20,000 reproducciones)...")
            usuarios, suscripciones, pagos, catalogo, catalogo_dict = generar_datos_base(1000)
            eventos = generar_eventos_reproduccion(20000, 1000, catalogo_dict)
            poblar_datos_transaccionales_pg(pg_conn, usuarios, suscripciones, pagos, catalogo)
            benchmark_escritura_masiva(pg_conn, mongo_db, eventos)
            print("[Init] Base políglota poblada y lista para demostración en vivo.")
        else:
            print(
                f"[Init] Datos detectados listos: {total_usuarios:,} usuarios en PostgreSQL y {total_docs_mongo:,} documentos activos en MongoDB."
            )
    finally:
        release_pg_conn()


class StreamLabHandler(BaseHTTPRequestHandler):
    """Controlador HTTP para la API políglota y el frontend interactivo de StreamLab."""

    timeout = 15

    def log_message(self, fmt, *args):
        if self.path.startswith("/api/"):
            sys.stdout.write(f"[API] {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}\n")

    def _send_json(self, payload: dict, status: int = HTTPStatus.OK):
        body = json.dumps(payload, ensure_ascii=False, default=json_serializer).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_static(self, req_path: str):
        clean_path = req_path.split("?", 1)[0].split("#", 1)[0]
        if clean_path in ("", "/"):
            clean_path = "/index.html"
        target = (WEB_DIR / clean_path.lstrip("/")).resolve()
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
            self._send_json({"ok": False, "error": "Recurso no encontrado"}, HTTPStatus.NOT_FOUND)
            return

        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        elif not ctype:
            ctype = "application/octet-stream"

        content = target.read_bytes()
        try:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass

    # --------------------------------------------------------------------------
    # Rutas GET
    # --------------------------------------------------------------------------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if not path.startswith("/api/"):
            return self._serve_static(path)

        try:
            if path == "/api/status":
                return self._api_status()
            if path == "/api/perfiles":
                q = (qs.get("q", [""])[0] or "").strip()
                return self._api_perfiles(q)
            if path.startswith("/api/usuario/") and path.endswith("/resumen"):
                partes = path.strip("/").split("/")
                uid = int(partes[2])
                return self._api_usuario_resumen(uid)
            if path == "/api/catalogo":
                tipo = (qs.get("tipo", [""])[0] or "").strip().upper()
                q = (qs.get("q", [""])[0] or "").strip()
                return self._api_catalogo(tipo, q)
            if path == "/api/planes":
                return self._api_planes()
            if path == "/api/analitica/ingresos":
                return self._api_analitica_ingresos()
            if path == "/api/dashboard/negocio":
                return self._api_dashboard_negocio()

            return self._send_json({"ok": False, "error": f"Ruta desconocida: {path}"}, HTTPStatus.NOT_FOUND)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return
        except Exception as exc:
            return self._send_json(
                {"ok": False, "error": decodificar_excepcion_pg(exc)},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )
        finally:
            release_pg_conn()

    # --------------------------------------------------------------------------
    # Rutas POST
    # --------------------------------------------------------------------------
    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json_body()
            if path == "/api/reproduccion/heartbeat":
                return self._api_heartbeat(body)
            if path == "/api/reproduccion/rafaga":
                return self._api_rafaga(body)
            if path == "/api/pagos/cambiar-plan":
                return self._api_cambiar_plan(body)
            if path == "/api/transaccion/alta-suscriptor":
                return self._api_alta_suscriptor(body)
            if path == "/api/pagos/simular-fallo-acid":
                return self._api_simular_fallo_acid(body)
            if path == "/api/benchmark/ejecutar":
                return self._api_ejecutar_benchmark(body)

            return self._send_json({"ok": False, "error": f"Ruta POST desconocida: {path}"}, HTTPStatus.NOT_FOUND)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return
        except Exception as exc:
            return self._send_json(
                {"ok": False, "error": decodificar_excepcion_pg(exc)},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )
        finally:
            release_pg_conn()

    # --------------------------------------------------------------------------
    # Implementación de Endpoints Políglotas
    # --------------------------------------------------------------------------
    def _api_status(self):
        pg_conn = get_pg_conn()
        mongo_db = get_mongo_db()

        t0_pg = time.perf_counter()
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM usuarios) AS total_usuarios,
                    (SELECT COUNT(*) FROM planes) AS total_planes,
                    (SELECT COUNT(*) FROM suscripciones WHERE estado_suscripcion = 'VIGENTE') AS suscripciones_vigentes,
                    (SELECT COUNT(*) FROM pagos WHERE estado_pago = 'APROBADO') AS pagos_aprobados,
                    (SELECT COALESCE(SUM(monto), 0) FROM pagos WHERE estado_pago = 'APROBADO') AS ingresos_usd,
                    (SELECT COUNT(*) FROM catalogo_contenidos) AS total_catalogo,
                    (SELECT COUNT(*) FROM historial_reproducciones_sql) AS filas_historial_sql,
                    version() AS pg_version;
                """
            )
            stats_pg = dict(cur.fetchone())
            cur.execute(
                """
                SELECT tablename, indexname, indexdef
                FROM pg_indexes
                WHERE schemaname = 'public'
                ORDER BY tablename, indexname;
                """
            )
            indices_pg = [dict(r) for r in cur.fetchall()]
        lat_pg = round((time.perf_counter() - t0_pg) * 1000.0, 2)

        t0_mongo = time.perf_counter()
        col = mongo_db["historial_reproducciones"]
        total_docs = col.count_documents({})
        server_info = mongo_db.command("buildInfo")
        coll_stats = mongo_db.command("collStats", "historial_reproducciones")
        raw_indexes = col.index_information()
        indices_mongo = [
            {
                "nombre": name,
                "claves": info.get("key", []),
                "unico": bool(info.get("unique", False)),
            }
            for name, info in raw_indexes.items()
        ]
        lat_mongo = round((time.perf_counter() - t0_mongo) * 1000.0, 2)

        return self._send_json(
            {
                "ok": True,
                "postgres": {
                    "motor": "PostgreSQL 16 (Relacional / ACID / CP)",
                    "puerto": _app_cfg["pg_port"],
                    "base_datos": PG_CONFIG["dbname"],
                    "latencia_ms": lat_pg,
                    "metricas": stats_pg,
                    "indices": indices_pg,
                },
                "mongodb": {
                    "motor": f"MongoDB {server_info.get('version', '7.0')} (NoSQL Documental / Sin JOINs)",
                    "puerto": _app_cfg["mongo_port"],
                    "base_datos": MONGO_DB_NAME,
                    "coleccion": "historial_reproducciones",
                    "latencia_ms": lat_mongo,
                    "documentos_activos": total_docs,
                    "tamano_kb": round(coll_stats.get("size", 0) / 1024.0, 1),
                    "tamano_indices_kb": round(coll_stats.get("totalIndexSize", 0) / 1024.0, 1),
                    "indices": indices_mongo,
                },
            }
        )

    def _api_perfiles(self, q: str):
        pg_conn = get_pg_conn()
        t0 = time.perf_counter()
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            if q:
                like_q = f"%{q}%"
                cur.execute(
                    """
                    SELECT u.usuario_id, u.nombre_completo, u.email, u.pais,
                           p.nombre AS plan_nombre, p.calidad_maxima, p.precio_mensual
                    FROM usuarios u
                    INNER JOIN suscripciones s ON u.usuario_id = s.usuario_id
                    INNER JOIN planes p ON s.plan_id = p.plan_id
                    WHERE u.nombre_completo ILIKE %s
                       OR u.email ILIKE %s
                       OR CAST(u.usuario_id AS TEXT) = %s
                    ORDER BY u.usuario_id ASC
                    LIMIT 25;
                    """,
                    (like_q, like_q, q),
                )
            else:
                cur.execute(
                    """
                    SELECT u.usuario_id, u.nombre_completo, u.email, u.pais,
                           p.nombre AS plan_nombre, p.calidad_maxima, p.precio_mensual
                    FROM usuarios u
                    INNER JOIN suscripciones s ON u.usuario_id = s.usuario_id
                    INNER JOIN planes p ON s.plan_id = p.plan_id
                    ORDER BY u.usuario_id ASC
                    LIMIT 20;
                    """
                )
            perfiles = [dict(r) for r in cur.fetchall()]
        lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return self._send_json({"ok": True, "perfiles": perfiles, "latencia_pg_ms": lat_ms})

    def _api_usuario_resumen(self, usuario_id: int):
        pg_conn = get_pg_conn()
        mongo_db = get_mongo_db()

        # 1. Consulta Relacional en PostgreSQL (Usuarios + Suscripciones + Planes + Pagos)
        sql_perfil = """
            SELECT
                u.usuario_id, u.nombre_completo, u.email, u.pais, u.fecha_registro, u.estado_cuenta,
                s.suscripcion_id, s.fecha_inicio, s.fecha_renovacion, s.renovacion_automatica, s.estado_suscripcion,
                p.plan_id, p.codigo AS plan_codigo, p.nombre AS plan_nombre,
                p.precio_mensual, p.calidad_maxima, p.pantallas_simultaneas, p.descargas_offline
            FROM usuarios u
            INNER JOIN suscripciones s ON u.usuario_id = s.usuario_id
            INNER JOIN planes p ON s.plan_id = p.plan_id
            WHERE u.usuario_id = %s
            LIMIT 1;
        """
        t0_pg = time.perf_counter()
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql_perfil, (usuario_id,))
            row_perfil = cur.fetchone()
            if not row_perfil:
                return self._send_json(
                    {"ok": False, "error": f"Usuario {usuario_id} no existe en PostgreSQL"},
                    HTTPStatus.NOT_FOUND,
                )
            perfil = dict(row_perfil)

            cur.execute(
                """
                SELECT pago_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion, fecha_pago
                FROM pagos
                WHERE usuario_id = %s
                ORDER BY fecha_pago DESC, pago_id DESC
                LIMIT 10;
                """,
                (usuario_id,),
            )
            pagos_usuario = [dict(r) for r in cur.fetchall()]
        lat_pg_perfil_ms = round((time.perf_counter() - t0_pg) * 1000.0, 3)

        # 2. Consulta NoSQL en MongoDB ("Continuar Viendo" sin JOINs)
        col_mongo = mongo_db["historial_reproducciones"]
        t0_mongo = time.perf_counter()
        continuar_viendo = list(
            col_mongo.find({"usuario_id": usuario_id}, {"_id": 0})
            .sort("ultima_actualizacion", -1)
            .limit(12)
        )
        lat_mongo_ms = round((time.perf_counter() - t0_mongo) * 1000.0, 3)

        # 3. Consulta comparativa equivalente en PostgreSQL con 2 JOINs para mostrar contraste en vivo
        t0_sql_hist = time.perf_counter()
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT h.usuario_id, u.nombre_completo, h.contenido_id, c.titulo, c.tipo, c.genero,
                       h.segundo_actual, c.duracion_total_seg, h.porcentaje_avance, h.dispositivo,
                       h.calidad_stream, h.ultima_actualizacion
                FROM historial_reproducciones_sql h
                INNER JOIN catalogo_contenidos c ON h.contenido_id = c.contenido_id
                INNER JOIN usuarios u ON h.usuario_id = u.usuario_id
                WHERE h.usuario_id = %s
                ORDER BY h.ultima_actualizacion DESC
                LIMIT 12;
                """,
                (usuario_id,),
            )
            _ = cur.fetchall()
        lat_sql_hist_ms = round((time.perf_counter() - t0_sql_hist) * 1000.0, 3)

        return self._send_json(
            {
                "ok": True,
                "perfil_relacional": perfil,
                "pagos_recientes": pagos_usuario,
                "continuar_viendo_nosql": continuar_viendo,
                "telemetria_consulta": {
                    "latencia_pg_perfil_joins_ms": lat_pg_perfil_ms,
                    "latencia_mongo_continuar_viendo_ms": lat_mongo_ms,
                    "latencia_pg_continuar_viendo_joins_ms": lat_sql_hist_ms,
                    "query_mongo": f"db.historial_reproducciones.find({{ usuario_id: {usuario_id} }}, {{ _id: 0 }}).sort({{ ultima_actualizacion: -1 }}).limit(12)",
                    "query_pg_perfil": f"SELECT u.*, s.*, p.* FROM usuarios u JOIN suscripciones s ON u.usuario_id = s.usuario_id JOIN planes p ON s.plan_id = p.plan_id WHERE u.usuario_id = {usuario_id};",
                    "indice_usado_mongo": "idx_usuario_ultima_actualizacion_desc ({ usuario_id: 1, ultima_actualizacion: -1 })",
                },
            }
        )

    def _api_catalogo(self, tipo: str, q: str):
        pg_conn = get_pg_conn()
        t0 = time.perf_counter()
        filtros = []
        params = []
        if tipo in ("PELICULA", "SERIE", "DOCUMENTAL"):
            filtros.append("tipo = %s")
            params.append(tipo)
        if q:
            filtros.append("(titulo ILIKE %s OR genero ILIKE %s OR contenido_id ILIKE %s)")
            like_q = f"%{q}%"
            params.extend([like_q, like_q, like_q])

        where_sql = ("WHERE " + " AND ".join(filtros)) if filtros else ""
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                f"""
                SELECT contenido_id, titulo, tipo, genero, duracion_total_seg
                FROM catalogo_contenidos
                {where_sql}
                ORDER BY contenido_id ASC
                LIMIT 40;
                """,
                tuple(params),
            )
            items = [dict(r) for r in cur.fetchall()]
        lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return self._send_json({"ok": True, "catalogo": items, "latencia_pg_ms": lat_ms})

    def _api_planes(self):
        pg_conn = get_pg_conn()
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM planes ORDER BY precio_mensual ASC;")
            planes = [dict(r) for r in cur.fetchall()]
        return self._send_json({"ok": True, "planes": planes})

    def _api_heartbeat(self, body: dict):
        """
        Actualiza en tiempo real la marca de tiempo de reproducción en MongoDB (sin JOINs)
        y mide también el costo comparativo del UPSERT con Foreign Keys en PostgreSQL.
        """
        usuario_id = int(body.get("usuario_id", 1))
        contenido_id = str(body.get("contenido_id", "CNT-0001")).strip()
        dispositivo = str(body.get("dispositivo") or DISPOSITIVOS[0])
        calidad_stream = str(body.get("calidad_stream") or CALIDADES[-1])

        pg_conn = get_pg_conn()
        mongo_db = get_mongo_db()

        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT contenido_id, titulo, tipo, genero, duracion_total_seg FROM catalogo_contenidos WHERE contenido_id = %s;",
                (contenido_id,),
            )
            meta = cur.fetchone()
            if not meta:
                return self._send_json(
                    {"ok": False, "error": f"Contenido {contenido_id} no encontrado"},
                    HTTPStatus.NOT_FOUND,
                )

        duracion = int(meta["duracion_total_seg"])
        seg_actual = max(0, min(int(body.get("segundo_actual", 120)), duracion))
        porcentaje = round((seg_actual / max(duracion, 1)) * 100.0, 2)
        ahora = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

        doc_evento = {
            "usuario_id": usuario_id,
            "contenido_id": contenido_id,
            "titulo_contenido": meta["titulo"],
            "tipo": meta["tipo"],
            "genero": meta["genero"],
            "segundo_actual": seg_actual,
            "duracion_total_seg": duracion,
            "porcentaje_avance": porcentaje,
            "dispositivo": dispositivo,
            "calidad_stream": calidad_stream,
            "ultima_actualizacion": ahora,
        }

        # 1. Escritura principal en MongoDB (UPSERT por partition_key + clustering_key)
        col = mongo_db["historial_reproducciones"]
        t0_mongo = time.perf_counter()
        col.update_one(
            {"usuario_id": usuario_id, "contenido_id": contenido_id},
            {"$set": doc_evento},
            upsert=True,
        )
        lat_mongo_ms = round((time.perf_counter() - t0_mongo) * 1000.0, 3)

        # 2. Escritura de control en PostgreSQL (UPSERT validando 2 Foreign Keys + COMMIT WAL)
        t0_pg = time.perf_counter()
        with pg_conn.cursor() as cur:
            cur.execute(
                """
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
                """,
                (
                    usuario_id,
                    contenido_id,
                    seg_actual,
                    porcentaje,
                    dispositivo,
                    calidad_stream,
                    ahora,
                ),
            )
        pg_conn.commit()
        lat_pg_ms = round((time.perf_counter() - t0_pg) * 1000.0, 3)

        return self._send_json(
            {
                "ok": True,
                "documento_bson": doc_evento,
                "latencia_mongo_ms": lat_mongo_ms,
                "latencia_pg_control_ms": lat_pg_ms,
                "ventaja_factor": round(lat_pg_ms / max(lat_mongo_ms, 0.01), 2),
                "operacion_mongo": (
                    f"db.historial_reproducciones.updateOne("
                    f"{{ usuario_id: {usuario_id}, contenido_id: '{contenido_id}' }}, "
                    f"{{ $set: {{ segundo_actual: {seg_actual}, porcentaje_avance: {porcentaje} }} }}, {{ upsert: true }})"
                ),
            }
        )

    def _api_rafaga(self, body: dict):
        """Simula una ráfaga en vivo de N heartbeats 1 a 1 (ej. 300 usuarios concurrentes moviendo el reproductor)."""
        cantidad = max(20, min(int(body.get("cantidad", 300)), 2000))
        pg_conn = get_pg_conn()
        mongo_db = get_mongo_db()

        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT contenido_id, titulo, tipo, genero, duracion_total_seg FROM catalogo_contenidos LIMIT 40;")
            cat_rows = cur.fetchall()
            cur.execute("SELECT COUNT(*) AS total FROM usuarios;")
            max_uid = max(1, int(cur.fetchone()["total"]))

        ahora = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        muestra = []
        for i in range(cantidad):
            c = random.choice(cat_rows)
            dur = int(c["duracion_total_seg"])
            seg = random.randint(30, dur - 10)
            muestra.append(
                {
                    "usuario_id": random.randint(1, min(max_uid, 1000)),
                    "contenido_id": c["contenido_id"],
                    "titulo_contenido": c["titulo"],
                    "tipo": c["tipo"],
                    "genero": c["genero"],
                    "segundo_actual": seg,
                    "duracion_total_seg": dur,
                    "porcentaje_avance": round((seg / dur) * 100.0, 2),
                    "dispositivo": random.choice(DISPOSITIVOS),
                    "calidad_stream": random.choice(CALIDADES),
                    "ultima_actualizacion": ahora + datetime.timedelta(milliseconds=i),
                }
            )

        res_pg, res_mongo = benchmark_pulsos_tiempo_real(pg_conn, mongo_db, muestra)
        speedup = res_mongo["ops_seg"] / max(res_pg["ops_seg"], 1e-6)
        return self._send_json(
            {
                "ok": True,
                "cantidad_eventos": cantidad,
                "postgres": {
                    "tiempo_s": round(res_pg["tiempo_s"], 3),
                    "ops_seg": round(res_pg["ops_seg"], 1),
                    "latencia_ms": round(res_pg["latencia_ms"], 3),
                },
                "mongodb": {
                    "tiempo_s": round(res_mongo["tiempo_s"], 3),
                    "ops_seg": round(res_mongo["ops_seg"], 1),
                    "latencia_ms": round(res_mongo["latencia_ms"], 3),
                },
                "speedup_mongodb": round(speedup, 2),
            }
        )

    def _api_cambiar_plan(self, body: dict):
        """Ejecuta una transacción ACID real en PostgreSQL actualizando suscripción y generando pago."""
        usuario_id = int(body.get("usuario_id", 1))
        nuevo_plan_id = int(body.get("nuevo_plan_id", 3))
        metodo_pago = str(body.get("metodo_pago", "TARJETA_CREDITO")).upper()

        pg_conn = get_pg_conn()
        pasos_tx = []
        t0 = time.perf_counter()

        try:
            pasos_tx.append("BEGIN TRANSACTION ISOLATION LEVEL READ COMMITTED;")
            with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT plan_id, nombre, precio_mensual FROM planes WHERE plan_id = %s;", (nuevo_plan_id,))
                plan = cur.fetchone()
                if not plan:
                    pg_conn.rollback()
                    return self._send_json({"ok": False, "error": "Plan seleccionado no existe"}, HTTPStatus.BAD_REQUEST)

                cur.execute(
                    """
                    UPDATE suscripciones
                    SET plan_id = %s,
                        fecha_renovacion = CURRENT_DATE + INTERVAL '30 days',
                        estado_suscripcion = 'VIGENTE'
                    WHERE usuario_id = %s
                    RETURNING suscripcion_id, fecha_renovacion;
                    """,
                    (nuevo_plan_id, usuario_id),
                )
                sub = cur.fetchone()
                if not sub:
                    pg_conn.rollback()
                    return self._send_json({"ok": False, "error": "Suscripción no encontrada"}, HTTPStatus.NOT_FOUND)

                pasos_tx.append(
                    f"UPDATE suscripciones SET plan_id = {nuevo_plan_id} ('{plan['nombre']}') WHERE usuario_id = {usuario_id};"
                )

                cod_auth = f"AUTH-LIVE-{uuid.uuid4().hex[:8].upper()}"
                cur.execute(
                    """
                    INSERT INTO pagos (
                        suscripcion_id, usuario_id, monto, moneda,
                        metodo_pago, estado_pago, codigo_autorizacion
                    )
                    VALUES (%s, %s, %s, 'USD', %s, 'APROBADO', %s)
                    RETURNING pago_id, monto, metodo_pago, estado_pago, codigo_autorizacion, fecha_pago;
                    """,
                    (sub["suscripcion_id"], usuario_id, plan["precio_mensual"], metodo_pago, cod_auth),
                )
                pago = dict(cur.fetchone())
                pasos_tx.append(
                    f"INSERT INTO pagos (suscripcion_id={sub['suscripcion_id']}, monto={plan['precio_mensual']}, codigo='{cod_auth}');"
                )

            pg_conn.commit()
            pasos_tx.append("COMMIT; -- Transacción ACID confirmada con durabilidad en WAL")

            # Verificación post-COMMIT leyendo el registro real almacenado en PostgreSQL
            with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT pg.pago_id, pg.codigo_autorizacion, pg.monto, pg.moneda, pg.metodo_pago,
                           pg.estado_pago, pg.fecha_pago, u.usuario_id, u.nombre_completo, u.email,
                           u.pais, s.suscripcion_id, s.estado_suscripcion, s.fecha_renovacion,
                           p.plan_id, p.codigo AS plan_codigo, p.nombre AS plan_nombre
                    FROM pagos pg
                    INNER JOIN suscripciones s ON pg.suscripcion_id = s.suscripcion_id
                    INNER JOIN planes p ON s.plan_id = p.plan_id
                    INNER JOIN usuarios u ON pg.usuario_id = u.usuario_id
                    WHERE pg.pago_id = %s;
                    """,
                    (pago["pago_id"],),
                )
                evidencia_sql = dict(cur.fetchone())

            lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            cmd_psql = (
                f'docker exec -it streamlab-postgres psql -U streamlab_user -d streamlab_relacional '
                f'-c "SELECT pago_id, usuario_id, monto, metodo_pago, estado_pago, codigo_autorizacion, fecha_pago '
                f"FROM pagos WHERE codigo_autorizacion = '{cod_auth}';\""
            )

            return self._send_json(
                {
                    "ok": True,
                    "mensaje": f"Plan actualizado a {plan['nombre']} y pago aprobado ({cod_auth})",
                    "pago": pago,
                    "nuevo_plan": dict(plan),
                    "evidencia_sql": evidencia_sql,
                    "comando_verificacion_psql": cmd_psql,
                    "latencia_tx_ms": lat_ms,
                    "traza_sql": pasos_tx,
                }
            )
        except Exception as exc:
            pg_conn.rollback()
            return self._send_json(
                {"ok": False, "error": decodificar_excepcion_pg(exc), "traza_sql": pasos_tx},
                HTTPStatus.BAD_REQUEST,
            )

    def _api_simular_fallo_acid(self, body: dict):
        """
        Demostración en vivo de Atomicidad y Consistencia (ACID) en PostgreSQL:
        1. Modifica temporalmente la suscripción del usuario dentro de una transacción abierta.
        2. Provoca deliberadamente una violación de integridad en el cobro de la pasarela.
        3. PostgreSQL aborta y ejecuta ROLLBACK, revirtiendo el cambio de plan automáticamente.
        """
        usuario_id = int(body.get("usuario_id", 1))
        tipo_fallo = str(body.get("tipo_fallo", "MONTO_NEGATIVO_CHECK")).upper()
        pg_conn = get_pg_conn()

        traza = []
        t0 = time.perf_counter()

        # 1. Leer estado inicial ANTES de la transacción
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT s.suscripcion_id, s.plan_id, p.nombre AS plan_nombre,
                       (SELECT COUNT(*) FROM pagos WHERE usuario_id = %s) AS total_pagos
                FROM suscripciones s
                INNER JOIN planes p ON s.plan_id = p.plan_id
                WHERE s.usuario_id = %s;
                """,
                (usuario_id, usuario_id),
            )
            estado_antes = dict(cur.fetchone())
        pg_conn.commit()

        plan_original_id = int(estado_antes["plan_id"])
        plan_temporal_id = 4 if plan_original_id != 4 else 1

        estado_en_vuelo = None
        error_capturado = ""
        codigo_sqlstate = ""

        # 2. Iniciar transacción que fallará a mitad de camino
        try:
            traza.append("BEGIN; -- Inicio de transacción atómica multi-tabla")
            with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "UPDATE suscripciones SET plan_id = %s WHERE usuario_id = %s;",
                    (plan_temporal_id, usuario_id),
                )
                traza.append(
                    f"Paso 1 [OK temporal]: UPDATE suscripciones SET plan_id = {plan_temporal_id} WHERE usuario_id = {usuario_id};"
                )

                cur.execute(
                    """
                    SELECT s.plan_id, p.nombre AS plan_nombre
                    FROM suscripciones s INNER JOIN planes p ON s.plan_id = p.plan_id
                    WHERE s.usuario_id = %s;
                    """,
                    (usuario_id,),
                )
                estado_en_vuelo = dict(cur.fetchone())
                traza.append(
                    f"Verificación intratransacción: el usuario aparece temporalmente en '{estado_en_vuelo['plan_nombre']}' (sin COMMIT)."
                )

                # Paso 2: Provocar fallo en tabla 'pagos'
                if tipo_fallo == "FK_USUARIO_INEXISTENTE":
                    traza.append(
                        "Paso 2 [FALLO SIMULADO]: INSERT INTO pagos con usuario_id=999999 (Violación de FOREIGN KEY)..."
                    )
                    cur.execute(
                        """
                        INSERT INTO pagos (suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion)
                        VALUES (%s, 999999, 19.99, 'USD', 'TARJETA_CREDITO', 'APROBADO', %s);
                        """,
                        (estado_antes["suscripcion_id"], f"AUTH-FK-ERR-{uuid.uuid4().hex[:6].upper()}"),
                    )
                elif tipo_fallo == "METODO_INVALIDO_CHECK":
                    traza.append(
                        "Paso 2 [FALLO SIMULADO]: INSERT INTO pagos con metodo_pago='CRIPTO_NO_AUTORIZADA' (Violación de CHECK)..."
                    )
                    cur.execute(
                        """
                        INSERT INTO pagos (suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion)
                        VALUES (%s, %s, 19.99, 'USD', 'CRIPTO_NO_AUTORIZADA', 'APROBADO', %s);
                        """,
                        (estado_antes["suscripcion_id"], usuario_id, f"AUTH-CHK-ERR-{uuid.uuid4().hex[:6].upper()}"),
                    )
                else:
                    traza.append(
                        "Paso 2 [FALLO SIMULADO]: INSERT INTO pagos con monto = -50.00 USD (Violación de CHECK monto > 0)..."
                    )
                    cur.execute(
                        """
                        INSERT INTO pagos (suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion)
                        VALUES (%s, %s, -50.00, 'USD', 'TARJETA_CREDITO', 'APROBADO', %s);
                        """,
                        (estado_antes["suscripcion_id"], usuario_id, f"AUTH-NEG-{uuid.uuid4().hex[:6].upper()}"),
                    )

            pg_conn.commit()
        except psycopg2.Error as pg_exc:
            codigo_sqlstate = getattr(pg_exc, "pgcode", "") or "23514"
            error_capturado = decodificar_excepcion_pg(pg_exc)
            pg_conn.rollback()
            traza.append(f"ERROR PostgreSQL [{codigo_sqlstate}]: {error_capturado}")
            traza.append("ROLLBACK; -- PostgreSQL revierte automáticamente el UPDATE de suscripciones")

        # 3. Verificar estado DESPUÉS del ROLLBACK
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT s.suscripcion_id, s.plan_id, p.nombre AS plan_nombre,
                       (SELECT COUNT(*) FROM pagos WHERE usuario_id = %s) AS total_pagos
                FROM suscripciones s
                INNER JOIN planes p ON s.plan_id = p.plan_id
                WHERE s.usuario_id = %s;
                """,
                (usuario_id, usuario_id),
            )
            estado_despues = dict(cur.fetchone())

        lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        integridad_intacta = (
            estado_antes["plan_id"] == estado_despues["plan_id"]
            and estado_antes["total_pagos"] == estado_despues["total_pagos"]
        )

        return self._send_json(
            {
                "ok": True,
                "acid_verificado": integridad_intacta,
                "sqlstate": codigo_sqlstate,
                "error_postgres": error_capturado,
                "estado_antes": estado_antes,
                "estado_en_vuelo_abortado": estado_en_vuelo,
                "estado_despues_rollback": estado_despues,
                "latencia_ms": lat_ms,
                "traza_transaccional": traza,
            }
        )

    def _api_analitica_ingresos(self):
        """Ejecuta reporte financiero analítico con 4 INNER JOINs + EXPLAIN en PostgreSQL."""
        pg_conn = get_pg_conn()
        sql_4_joins = """
            SELECT
                p.nombre AS plan,
                p.calidad_maxima,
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
            GROUP BY p.nombre, p.calidad_maxima, u.pais
            ORDER BY ingresos_totales_usd DESC;
        """
        t0 = time.perf_counter()
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql_4_joins)
            filas = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT
                    p.nombre AS plan,
                    COUNT(DISTINCT s.usuario_id) AS suscriptores,
                    COUNT(pg.pago_id) AS cobros,
                    SUM(pg.monto) AS ingresos_usd
                FROM pagos pg
                INNER JOIN suscripciones s ON pg.suscripcion_id = s.suscripcion_id
                INNER JOIN planes p ON s.plan_id = p.plan_id
                WHERE pg.estado_pago = 'APROBADO'
                GROUP BY p.plan_id, p.nombre
                ORDER BY ingresos_usd DESC;
                """
            )
            por_plan = [dict(r) for r in cur.fetchall()]

            cur.execute("EXPLAIN " + sql_4_joins)
            explain_plan = [list(r.values())[0] for r in cur.fetchall()]
        lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return self._send_json(
            {
                "ok": True,
                "latencia_ms": lat_ms,
                "resumen_por_plan": por_plan,
                "detalle_pais_plan": filas[:18],
                "explain_postgres": explain_plan,
            }
        )

    def _api_alta_suscriptor(self, body: dict):
        """
        Interfaz de Transaccionalidad Completa (Presentación 3):
        Registra un nuevo suscriptor + suscripción + pago aprobado en una transacción ACID en PostgreSQL,
        registra opcionalmente su primera reproducción activa en MongoDB, y devuelve la evidencia
        leída directamente de ambos motores tras el COMMIT.
        """
        nombre = str(body.get("nombre_completo") or "").strip()
        email = str(body.get("email") or "").strip().lower()
        pais = str(body.get("pais") or "Chile").strip()
        plan_id = int(body.get("plan_id") or 3)
        metodo_pago = str(body.get("metodo_pago") or "TARJETA_CREDITO").strip().upper()
        contenido_id = str(body.get("contenido_inicial_id") or "CNT-0001").strip().upper()
        dispositivo = str(body.get("dispositivo") or "SmartTV-Samsung").strip()

        if len(nombre) < 3:
            return self._send_json(
                {"ok": False, "error": "Ingresa un nombre completo válido (mínimo 3 caracteres)."},
                HTTPStatus.BAD_REQUEST,
            )
        if "@" not in email or "." not in email:
            return self._send_json(
                {"ok": False, "error": "Ingresa un correo electrónico válido."},
                HTTPStatus.BAD_REQUEST,
            )

        pg_conn = get_pg_conn()
        mongo_db = get_mongo_db()
        traza_sql = []
        t0 = time.perf_counter()

        try:
            traza_sql.append("BEGIN TRANSACTION ISOLATION LEVEL READ COMMITTED;")
            with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM planes WHERE plan_id = %s;", (plan_id,))
                plan = cur.fetchone()
                if not plan:
                    pg_conn.rollback()
                    return self._send_json({"ok": False, "error": "El plan seleccionado no existe."}, HTTPStatus.BAD_REQUEST)

                cur.execute("SELECT COALESCE(MAX(usuario_id), 0) + 1 AS next_uid FROM usuarios;")
                nuevo_uid = int(cur.fetchone()["next_uid"])

                cur.execute(
                    """
                    INSERT INTO usuarios (usuario_id, nombre_completo, email, pais, estado_cuenta)
                    VALUES (%s, %s, %s, %s, 'ACTIVO')
                    RETURNING usuario_id, nombre_completo, email, pais, fecha_registro, estado_cuenta;
                    """,
                    (nuevo_uid, nombre, email, pais),
                )
                usr_row = dict(cur.fetchone())
                traza_sql.append(
                    f"INSERT INTO usuarios (usuario_id={nuevo_uid}, nombre='{nombre}', email='{email}', pais='{pais}');"
                )

                # Sincronizar secuencia de suscripciones por seguridad tras cargas masivas con IDs explícitos
                cur.execute(
                    "SELECT setval(pg_get_serial_sequence('suscripciones', 'suscripcion_id'), COALESCE((SELECT MAX(suscripcion_id) FROM suscripciones), 1));"
                )
                cur.execute(
                    """
                    INSERT INTO suscripciones (usuario_id, plan_id, fecha_inicio, fecha_renovacion, renovacion_automatica, estado_suscripcion)
                    VALUES (%s, %s, CURRENT_DATE, CURRENT_DATE + INTERVAL '30 days', TRUE, 'VIGENTE')
                    RETURNING suscripcion_id, usuario_id, plan_id, fecha_inicio, fecha_renovacion, estado_suscripcion;
                    """,
                    (nuevo_uid, plan_id),
                )
                sub_row = dict(cur.fetchone())
                traza_sql.append(
                    f"INSERT INTO suscripciones (suscripcion_id={sub_row['suscripcion_id']}, usuario_id={nuevo_uid}, plan_id={plan_id});"
                )

                cod_auth = f"AUTH-P3-{uuid.uuid4().hex[:8].upper()}"
                cur.execute(
                    """
                    INSERT INTO pagos (suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion)
                    VALUES (%s, %s, %s, 'USD', %s, 'APROBADO', %s)
                    RETURNING pago_id, suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion, fecha_pago;
                    """,
                    (sub_row["suscripcion_id"], nuevo_uid, plan["precio_mensual"], metodo_pago, cod_auth),
                )
                pago_row = dict(cur.fetchone())
                traza_sql.append(
                    f"INSERT INTO pagos (pago_id={pago_row['pago_id']}, monto={plan['precio_mensual']}, metodo='{metodo_pago}', codigo='{cod_auth}');"
                )

                cur.execute(
                    "SELECT contenido_id, titulo, tipo, genero, duracion_total_seg FROM catalogo_contenidos WHERE contenido_id = %s;",
                    (contenido_id,),
                )
                meta_contenido = cur.fetchone()

            pg_conn.commit()
            traza_sql.append("COMMIT; -- Alta de cliente, suscripción y pago persistidos atómicamente en PostgreSQL")

            # Lectura independiente post-COMMIT como evidencia fehaciente en BD relacional
            with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT u.usuario_id, u.nombre_completo, u.email, u.pais, u.estado_cuenta,
                           s.suscripcion_id, s.estado_suscripcion, s.fecha_inicio, s.fecha_renovacion,
                           p.plan_id, p.nombre AS plan_nombre, p.calidad_maxima,
                           pg.pago_id, pg.monto, pg.moneda, pg.metodo_pago, pg.estado_pago, pg.codigo_autorizacion, pg.fecha_pago
                    FROM pagos pg
                    INNER JOIN suscripciones s ON pg.suscripcion_id = s.suscripcion_id
                    INNER JOIN planes p ON s.plan_id = p.plan_id
                    INNER JOIN usuarios u ON pg.usuario_id = u.usuario_id
                    WHERE pg.pago_id = %s;
                    """,
                    (pago_row["pago_id"],),
                )
                evidencia_sql = dict(cur.fetchone())

            # Registrar evento inicial de reproducción en MongoDB si se seleccionó un contenido válido
            evidencia_mongo = None
            if meta_contenido:
                dur = int(meta_contenido["duracion_total_seg"])
                seg_ini = min(420, max(60, dur // 8))
                pct_ini = round((seg_ini / max(1, dur)) * 100.0, 2)
                ahora_utc = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
                calidad_auto = "4K Ultra HD" if plan_id in (3, 4) else ("1080p Full HD" if plan_id == 2 else "720p HD")
                doc_inicial = {
                    "usuario_id": nuevo_uid,
                    "contenido_id": meta_contenido["contenido_id"],
                    "titulo_contenido": meta_contenido["titulo"],
                    "tipo": meta_contenido["tipo"],
                    "genero": meta_contenido["genero"],
                    "segundo_actual": seg_ini,
                    "duracion_total_seg": dur,
                    "porcentaje_avance": pct_ini,
                    "dispositivo": dispositivo,
                    "calidad_stream": calidad_auto,
                    "ultima_actualizacion": ahora_utc,
                }
                col_m = mongo_db["historial_reproducciones"]
                col_m.update_one(
                    {"usuario_id": nuevo_uid, "contenido_id": meta_contenido["contenido_id"]},
                    {"$set": doc_inicial},
                    upsert=True,
                )
                evidencia_mongo = col_m.find_one(
                    {"usuario_id": nuevo_uid, "contenido_id": meta_contenido["contenido_id"]},
                    {"_id": 0},
                )

            lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            cmd_psql = (
                f'docker exec -it streamlab-postgres psql -U streamlab_user -d streamlab_relacional '
                f'-c "SELECT u.usuario_id, u.nombre_completo, p.nombre AS plan, pg.pago_id, pg.monto, pg.codigo_autorizacion, pg.fecha_pago '
                f"FROM pagos pg JOIN suscripciones s ON pg.suscripcion_id=s.suscripcion_id "
                f"JOIN planes p ON s.plan_id=p.plan_id JOIN usuarios u ON pg.usuario_id=u.usuario_id "
                f"WHERE pg.pago_id = {pago_row['pago_id']};\""
            )
            cmd_mongo = (
                f'docker exec -it streamlab-mongo mongosh -u streamlab_admin -p streamlab_pass '
                f'--authenticationDatabase admin streamlab_nosql --eval '
                f'"db.historial_reproducciones.findOne({{usuario_id: {nuevo_uid}}}, {{_id: 0}})"'
            )

            return self._send_json(
                {
                    "ok": True,
                    "mensaje": f"Suscriptor #{nuevo_uid} ({nombre}) creado con pago aprobado {cod_auth}",
                    "usuario": usr_row,
                    "suscripcion": sub_row,
                    "pago": pago_row,
                    "evidencia_sql": evidencia_sql,
                    "evidencia_mongo": evidencia_mongo,
                    "comando_verificacion_psql": cmd_psql,
                    "comando_verificacion_mongosh": cmd_mongo,
                    "traza_sql": traza_sql,
                    "latencia_tx_ms": lat_ms,
                }
            )
        except Exception as exc:
            pg_conn.rollback()
            return self._send_json(
                {"ok": False, "error": decodificar_excepcion_pg(exc), "traza_sql": traza_sql},
                HTTPStatus.BAD_REQUEST,
            )

    def _api_dashboard_negocio(self):
        """
        Dashboard Ejecutivo de Negocio (Presentación 3):
        Consolida en tiempo real los indicadores comerciales de PostgreSQL (MRR, ingresos totales,
        ARPU, desglose por plan, país, método de pago y últimas transacciones almacenadas) junto con
        las métricas de consumo y engagement en MongoDB (Aggregation Pipeline sobre reproducciones).
        """
        pg_conn = get_pg_conn()
        mongo_db = get_mongo_db()

        t0_pg = time.perf_counter()
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM usuarios WHERE estado_cuenta = 'ACTIVO') AS usuarios_activos,
                    (SELECT COUNT(*) FROM suscripciones WHERE estado_suscripcion = 'VIGENTE') AS suscripciones_vigentes,
                    (SELECT COUNT(*) FROM pagos WHERE estado_pago = 'APROBADO') AS pagos_aprobados,
                    (SELECT COALESCE(SUM(monto), 0) FROM pagos WHERE estado_pago = 'APROBADO') AS ingresos_totales_usd,
                    (SELECT COALESCE(SUM(p.precio_mensual), 0)
                     FROM suscripciones s INNER JOIN planes p ON s.plan_id = p.plan_id
                     WHERE s.estado_suscripcion = 'VIGENTE') AS mrr_usd;
                """
            )
            kpis_pg = dict(cur.fetchone())
            u_act = max(1, int(kpis_pg["usuarios_activos"]))
            kpis_pg["arpu_usd"] = round(float(kpis_pg["mrr_usd"]) / u_act, 2)

            # 1. Ingresos y suscriptores por plan
            cur.execute(
                """
                SELECT
                    p.plan_id,
                    p.nombre AS plan,
                    p.precio_mensual,
                    COUNT(DISTINCT s.usuario_id) AS suscriptores,
                    COUNT(pg.pago_id) AS cobros,
                    COALESCE(SUM(pg.monto), 0) AS ingresos_usd
                FROM planes p
                LEFT JOIN suscripciones s ON p.plan_id = s.plan_id AND s.estado_suscripcion = 'VIGENTE'
                LEFT JOIN pagos pg ON s.suscripcion_id = pg.suscripcion_id AND pg.estado_pago = 'APROBADO'
                GROUP BY p.plan_id, p.nombre, p.precio_mensual
                ORDER BY ingresos_usd DESC;
                """
            )
            por_plan = [dict(r) for r in cur.fetchall()]

            # 2. Ingresos y clientes por país
            cur.execute(
                """
                SELECT
                    u.pais,
                    COUNT(DISTINCT u.usuario_id) AS usuarios,
                    COUNT(pg.pago_id) AS cobros,
                    COALESCE(SUM(pg.monto), 0) AS ingresos_usd
                FROM usuarios u
                INNER JOIN pagos pg ON u.usuario_id = pg.usuario_id
                WHERE pg.estado_pago = 'APROBADO'
                GROUP BY u.pais
                ORDER BY ingresos_usd DESC;
                """
            )
            por_pais = [dict(r) for r in cur.fetchall()]

            # 3. Mix por método de pago
            cur.execute(
                """
                SELECT
                    metodo_pago,
                    COUNT(pago_id) AS transacciones,
                    COALESCE(SUM(monto), 0) AS ingresos_usd
                FROM pagos
                WHERE estado_pago = 'APROBADO'
                GROUP BY metodo_pago
                ORDER BY ingresos_usd DESC;
                """
            )
            por_metodo = [dict(r) for r in cur.fetchall()]

            # 4. Últimas 12 transacciones almacenadas en PostgreSQL (recoge al instante el alta/cambio recién hecho)
            cur.execute(
                """
                SELECT
                    pg.pago_id,
                    pg.codigo_autorizacion,
                    pg.monto,
                    pg.moneda,
                    pg.metodo_pago,
                    pg.estado_pago,
                    pg.fecha_pago,
                    u.usuario_id,
                    u.nombre_completo,
                    u.email,
                    u.pais,
                    p.nombre AS plan_nombre
                FROM pagos pg
                INNER JOIN suscripciones s ON pg.suscripcion_id = s.suscripcion_id
                INNER JOIN planes p ON s.plan_id = p.plan_id
                INNER JOIN usuarios u ON pg.usuario_id = u.usuario_id
                ORDER BY pg.pago_id DESC
                LIMIT 12;
                """
            )
            ultimas_tx = [dict(r) for r in cur.fetchall()]
        lat_pg_ms = round((time.perf_counter() - t0_pg) * 1000.0, 2)

        # 5. Métricas de Engagement desde MongoDB (Aggregation Framework)
        t0_mg = time.perf_counter()
        col = mongo_db["historial_reproducciones"]
        total_streams = col.count_documents({})

        top_contenidos = list(
            col.aggregate(
                [
                    {
                        "$group": {
                            "_id": "$contenido_id",
                            "titulo": {"$first": "$titulo_contenido"},
                            "tipo": {"$first": "$tipo"},
                            "genero": {"$first": "$genero"},
                            "espectadores": {"$sum": 1},
                            "avance_promedio": {"$avg": "$porcentaje_avance"},
                        }
                    },
                    {"$sort": {"espectadores": -1}},
                    {"$limit": 6},
                ]
            )
        )
        for tc in top_contenidos:
            tc["contenido_id"] = tc.pop("_id")
            tc["avance_promedio"] = round(float(tc.get("avance_promedio") or 0), 1)

        por_dispositivo = list(
            col.aggregate(
                [
                    {"$group": {"_id": "$dispositivo", "streams": {"$sum": 1}}},
                    {"$sort": {"streams": -1}},
                ]
            )
        )
        for pd in por_dispositivo:
            pd["dispositivo"] = pd.pop("_id")

        ultimas_reproducciones = list(
            col.find({}, {"_id": 0}).sort("ultima_actualizacion", -1).limit(8)
        )
        lat_mg_ms = round((time.perf_counter() - t0_mg) * 1000.0, 2)

        return self._send_json(
            {
                "ok": True,
                "latencia_pg_ms": lat_pg_ms,
                "latencia_mongo_ms": lat_mg_ms,
                "kpis": {
                    **kpis_pg,
                    "reproducciones_activas_nosql": total_streams,
                },
                "por_plan": por_plan,
                "por_pais": por_pais,
                "por_metodo_pago": por_metodo,
                "ultimas_transacciones_bd": ultimas_tx,
                "engagement_nosql": {
                    "top_contenidos": top_contenidos,
                    "por_dispositivo": por_dispositivo,
                    "ultimas_reproducciones": ultimas_reproducciones,
                },
            }
        )

    def _api_ejecutar_benchmark(self, body: dict):
        """Ejecuta el benchmark completo en vivo desde el navegador y actualiza COMPARATIVA_STREAMLAB.md."""
        if not _benchmark_lock.acquire(blocking=False):
            return self._send_json(
                {"ok": False, "error": "Ya hay un benchmark ejecutándose en curso. Espera unos segundos."},
                HTTPStatus.CONFLICT,
            )

        try:
            num_usuarios = 1000
            num_eventos = max(1000, min(int(body.get("reproducciones", 10000)), 25000))
            num_lecturas = max(100, min(int(body.get("lecturas", 400)), 1000))
            num_rt = min(500, num_eventos)

            pg_conn = get_pg_conn()
            mongo_db = get_mongo_db()

            usuarios, suscripciones, pagos, catalogo, catalogo_dict = generar_datos_base(num_usuarios)
            eventos = generar_eventos_reproduccion(num_eventos, num_usuarios, catalogo_dict)

            res_poblado_pg = poblar_datos_transaccionales_pg(
                pg_conn, usuarios, suscripciones, pagos, catalogo
            )
            res_masiva_pg, res_masiva_mongo = benchmark_escritura_masiva(
                pg_conn, mongo_db, eventos
            )
            res_rt_pg, res_rt_mongo = benchmark_pulsos_tiempo_real(
                pg_conn, mongo_db, eventos[:num_rt]
            )
            res_lectura_pg, res_lectura_mongo = benchmark_lectura_continuar_viendo(
                pg_conn, mongo_db, num_usuarios, num_lecturas
            )
            res_acid_pg = benchmark_transaccional_join_pg(pg_conn, num_consultas=150)

            generar_archivo_comparativo(
                num_usuarios,
                num_eventos,
                num_lecturas,
                res_poblado_pg,
                res_masiva_pg,
                res_masiva_mongo,
                res_rt_pg,
                res_rt_mongo,
                res_lectura_pg,
                res_lectura_mongo,
                res_acid_pg,
            )

            return self._send_json(
                {
                    "ok": True,
                    "parametros": {
                        "usuarios": num_usuarios,
                        "reproducciones_lote": num_eventos,
                        "pulsos_tiempo_real": num_rt,
                        "lecturas_continuar_viendo": num_lecturas,
                    },
                    "resultados": {
                        "escritura_masiva": {
                            "postgres": res_masiva_pg,
                            "mongodb": res_masiva_mongo,
                            "speedup": round(res_masiva_mongo["ops_seg"] / max(res_masiva_pg["ops_seg"], 1e-6), 2),
                        },
                        "pulsos_tiempo_real": {
                            "postgres": res_rt_pg,
                            "mongodb": res_rt_mongo,
                            "speedup": round(res_rt_mongo["ops_seg"] / max(res_rt_pg["ops_seg"], 1e-6), 2),
                        },
                        "lectura_continuar_viendo": {
                            "postgres": res_lectura_pg,
                            "mongodb": res_lectura_mongo,
                            "speedup": round(res_lectura_mongo["ops_seg"] / max(res_lectura_pg["ops_seg"], 1e-6), 2),
                        },
                        "reporte_financiero_acid": {
                            "postgres": res_acid_pg,
                        },
                    },
                    "archivo_actualizado": "COMPARATIVA_STREAMLAB.md",
                }
            )
        finally:
            _benchmark_lock.release()


class ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    # En Windows, allow_reuse_address=True permite que dos procesos escuchen el mismo puerto;
    # desactivarlo en Windows garantiza que siempre responda una única instancia actualizada.
    allow_reuse_address = os.name != "nt"


def main():
    parser = argparse.ArgumentParser(
        description="Servidor Web Interactivo de StreamLab (PostgreSQL 16 + MongoDB 7.0)"
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host de escucha (por defecto: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8080, help="Puerto HTTP (por defecto: 8080)")
    parser.add_argument("--pg-port", type=int, default=5433, help="Puerto de PostgreSQL (por defecto: 5433)")
    parser.add_argument("--mongo-port", type=int, default=27017, help="Puerto de MongoDB (por defecto: 27017)")
    args = parser.parse_args()

    _app_cfg["pg_port"] = args.pg_port
    _app_cfg["mongo_port"] = args.mongo_port

    print("=" * 80)
    print(" STREAMLAB LIVE DEMO - ARQUITECTURA DE PERSISTENCIA POLÍGLOTA")
    print(" PostgreSQL 16 (ACID / JOINs)  +  MongoDB 7.0 (NoSQL / Sin JOINs)")
    print("=" * 80)

    inicializar_datos_si_vacio()

    server = ExclusiveThreadingHTTPServer((args.host, args.port), StreamLabHandler)
    url = f"http://{args.host}:{args.port}"
    print(f"\n[LISTO] Aplicación Web de StreamLab ejecutándose en: {url}")
    print("        Presiona Ctrl+C para detener el servidor.\n")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[Info] Deteniendo servidor StreamLab...")
    finally:
        server.server_close()
        if _pg_pool is not None:
            _pg_pool.closeall()
        if _mongo_client is not None:
            _mongo_client.close()


if __name__ == "__main__":
    main()
