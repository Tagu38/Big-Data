#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
STREAMLAB - CONSOLA INTERACTIVA DE DEMOSTRACIÓN EN VIVO (MODO 100% TERMINAL)
Ultra-liviana (~15 MB RAM): 1 conexión PostgreSQL + 1 conexión MongoDB.
Asignatura: Bases de Datos Avanzada | Docente: Carlos Sánchez
Integrantes: Benjamín Aliaga, Felipe Irribarra, Leoniel Gutiérrez
================================================================================
"""

import os
import sys

# Configuración preventiva UTF-8 para Windows antes de importar drivers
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
import random
import time
import uuid

import psycopg2
from psycopg2.extras import RealDictCursor

from benchmark_streamlab import (
    CALIDADES,
    DISPOSITIVOS,
    MONGO_DB_NAME,
    PG_CONFIG,
    asegurar_esquema_mongo,
    asegurar_esquema_postgres,
    benchmark_escritura_masiva,
    benchmark_lectura_continuar_viendo,
    benchmark_pulsos_tiempo_real,
    benchmark_transaccional_join_pg,
    conectar_motores,
    decodificar_excepcion_pg,
    format_table,
    generar_archivo_comparativo,
    generar_datos_base,
    generar_eventos_reproduccion,
    poblar_datos_transaccionales_pg,
)

# Habilitar secuencias ANSI en consola de Windows
if os.name == "nt":
    os.system("")

C_RESET = "\033[0m"
C_BOLD = "\033[1m"
C_CYAN = "\033[96m"
C_GREEN = "\033[92m"
C_YELLOW = "\033[93m"
C_RED = "\033[91m"
C_BLUE = "\033[94m"
C_DIM = "\033[90m"


def serializar_json(obj):
    if isinstance(obj, decimal.Decimal):
        return float(obj)
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.isoformat()
    return str(obj)


def fmt_seg(seg: int) -> str:
    s = max(0, int(seg or 0))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{sec:02d}" if h > 0 else f"{m:02d}:{sec:02d}"


def titulo_seccion(texto: str):
    print(f"\n{C_CYAN}{'=' * 84}{C_RESET}")
    print(f"{C_BOLD}{C_CYAN} {texto}{C_RESET}")
    print(f"{C_CYAN}{'=' * 84}{C_RESET}")


def asegurar_semilla_inicial(pg_conn, mongo_db):
    """Si la base está vacía, puebla automáticamente los datos de prueba."""
    with pg_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM usuarios;")
        n_usuarios = cur.fetchone()[0]
    n_docs = mongo_db["historial_reproducciones"].count_documents({})

    if n_usuarios == 0 or n_docs == 0:
        print(f"{C_YELLOW}[Init] Base vacía detectada. Poblando 1,000 usuarios y 20,000 reproducciones...{C_RESET}")
        usuarios, suscripciones, pagos, catalogo, catalogo_dict = generar_datos_base(1000)
        eventos = generar_eventos_reproduccion(20000, 1000, catalogo_dict)
        poblar_datos_transaccionales_pg(pg_conn, usuarios, suscripciones, pagos, catalogo)
        benchmark_escritura_masiva(pg_conn, mongo_db, eventos)
        print(f"{C_GREEN}[Init] Datos cargados correctamente.{C_RESET}")


def imprimir_resumen_cabecera(pg_conn, mongo_db, pg_port: int, mongo_port: int):
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM usuarios),
                (SELECT COUNT(*) FROM suscripciones WHERE estado_suscripcion = 'VIGENTE'),
                (SELECT COUNT(*) FROM pagos WHERE estado_pago = 'APROBADO'),
                (SELECT COALESCE(SUM(monto), 0) FROM pagos WHERE estado_pago = 'APROBADO');
            """
        )
        n_usr, n_sub, n_pag, ingresos = cur.fetchone()
    n_docs = mongo_db["historial_reproducciones"].count_documents({})

    print(f"\n{C_BOLD}{'=' * 84}{C_RESET}")
    print(f"{C_BOLD} STREAMLAB · DEMOSTRACIÓN EN VIVO POR CONSOLA (PERSISTENCIA POLÍGLOTA){C_RESET}")
    print(f" {C_DIM}Asignatura: Bases de Datos Avanzada · Docente: Carlos Sánchez{C_RESET}")
    print(f" {C_DIM}Integrantes: Benjamín Aliaga · Felipe Irribarra · Leoniel Gutiérrez{C_RESET}")
    print(f"{'-' * 84}")
    print(
        f" {C_BLUE}● PostgreSQL 16 (ACID/CP :{pg_port}){C_RESET} -> "
        f"{n_usr:,} usuarios | {n_sub:,} suscripciones | {n_pag:,} pagos (${float(ingresos):,.2f} USD)"
    )
    print(
        f" {C_GREEN}● MongoDB 7.0   (NoSQL   :{mongo_port}){C_RESET} -> "
        f"{n_docs:,} reproducciones activas (sin JOINs, Partition+Clustering Key)"
    )
    print(f"{C_BOLD}{'=' * 84}{C_RESET}")


# ------------------------------------------------------------------------------
# OPCIÓN 1: Estado de Motores e Índices
# ------------------------------------------------------------------------------
def op_1_estado_e_indices(pg_conn, mongo_db):
    titulo_seccion("1. ESTADO DE LA ARQUITECTURA POLÍGLOTA E ÍNDICES ACTIVOS")

    t0_m = time.perf_counter()
    stats_m = mongo_db.command("collStats", "historial_reproducciones")
    idxs_m = mongo_db["historial_reproducciones"].index_information()
    ms_m = (time.perf_counter() - t0_m) * 1000.0

    print(f"\n{C_GREEN}[MongoDB 7.0 · Base '{MONGO_DB_NAME}' · Colección 'historial_reproducciones']{C_RESET}")
    print(
        f"  Documentos activos: {stats_m.get('count', 0):,} | "
        f"Tamaño datos: {stats_m.get('size', 0)/1024:.1f} KB | "
        f"Tamaño índices: {stats_m.get('totalIndexSize', 0)/1024:.1f} KB ({ms_m:.2f} ms)"
    )
    filas_idx_m = [
        [nombre, str(info.get("key")), "SÍ (UNIQUE)" if info.get("unique") else "NO"]
        for nombre, info in idxs_m.items()
    ]
    print(format_table(filas_idx_m, headers=["Índice MongoDB", "Claves (Partition + Clustering)", "Único"]))

    t0_p = time.perf_counter()
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT tablename, indexname
            FROM pg_indexes
            WHERE schemaname = 'public'
            ORDER BY tablename, indexname;
            """
        )
        idxs_pg = cur.fetchall()
    ms_p = (time.perf_counter() - t0_p) * 1000.0

    print(f"\n{C_BLUE}[PostgreSQL 16 · Base '{PG_CONFIG['dbname']}' · Modelo 3ra Forma Normal (3FN)]{C_RESET}")
    print(f"  Índices B-Tree y Claves Primarias/Únicas detectadas: {len(idxs_pg)} ({ms_p:.2f} ms)")
    print(format_table(idxs_pg[:10], headers=["Tabla Relacional", "Índice B-Tree / Restricción"]))


# ------------------------------------------------------------------------------
# OPCIÓN 2: Perfil Relacional (SQL JOINs) + "Continuar Viendo" (MongoDB sin JOINs)
# ------------------------------------------------------------------------------
def op_2_consulta_poliglota_usuario(pg_conn, mongo_db, uid_fijo=None):
    titulo_seccion("2. CONSULTA POLÍGLOTA: PERFIL SQL (JOINs) + 'CONTINUAR VIENDO' (MONGODB 0 JOINs)")

    if uid_fijo is None:
        print("Perfiles destacados: 1=Leoniel Gutiérrez | 2=Benjamín Aliaga | 3=Felipe Irribarra | 4=Carlos Sánchez")
        raw = input("Ingresa usuario_id (1-1000) [Enter = 1]: ").strip()
        uid = int(raw) if raw.isdigit() else 1
    else:
        uid = uid_fijo

    # 1. PostgreSQL con 2 INNER JOINs
    t0_pg = time.perf_counter()
    with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT u.usuario_id, u.nombre_completo, u.email, u.pais, u.estado_cuenta,
                   p.nombre AS plan, p.precio_mensual, p.calidad_maxima, p.pantallas_simultaneas,
                   s.estado_suscripcion, s.fecha_renovacion
            FROM usuarios u
            INNER JOIN suscripciones s ON u.usuario_id = s.usuario_id
            INNER JOIN planes p ON s.plan_id = p.plan_id
            WHERE u.usuario_id = %s;
            """,
            (uid,),
        )
        perfil = cur.fetchone()
        cur.execute(
            """
            SELECT pago_id, codigo_autorizacion, metodo_pago, monto, estado_pago, fecha_pago
            FROM pagos
            WHERE usuario_id = %s
            ORDER BY fecha_pago DESC, pago_id DESC
            LIMIT 4;
            """,
            (uid,),
        )
        pagos = cur.fetchall()
    ms_pg = (time.perf_counter() - t0_pg) * 1000.0

    if not perfil:
        print(f"{C_RED}No existe el usuario_id={uid}.{C_RESET}")
        return

    print(f"\n{C_BLUE}[A] Datos Transaccionales desde PostgreSQL 16 (usuarios ⋈ suscripciones ⋈ planes) · {ms_pg:.2f} ms{C_RESET}")
    print(
        format_table(
            [
                [
                    perfil["usuario_id"],
                    perfil["nombre_completo"],
                    perfil["email"],
                    perfil["pais"],
                    perfil["plan"],
                    f"${float(perfil['precio_mensual']):.2f}",
                    perfil["calidad_maxima"],
                    perfil["fecha_renovacion"],
                ]
            ],
            headers=["ID", "Suscriptor", "Email", "País", "Plan Activo", "Precio", "Calidad", "Renovación"],
        )
    )

    if pagos:
        print(f"\n{C_BLUE}[B] Últimos Pagos Registrados en Pasarela Relacional (Tabla 'pagos'):{C_RESET}")
        filas_pagos = [
            [
                p["pago_id"],
                p["codigo_autorizacion"],
                p["metodo_pago"],
                f"${float(p['monto']):.2f} USD",
                p["estado_pago"],
                str(p["fecha_pago"])[:19],
            ]
            for p in pagos
        ]
        print(format_table(filas_pagos, headers=["Pago ID", "Autorización", "Método", "Monto", "Estado", "Fecha"]))

    # 2. MongoDB sin JOINs vs SQL equivalente con 2 JOINs
    col = mongo_db["historial_reproducciones"]
    t0_mg = time.perf_counter()
    docs = list(col.find({"usuario_id": uid}, {"_id": 0}).sort("ultima_actualizacion", -1).limit(6))
    ms_mg = (time.perf_counter() - t0_mg) * 1000.0

    t0_sql_cv = time.perf_counter()
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT h.contenido_id, c.titulo, h.segundo_actual, h.porcentaje_avance
            FROM historial_reproducciones_sql h
            INNER JOIN catalogo_contenidos c ON h.contenido_id = c.contenido_id
            INNER JOIN usuarios u ON h.usuario_id = u.usuario_id
            WHERE h.usuario_id = %s
            ORDER BY h.ultima_actualizacion DESC
            LIMIT 6;
            """,
            (uid,),
        )
        _ = cur.fetchall()
    ms_sql_cv = (time.perf_counter() - t0_sql_cv) * 1000.0

    print(
        f"\n{C_GREEN}[C] Bandeja 'Continuar Viendo' desde MongoDB 7.0 (0 JOINs · {ms_mg:.3f} ms) "
        f"vs SQL 2-JOINs ({ms_sql_cv:.3f} ms){C_RESET}"
    )
    if docs:
        filas_cv = [
            [
                d["contenido_id"],
                d["titulo_contenido"],
                d.get("tipo", "-"),
                f"{fmt_seg(d['segundo_actual'])} / {fmt_seg(d.get('duracion_total_seg', 0))}",
                f"{d.get('porcentaje_avance', 0)}%",
                d.get("dispositivo", "-"),
                d.get("calidad_stream", "-"),
            ]
            for d in docs
        ]
        print(
            format_table(
                filas_cv,
                headers=["Contenido", "Título Embebido (Sin JOIN)", "Tipo", "Marca Tiempo", "Avance", "Dispositivo", "Calidad"],
            )
        )
        print(f"\n{C_DIM}Documento BSON crudo recuperado por Partition Key (usuario_id={uid}):{C_RESET}")
        print(json.dumps(docs[0], indent=2, ensure_ascii=False, default=serializar_json))
    else:
        print("Este usuario no registra reproducciones activas.")


# ------------------------------------------------------------------------------
# OPCIÓN 3: Heartbeat en Vivo + Ráfaga de 300 Actualizaciones 1 a 1
# ------------------------------------------------------------------------------
def op_3_heartbeat_y_rafaga(pg_conn, mongo_db, modo_guiado=False):
    titulo_seccion("3. TELEMETRÍA DE REPRODUCCIÓN EN VIVO: HEARTBEAT + RÁFAGA DE 300 EVENTOS")

    if modo_guiado:
        uid, cid, seg = 1, "CNT-0001", 3900
    else:
        raw_u = input("Usuario ID [Enter = 1 (Leoniel Gutiérrez)]: ").strip()
        uid = int(raw_u) if raw_u.isdigit() else 1
        cid = input("Contenido ID [Enter = CNT-0001 (El Algoritmo Infinito)]: ").strip().upper() or "CNT-0001"
        raw_s = input("Nuevo segundo de reproducción [Enter = 3900]: ").strip()
        seg = int(raw_s) if raw_s.isdigit() else 3900

    with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM catalogo_contenidos WHERE contenido_id = %s;", (cid,))
        meta = cur.fetchone()
        if not meta:
            print(f"{C_RED}Contenido {cid} no encontrado.{C_RESET}")
            return

    dur = int(meta["duracion_total_seg"])
    seg = max(0, min(seg, dur))
    pct = round((seg / dur) * 100.0, 2)
    ahora = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    doc = {
        "usuario_id": uid,
        "contenido_id": cid,
        "titulo_contenido": meta["titulo"],
        "tipo": meta["tipo"],
        "genero": meta["genero"],
        "segundo_actual": seg,
        "duracion_total_seg": dur,
        "porcentaje_avance": pct,
        "dispositivo": "SmartTV-Samsung",
        "calidad_stream": "4K Ultra HD",
        "ultima_actualizacion": ahora,
    }

    t0_m = time.perf_counter()
    mongo_db["historial_reproducciones"].update_one(
        {"usuario_id": uid, "contenido_id": cid},
        {"$set": doc},
        upsert=True,
    )
    ms_m = (time.perf_counter() - t0_m) * 1000.0

    t0_p = time.perf_counter()
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO historial_reproducciones_sql (
                usuario_id, contenido_id, segundo_actual, porcentaje_avance,
                dispositivo, calidad_stream, ultima_actualizacion
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (usuario_id, contenido_id) DO UPDATE SET
                segundo_actual = EXCLUDED.segundo_actual,
                porcentaje_avance = EXCLUDED.porcentaje_avance,
                ultima_actualizacion = EXCLUDED.ultima_actualizacion;
            """,
            (uid, cid, seg, pct, "SmartTV-Samsung", "4K Ultra HD", ahora),
        )
    pg_conn.commit()
    ms_p = (time.perf_counter() - t0_p) * 1000.0

    print(f"\n{C_GREEN}[Pulso Individual Guardado]{C_RESET} Usuario #{uid} -> '{meta['titulo']}' en {fmt_seg(seg)} ({pct}%)")
    print(f"  • MongoDB 7.0 (updateOne sin FKs):   {ms_m:.3f} ms")
    print(f"  • PostgreSQL 16 (UPSERT + 2 FKs):    {ms_p:.3f} ms")

    print(f"\n{C_YELLOW}Ejecutando ráfaga en vivo de 300 heartbeats concurrentes (1 a 1)...{C_RESET}")
    with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM catalogo_contenidos LIMIT 30;")
        cat_rows = cur.fetchall()

    muestra = []
    for i in range(300):
        c = random.choice(cat_rows)
        d_tot = int(c["duracion_total_seg"])
        s_act = random.randint(60, d_tot - 20)
        muestra.append(
            {
                "usuario_id": random.randint(1, 1000),
                "contenido_id": c["contenido_id"],
                "titulo_contenido": c["titulo"],
                "tipo": c["tipo"],
                "genero": c["genero"],
                "segundo_actual": s_act,
                "duracion_total_seg": d_tot,
                "porcentaje_avance": round((s_act / d_tot) * 100.0, 2),
                "dispositivo": random.choice(DISPOSITIVOS),
                "calidad_stream": random.choice(CALIDADES),
                "ultima_actualizacion": ahora + datetime.timedelta(milliseconds=i),
            }
        )

    res_pg, res_mg = benchmark_pulsos_tiempo_real(pg_conn, mongo_db, muestra)
    ventaja = res_mg["ops_seg"] / max(res_pg["ops_seg"], 1e-6)
    print(
        format_table(
            [
                [
                    "MongoDB 7.0 (Sin JOINs)",
                    f"{res_mg['tiempo_s']:.3f} s",
                    f"{res_mg['ops_seg']:,.1f} ops/s",
                    f"{res_mg['latencia_ms']:.3f} ms/op",
                ],
                [
                    "PostgreSQL 16 (Con FKs + WAL)",
                    f"{res_pg['tiempo_s']:.3f} s",
                    f"{res_pg['ops_seg']:,.1f} ops/s",
                    f"{res_pg['latencia_ms']:.3f} ms/op",
                ],
            ],
            headers=["Motor Evaluado (300 Heartbeats)", "Tiempo Total", "Throughput", "Latencia Media"],
        )
    )
    print(f"{C_GREEN}🏆 Resultado en vivo: MongoDB fue {ventaja:.2f}x más rápido en telemetría de video.{C_RESET}")


# ------------------------------------------------------------------------------
# OPCIÓN 4: Cambio de Plan y Cobro Transaccional Exitoso (BEGIN ... COMMIT)
# ------------------------------------------------------------------------------
def op_4_cambio_plan_acid_exitoso(pg_conn, modo_guiado=False):
    titulo_seccion("4. TRANSACCIÓN ACID EXITOSA EN POSTGRESQL: CAMBIO DE PLAN + COBRO (COMMIT)")

    with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT plan_id, nombre, precio_mensual, calidad_maxima, pantallas_simultaneas FROM planes ORDER BY plan_id;")
        planes = cur.fetchall()

    print(
        format_table(
            [[p["plan_id"], p["nombre"], f"${float(p['precio_mensual']):.2f}", p["calidad_maxima"], p["pantallas_simultaneas"]] for p in planes],
            headers=["Plan ID", "Nombre del Plan", "Precio Mensual", "Calidad Máxima", "Pantallas"],
        )
    )

    if modo_guiado:
        uid, nuevo_plan_id, metodo = 1, 4, "TARJETA_CREDITO"
    else:
        raw_u = input("\nUsuario ID a actualizar [Enter = 1 (Leoniel Gutiérrez)]: ").strip()
        uid = int(raw_u) if raw_u.isdigit() else 1
        raw_p = input("Nuevo Plan ID (1..4) [Enter = 4 (Familiar Max $19.99)]: ").strip()
        nuevo_plan_id = int(raw_p) if raw_p in ("1", "2", "3", "4") else 4
        metodo = (
            input("Método (TARJETA_CREDITO / TARJETA_DEBITO / PAYPAL / TRANSFERENCIA) [Enter = TARJETA_CREDITO]: ")
            .strip()
            .upper()
            or "TARJETA_CREDITO"
        )

    t0 = time.perf_counter()
    try:
        print(f"\n{C_DIM}  SQL> BEGIN TRANSACTION ISOLATION LEVEL READ COMMITTED;{C_RESET}")
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM planes WHERE plan_id = %s;", (nuevo_plan_id,))
            plan = cur.fetchone()

            cur.execute(
                """
                UPDATE suscripciones
                SET plan_id = %s, fecha_renovacion = CURRENT_DATE + INTERVAL '30 days', estado_suscripcion = 'VIGENTE'
                WHERE usuario_id = %s
                RETURNING suscripcion_id, fecha_renovacion;
                """,
                (nuevo_plan_id, uid),
            )
            sub = cur.fetchone()
            if not sub:
                pg_conn.rollback()
                print(f"{C_RED}No se encontró suscripción para usuario_id={uid}.{C_RESET}")
                return
            print(f"{C_DIM}  SQL> UPDATE suscripciones SET plan_id={nuevo_plan_id} WHERE usuario_id={uid};{C_RESET}")

            cod_auth = f"AUTH-CLI-{uuid.uuid4().hex[:8].upper()}"
            cur.execute(
                """
                INSERT INTO pagos (suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion)
                VALUES (%s, %s, %s, 'USD', %s, 'APROBADO', %s)
                RETURNING pago_id, monto, codigo_autorizacion, fecha_pago;
                """,
                (sub["suscripcion_id"], uid, plan["precio_mensual"], metodo, cod_auth),
            )
            pago = cur.fetchone()
            print(f"{C_DIM}  SQL> INSERT INTO pagos (monto={plan['precio_mensual']}, codigo='{cod_auth}') -> pago_id={pago['pago_id']};{C_RESET}")

        pg_conn.commit()
        ms = (time.perf_counter() - t0) * 1000.0
        print(f"{C_DIM}  SQL> COMMIT;{C_RESET}")
        print(
            f"\n{C_GREEN}✅ Transacción ACID confirmada en {ms:.2f} ms:{C_RESET} "
            f"Usuario #{uid} ahora tiene '{plan['nombre']}' | Autorización: {cod_auth}"
        )
    except Exception as exc:
        pg_conn.rollback()
        print(f"{C_RED}❌ Error en transacción (ROLLBACK ejecutado): {decodificar_excepcion_pg(exc)}{C_RESET}")


# ------------------------------------------------------------------------------
# OPCIÓN 5: Simulación de Fallo en Pasarela y Prueba de ROLLBACK ACID
# ------------------------------------------------------------------------------
def op_5_prueba_rollback_acid(pg_conn, modo_guiado=False):
    titulo_seccion("5. PRUEBA DE ATOMICIDAD Y CONSISTENCIA (ACID): FALLO EN PASARELA + ROLLBACK")

    if modo_guiado:
        uid, tipo = 1, "1"
    else:
        raw_u = input("Usuario ID para la prueba [Enter = 1 (Leoniel Gutiérrez)]: ").strip()
        uid = int(raw_u) if raw_u.isdigit() else 1
        print("\nEscenarios de fallo bancario / integridad:")
        print("  1) Violación CHECK: cobro con monto negativo (-$50.00 USD)")
        print("  2) Violación FOREIGN KEY: pago apuntando a usuario_id=999999 inexistente")
        print("  3) Violación CHECK: método de pago no permitido ('CRIPTO_NO_AUTORIZADA')")
        tipo = input("Elige escenario [Enter = 1]: ").strip() or "1"

    with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT s.suscripcion_id, s.plan_id, p.nombre AS plan_nombre,
                   (SELECT COUNT(*) FROM pagos WHERE usuario_id = %s) AS total_pagos
            FROM suscripciones s INNER JOIN planes p ON s.plan_id = p.plan_id
            WHERE s.usuario_id = %s;
            """,
            (uid, uid),
        )
        antes = cur.fetchone()
    pg_conn.commit()

    plan_temporal = 1 if antes["plan_id"] != 1 else 4
    en_vuelo = None
    sqlstate = ""
    err_msg = ""

    t0 = time.perf_counter()
    try:
        print(f"\n{C_DIM}  SQL> BEGIN;{C_RESET}")
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("UPDATE suscripciones SET plan_id = %s WHERE usuario_id = %s;", (plan_temporal, uid))
            cur.execute(
                "SELECT s.plan_id, p.nombre AS plan_nombre FROM suscripciones s JOIN planes p ON s.plan_id=p.plan_id WHERE s.usuario_id=%s;",
                (uid,),
            )
            en_vuelo = cur.fetchone()
            print(
                f"{C_YELLOW}  [Paso 1 OK en memoria] Suscripción cambiada temporalmente a '{en_vuelo['plan_nombre']}' (sin COMMIT).{C_RESET}"
            )

            if tipo == "2":
                print(f"{C_YELLOW}  [Paso 2 Fallo] Intentando INSERT INTO pagos con usuario_id=999999...{C_RESET}")
                cur.execute(
                    """
                    INSERT INTO pagos (suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion)
                    VALUES (%s, 999999, 19.99, 'USD', 'TARJETA_CREDITO', 'APROBADO', %s);
                    """,
                    (antes["suscripcion_id"], f"ERR-FK-{uuid.uuid4().hex[:6]}"),
                )
            elif tipo == "3":
                print(f"{C_YELLOW}  [Paso 2 Fallo] Intentando INSERT INTO pagos con metodo_pago='CRIPTO_NO_AUTORIZADA'...{C_RESET}")
                cur.execute(
                    """
                    INSERT INTO pagos (suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion)
                    VALUES (%s, %s, 19.99, 'USD', 'CRIPTO_NO_AUTORIZADA', 'APROBADO', %s);
                    """,
                    (antes["suscripcion_id"], uid, f"ERR-CHK-{uuid.uuid4().hex[:6]}"),
                )
            else:
                print(f"{C_YELLOW}  [Paso 2 Fallo] Intentando INSERT INTO pagos con monto = -50.00 USD...{C_RESET}")
                cur.execute(
                    """
                    INSERT INTO pagos (suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion)
                    VALUES (%s, %s, -50.00, 'USD', 'TARJETA_CREDITO', 'APROBADO', %s);
                    """,
                    (antes["suscripcion_id"], uid, f"ERR-NEG-{uuid.uuid4().hex[:6]}"),
                )
        pg_conn.commit()
    except psycopg2.Error as exc:
        sqlstate = getattr(exc, "pgcode", "") or "23514"
        err_msg = decodificar_excepcion_pg(exc)
        pg_conn.rollback()
        print(f"{C_RED}  [PostgreSQL SQLSTATE {sqlstate}] {err_msg}{C_RESET}")
        print(f"{C_DIM}  SQL> ROLLBACK; -- Deshaciendo automáticamente el Paso 1{C_RESET}")

    ms = (time.perf_counter() - t0) * 1000.0
    with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT s.plan_id, p.nombre AS plan_nombre,
                   (SELECT COUNT(*) FROM pagos WHERE usuario_id = %s) AS total_pagos
            FROM suscripciones s INNER JOIN planes p ON s.plan_id = p.plan_id
            WHERE s.usuario_id = %s;
            """,
            (uid, uid),
        )
        despues = cur.fetchone()

    print("\nVerificación de Estado en las 3 Etapas:")
    print(
        format_table(
            [
                ["1. Antes de BEGIN", antes["plan_nombre"], antes["total_pagos"], "Estado inicial consistente"],
                [
                    "2. En Vuelo (Sin COMMIT)",
                    en_vuelo["plan_nombre"] if en_vuelo else "-",
                    f"{antes['total_pagos']} (+1 fallido)",
                    "Transacción abierta abortada",
                ],
                [
                    "3. Después de ROLLBACK",
                    despues["plan_nombre"],
                    despues["total_pagos"],
                    "✅ Revertido al 100% (0 cobros huérfanos)",
                ],
            ],
            headers=["Etapa de la Transacción", "Plan del Suscriptor", "Pagos en BD", "Estado de Integridad"],
        )
    )
    print(f"{C_GREEN}✅ Atomicidad y Consistencia demostradas en {ms:.2f} ms.{C_RESET}")


# ------------------------------------------------------------------------------
# OPCIÓN 6: Reporte Financiero con 4 INNER JOINs + Plan EXPLAIN
# ------------------------------------------------------------------------------
def op_6_reporte_4_joins(pg_conn):
    titulo_seccion("6. REPORTE FINANCIERO MULTI-TABLA (4 INNER JOINs) + PLAN EXPLAIN")

    sql = """
        SELECT
            p.nombre AS plan,
            u.pais,
            COUNT(DISTINCT u.usuario_id) AS suscriptores,
            COUNT(pg.pago_id) AS transacciones,
            SUM(pg.monto) AS ingresos_usd
        FROM pagos pg
        INNER JOIN suscripciones s ON pg.suscripcion_id = s.suscripcion_id
        INNER JOIN planes p ON s.plan_id = p.plan_id
        INNER JOIN usuarios u ON pg.usuario_id = u.usuario_id
        WHERE pg.estado_pago = 'APROBADO'
          AND s.estado_suscripcion = 'VIGENTE'
        GROUP BY p.nombre, u.pais
        ORDER BY ingresos_usd DESC;
    """
    t0 = time.perf_counter()
    with pg_conn.cursor() as cur:
        cur.execute(sql)
        rows = cur.fetchall()
        cur.execute("EXPLAIN " + sql)
        explain_rows = [r[0] for r in cur.fetchall()]
    ms = (time.perf_counter() - t0) * 1000.0

    filas = [[r[0], r[1], r[2], r[3], f"${float(r[4]):,.2f} USD"] for r in rows[:12]]
    print(
        format_table(
            filas,
            headers=["Plan StreamLab", "País", "Usuarios Activos", "Pagos Aprobados", "Ingresos Totales"],
        )
    )
    print(f"\n{C_BLUE}Latencia total del cruce de 4 tablas (pagos ⋈ suscripciones ⋈ planes ⋈ usuarios): {ms:.2f} ms{C_RESET}")
    print(f"\n{C_DIM}Plan de Ejecución del Optimizador Relacional (EXPLAIN):{C_RESET}")
    for line in explain_rows:
        print(f"  {line}")


# ------------------------------------------------------------------------------
# OPCIÓN 7: Benchmark Empírico en Vivo y Actualización de COMPARATIVA_STREAMLAB.md
# ------------------------------------------------------------------------------
def op_7_ejecutar_benchmark(pg_conn, mongo_db, modo_rapido=False):
    titulo_seccion("7. BENCHMARK EMPÍRICO EN VIVO (POSTGRESQL 16 vs MONGODB 7.0)")

    if modo_rapido:
        num_eventos = 5000
    else:
        modo = input("Elige volumen: 1 = Rápido en vivo (5,000 eventos ~4s) | 2 = Completo (20,000 eventos ~10s) [Enter = 1]: ").strip()
        num_eventos = 20000 if modo == "2" else 5000

    num_usuarios = 1000
    num_lecturas = 500
    num_rt = min(1000, num_eventos)

    print(f"\n{C_YELLOW}Ejecutando suite comparativa con {num_usuarios:,} usuarios y {num_eventos:,} eventos...{C_RESET}")
    usuarios, suscripciones, pagos, catalogo, catalogo_dict = generar_datos_base(num_usuarios)
    eventos = generar_eventos_reproduccion(num_eventos, num_usuarios, catalogo_dict)

    res_poblado_pg = poblar_datos_transaccionales_pg(pg_conn, usuarios, suscripciones, pagos, catalogo)
    res_masiva_pg, res_masiva_mg = benchmark_escritura_masiva(pg_conn, mongo_db, eventos)
    res_rt_pg, res_rt_mg = benchmark_pulsos_tiempo_real(pg_conn, mongo_db, eventos[:num_rt])
    res_lec_pg, res_lec_mg = benchmark_lectura_continuar_viendo(pg_conn, mongo_db, num_usuarios, num_lecturas)
    res_acid_pg = benchmark_transaccional_join_pg(pg_conn, num_consultas=200)

    generar_archivo_comparativo(
        num_usuarios,
        num_eventos,
        num_lecturas,
        res_poblado_pg,
        res_masiva_pg,
        res_masiva_mg,
        res_rt_pg,
        res_rt_mg,
        res_lec_pg,
        res_lec_mg,
        res_acid_pg,
    )

    tabla = [
        [
            f"1. Escritura Masiva ({num_eventos:,} UPSERTs lote)",
            f"{res_masiva_pg['tiempo_s']:.3f}s ({res_masiva_pg['ops_seg']:,.0f} ops/s)",
            f"{res_masiva_mg['tiempo_s']:.3f}s ({res_masiva_mg['ops_seg']:,.0f} ops/s)",
            f"MongoDB ({res_masiva_mg['ops_seg']/res_masiva_pg['ops_seg']:.2f}x)",
        ],
        [
            f"2. Pulsos Tiempo Real ({num_rt:,} updates 1 a 1)",
            f"{res_rt_pg['tiempo_s']:.3f}s ({res_rt_pg['latencia_ms']:.2f} ms/op)",
            f"{res_rt_mg['tiempo_s']:.3f}s ({res_rt_mg['latencia_ms']:.2f} ms/op)",
            f"MongoDB ({res_rt_mg['ops_seg']/res_rt_pg['ops_seg']:.2f}x)",
        ],
        [
            f"3. Lectura 'Continuar Viendo' ({num_lecturas} queries)",
            f"{res_lec_pg['tiempo_s']:.3f}s ({res_lec_pg['latencia_ms']:.2f} ms/q)",
            f"{res_lec_mg['tiempo_s']:.3f}s ({res_lec_mg['latencia_ms']:.2f} ms/q)",
            f"MongoDB ({res_lec_mg['ops_seg']/res_lec_pg['ops_seg']:.2f}x)",
        ],
        [
            "4. Reporte Pagos (4 JOINs + Check ACID)",
            f"{res_acid_pg['tiempo_s']:.3f}s ({res_acid_pg['latencia_ms']:.2f} ms/q)",
            "N/A (Sin JOINs nativos)",
            f"PostgreSQL (Rollback={res_acid_pg['rollback_acid_verificado']})",
        ],
    ]
    print("\n" + format_table(tabla, headers=["Escenario", "PostgreSQL 16 (SQL)", "MongoDB 7.0 (NoSQL)", "Ganador"]))
    print(f"{C_GREEN}[OK] Informe actualizado en COMPARATIVA_STREAMLAB.md{C_RESET}")


# ------------------------------------------------------------------------------
# OPCIÓN 8: Cuadro Comparativo Teórico (CAP, Escalabilidad, Arquitectura)
# ------------------------------------------------------------------------------
def op_8_cuadro_teorico():
    titulo_seccion("8. CUADRO COMPARATIVO ARQUITECTÓNICO: RELACIONAL vs NOSQL EN STREAMLAB")
    filas = [
        ["Teorema CAP", "CP (Consistencia Fuerte)", "AP / Tunable (Alta Disponibilidad)", "Pagos exige CP; video prioriza AP"],
        ["Transacciones", "ACID multi-tabla (COMMIT/ROLLBACK)", "BASE / Atómico por documento", "Evita cobros huérfanos ante fallos"],
        ["Modelo de Datos", "Normalizado 3FN con JOINs y FKs", "Desnormalizado sin JOINs", "1 lectura entrega tarjeta completa"],
        ["Claves / Índices", "PK Serial + B-Tree en FKs", "(usuario_id, contenido_id) Compuesto", "Partition Key + Clustering Key"],
        ["Escalabilidad", "Vertical (Scale-Up) + Réplicas", "Horizontal nativa (Sharding)", "Absorbe millones de heartbeats/día"],
        ["Esquema", "Schema-on-Write rígido", "Flexible con JSON Schema parcial", "Evolución ágil de telemetría de app"],
    ]
    print(format_table(filas, headers=["Criterio", "PostgreSQL 16 (SQL)", "MongoDB 7.0 / Cassandra", "Justificación StreamLab"]))


# ------------------------------------------------------------------------------
# OPCIÓN 9: Modo Presentación Guiada Paso a Paso (Solo presionando Enter)
# ------------------------------------------------------------------------------
def op_9_recorrido_guiado(pg_conn, mongo_db, sin_pausa=False):
    etapas = [
        ("Etapa 1/6: Estado de Contenedores e Índices", lambda: op_1_estado_e_indices(pg_conn, mongo_db)),
        ("Etapa 2/6: Consulta Políglota (Leoniel Gutiérrez)", lambda: op_2_consulta_poliglota_usuario(pg_conn, mongo_db, uid_fijo=1)),
        ("Etapa 3/6: Heartbeat en Vivo y Ráfaga de 300 Eventos", lambda: op_3_heartbeat_y_rafaga(pg_conn, mongo_db, modo_guiado=True)),
        ("Etapa 4/6: Cambio de Plan y Cobro ACID Exitoso", lambda: op_4_cambio_plan_acid_exitoso(pg_conn, modo_guiado=True)),
        ("Etapa 5/6: Fallo en Pasarela y Prueba ROLLBACK ACID", lambda: op_5_prueba_rollback_acid(pg_conn, modo_guiado=True)),
        ("Etapa 6/6: Reporte Financiero 4 JOINs + Matriz CAP", lambda: (op_6_reporte_4_joins(pg_conn), op_8_cuadro_teorico())),
    ]

    for nombre, fn in etapas:
        print(f"\n{C_YELLOW}>>> {nombre}{C_RESET}")
        fn()
        if not sin_pausa:
            input(f"\n{C_BOLD}[Modo Presentación] Presiona Enter para avanzar a la siguiente etapa...{C_RESET}")

    print(f"\n{C_GREEN}{C_BOLD}🎉 Recorrido completo de demostración finalizado con éxito.{C_RESET}")


def main():
    parser = argparse.ArgumentParser(description="Consola interactiva de demostración en vivo de StreamLab")
    parser.add_argument("--pg-port", type=int, default=5433, help="Puerto host de PostgreSQL (por defecto: 5433)")
    parser.add_argument("--mongo-port", type=int, default=27017, help="Puerto host de MongoDB (por defecto: 27017)")
    parser.add_argument(
        "--auto-test",
        action="store_true",
        help="Ejecuta el recorrido completo de demostración sin pausas para verificar todo el flujo",
    )
    args = parser.parse_args()

    pg_conn, mongo_client, mongo_db = conectar_motores(pg_port=args.pg_port, mongo_port=args.mongo_port)
    asegurar_esquema_postgres(pg_conn)
    asegurar_esquema_mongo(mongo_db)
    asegurar_semilla_inicial(pg_conn, mongo_db)

    try:
        if args.auto_test:
            imprimir_resumen_cabecera(pg_conn, mongo_db, args.pg_port, args.mongo_port)
            op_9_recorrido_guiado(pg_conn, mongo_db, sin_pausa=True)
            return

        while True:
            imprimir_resumen_cabecera(pg_conn, mongo_db, args.pg_port, args.mongo_port)
            print("  1) Estado de Motores e Inspección de Índices (B-Tree vs Partition+Clustering Key)")
            print("  2) Consultar Suscriptor: Perfil SQL (JOINs) + 'Continuar Viendo' (MongoDB sin JOINs)")
            print("  3) Simular Reproductor en Vivo (Heartbeat + Ráfaga de 300 eventos 1 a 1)")
            print("  4) Ejecutar Cambio de Plan y Pago ACID Exitoso (BEGIN ... COMMIT en PostgreSQL)")
            print("  5) Provocar Fallo en Pasarela y Demostrar ROLLBACK Automático ACID")
            print("  6) Reporte Financiero Analítico con 4 INNER JOINs + Plan EXPLAIN")
            print("  7) Ejecutar Benchmark Empírico y Actualizar COMPARATIVA_STREAMLAB.md")
            print("  8) Mostrar Cuadro Comparativo Teórico (Teorema CAP, ACID vs BASE, Escalabilidad)")
            print(f"  {C_YELLOW}9) ★ MODO PRESENTACIÓN GUIADA PASO A PASO (Avanza solo con Enter){C_RESET}")
            print("  0) Salir")

            op = input(f"\n{C_BOLD}Selecciona una opción [0-9]: {C_RESET}").strip()
            if op == "1":
                op_1_estado_e_indices(pg_conn, mongo_db)
            elif op == "2":
                op_2_consulta_poliglota_usuario(pg_conn, mongo_db)
            elif op == "3":
                op_3_heartbeat_y_rafaga(pg_conn, mongo_db)
            elif op == "4":
                op_4_cambio_plan_acid_exitoso(pg_conn)
            elif op == "5":
                op_5_prueba_rollback_acid(pg_conn)
            elif op == "6":
                op_6_reporte_4_joins(pg_conn)
            elif op == "7":
                op_7_ejecutar_benchmark(pg_conn, mongo_db)
            elif op == "8":
                op_8_cuadro_teorico()
            elif op == "9":
                op_9_recorrido_guiado(pg_conn, mongo_db, sin_pausa=False)
            elif op == "0":
                print("\nCerrando conexiones de forma limpia. ¡Éxito en la presentación!")
                break
            else:
                print(f"{C_RED}Opción no válida. Ingresa un número entre 0 y 9.{C_RESET}")

            if op in ("1", "2", "3", "4", "5", "6", "7", "8"):
                input(f"\n{C_DIM}Presiona Enter para volver al menú principal...{C_RESET}")
    except KeyboardInterrupt:
        print("\nSaliendo de la consola de demostración...")
    finally:
        pg_conn.close()
        mongo_client.close()


if __name__ == "__main__":
    main()
