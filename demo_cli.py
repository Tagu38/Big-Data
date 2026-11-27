#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
STREAMLAB - CONSOLA INTERACTIVA DE DEMOSTRACIÓN EN VIVO (CLI)
Permite ejecutar consultas y pruebas en vivo frente al docente desde terminal.
Asignatura: Bases de Datos Avanzada | Docente: Carlos Sánchez
Integrantes: Benjamín Aliaga, Felipe Irribarra, Leoniel Gutiérrez
================================================================================
"""

import datetime
import json
import time
import uuid

from psycopg2.extras import RealDictCursor

from benchmark_streamlab import (
    asegurar_esquema_mongo,
    asegurar_esquema_postgres,
    benchmark_pulsos_tiempo_real,
    conectar_motores,
    decodificar_excepcion_pg,
    format_table,
)


def serializar_json(obj):
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.isoformat()
    return str(obj)


def opcion_1_perfil_y_continuar_viendo(pg_conn, mongo_db):
    raw = input("\nIngresa el usuario_id a consultar [Enter = 1 (Leoniel Gutiérrez)]: ").strip()
    uid = int(raw) if raw.isdigit() else 1

    print("\n--- [1A] PostgreSQL 16: Perfil + Suscripción + Plan (2 INNER JOINs) ---")
    t0 = time.perf_counter()
    with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT u.usuario_id, u.nombre_completo, u.email, u.pais,
                   p.nombre AS plan, p.precio_mensual, p.calidad_maxima, s.estado_suscripcion
            FROM usuarios u
            INNER JOIN suscripciones s ON u.usuario_id = s.usuario_id
            INNER JOIN planes p ON s.plan_id = p.plan_id
            WHERE u.usuario_id = %s;
            """,
            (uid,),
        )
        perfil = cur.fetchone()
    ms_pg = (time.perf_counter() - t0) * 1000.0

    if not perfil:
        print(f"No existe el usuario_id={uid}. Ejecuta primero: python benchmark_streamlab.py")
        return

    print(
        format_table(
            [
                [
                    perfil["usuario_id"],
                    perfil["nombre_completo"],
                    perfil["pais"],
                    perfil["plan"],
                    f"${float(perfil['precio_mensual']):.2f}",
                    perfil["calidad_maxima"],
                    perfil["estado_suscripcion"],
                ]
            ],
            headers=["ID", "Nombre", "País", "Plan", "Precio", "Calidad", "Estado"],
        )
    )
    print(f"Latencia SQL (con JOINs): {ms_pg:.3f} ms")

    print("\n--- [1B] MongoDB 7.0: Bandeja 'Continuar Viendo' (0 JOINs, Índice Compuesto) ---")
    col = mongo_db["historial_reproducciones"]
    t0_mg = time.perf_counter()
    docs = list(
        col.find({"usuario_id": uid}, {"_id": 0}).sort("ultima_actualizacion", -1).limit(5)
    )
    ms_mg = (time.perf_counter() - t0_mg) * 1000.0

    if docs:
        filas = [
            [
                d["contenido_id"],
                d["titulo_contenido"],
                d.get("tipo", "-"),
                f"{d['segundo_actual']}s / {d.get('duracion_total_seg', 0)}s",
                f"{d.get('porcentaje_avance', 0)}%",
                d.get("dispositivo", "-"),
            ]
            for d in docs
        ]
        print(
            format_table(
                filas,
                headers=["Contenido ID", "Título Desnormalizado", "Tipo", "Progreso", "%", "Dispositivo"],
            )
        )
        print(f"Latencia MongoDB (0 JOINs): {ms_mg:.3f} ms")
        print("\nPrimer documento BSON crudo almacenado en MongoDB:")
        print(json.dumps(docs[0], indent=2, ensure_ascii=False, default=serializar_json))
    else:
        print("Sin reproducciones registradas para este usuario.")


def opcion_2_heartbeat_en_vivo(pg_conn, mongo_db):
    raw_u = input("\nUsuario ID [Enter = 1]: ").strip()
    uid = int(raw_u) if raw_u.isdigit() else 1
    cid = input("Contenido ID [Enter = CNT-0001]: ").strip().upper() or "CNT-0001"
    raw_s = input("Nuevo segundo de reproducción [Enter = 2450]: ").strip()
    seg = int(raw_s) if raw_s.isdigit() else 2450

    with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM catalogo_contenidos WHERE contenido_id = %s;", (cid,))
        meta = cur.fetchone()
    if not meta:
        print(f"El contenido {cid} no existe en el catálogo.")
        return

    dur = int(meta["duracion_total_seg"])
    seg = min(seg, dur)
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

    print(f"\n[OK] Marca actualizada para ({uid}, '{cid}') -> {seg}s ({pct}%)")
    print(f"  • MongoDB updateOne (sin FKs ni JOINs): {ms_m:.3f} ms")
    print(f"  • PostgreSQL UPSERT (2 FKs + COMMIT):   {ms_p:.3f} ms")


def opcion_3_prueba_rollback_acid(pg_conn):
    uid = 1
    print("\n--- Demostración de Atomicidad y Consistencia (ACID) en PostgreSQL ---")
    with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT s.suscripcion_id, s.plan_id, p.nombre AS plan_nombre,
                   (SELECT COUNT(*) FROM pagos WHERE usuario_id = %s) AS pagos_totales
            FROM suscripciones s INNER JOIN planes p ON s.plan_id = p.plan_id
            WHERE s.usuario_id = %s;
            """,
            (uid, uid),
        )
        antes = cur.fetchone()
    pg_conn.commit()
    print(f"1. Estado ANTES: Plan='{antes['plan_nombre']}' | Pagos registrados={antes['pagos_totales']}")

    nuevo_plan = 4 if antes["plan_id"] != 4 else 1
    try:
        with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
            print(f"2. Ejecutando UPDATE suscripciones SET plan_id={nuevo_plan} dentro de transacción abierta...")
            cur.execute("UPDATE suscripciones SET plan_id = %s WHERE usuario_id = %s;", (nuevo_plan, uid))
            print("3. Intentando INSERT INTO pagos con monto negativo (-50.00 USD) para provocar fallo...")
            cur.execute(
                """
                INSERT INTO pagos (suscripcion_id, usuario_id, monto, moneda, metodo_pago, estado_pago, codigo_autorizacion)
                VALUES (%s, %s, -50.00, 'USD', 'TARJETA_CREDITO', 'APROBADO', %s);
                """,
                (antes["suscripcion_id"], uid, f"ERR-{uuid.uuid4().hex[:6]}"),
            )
        pg_conn.commit()
    except Exception as exc:
        pg_conn.rollback()
        print(f"4. [ERROR CAPTURADO EN POSTGRESQL]: {decodificar_excepcion_pg(exc)}")
        print("5. Ejecutando ROLLBACK automático...")

    with pg_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT s.plan_id, p.nombre AS plan_nombre,
                   (SELECT COUNT(*) FROM pagos WHERE usuario_id = %s) AS pagos_totales
            FROM suscripciones s INNER JOIN planes p ON s.plan_id = p.plan_id
            WHERE s.usuario_id = %s;
            """,
            (uid, uid),
        )
        despues = cur.fetchone()
    print(f"6. Estado DESPUÉS del ROLLBACK: Plan='{despues['plan_nombre']}' | Pagos={despues['pagos_totales']}")
    print("   -> Integridad 100% preservada (el cambio de plan se deshizo y no quedaron cobros corruptos).")


def opcion_4_reporte_financiero_4joins(pg_conn):
    print("\n--- Reporte Financiero Analítico con 4 INNER JOINs en PostgreSQL ---")
    t0 = time.perf_counter()
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT p.nombre AS plan, u.pais, COUNT(DISTINCT u.usuario_id) AS usuarios,
                   COUNT(pg.pago_id) AS pagos, SUM(pg.monto) AS ingresos_usd
            FROM pagos pg
            INNER JOIN suscripciones s ON pg.suscripcion_id = s.suscripcion_id
            INNER JOIN planes p ON s.plan_id = p.plan_id
            INNER JOIN usuarios u ON pg.usuario_id = u.usuario_id
            WHERE pg.estado_pago = 'APROBADO'
            GROUP BY p.nombre, u.pais
            ORDER BY ingresos_usd DESC
            LIMIT 10;
            """
        )
        rows = cur.fetchall()
    ms = (time.perf_counter() - t0) * 1000.0
    tabla = [[r[0], r[1], r[2], r[3], f"${float(r[4]):,.2f} USD"] for r in rows]
    print(format_table(tabla, headers=["Plan", "País", "Suscriptores", "Pagos", "Ingresos Totales"]))
    print(f"Tiempo de consulta (4 INNER JOINs + GROUP BY): {ms:.3f} ms")


def opcion_5_inspeccionar_indices(pg_conn, mongo_db):
    print("\n--- Índices Compuestos en MongoDB (Partition Key + Clustering Key) ---")
    for name, info in mongo_db["historial_reproducciones"].index_information().items():
        print(f"  • {name}: keys={info.get('key')} | unique={info.get('unique', False)}")

    print("\n--- Índices Relacionales B-Tree en PostgreSQL ---")
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT tablename, indexname FROM pg_indexes WHERE schemaname='public' ORDER BY tablename, indexname;"
        )
        for tbl, idx in cur.fetchall():
            print(f"  • {tbl}.{idx}")


def main():
    pg_conn, mongo_client, mongo_db = conectar_motores()
    asegurar_esquema_postgres(pg_conn)
    asegurar_esquema_mongo(mongo_db)

    try:
        while True:
            print("\n" + "=" * 72)
            print(" STREAMLAB - MENÚ INTERACTIVO DE DEMOSTRACIÓN EN VIVO")
            print("=" * 72)
            print("  1) Consultar Suscriptor (SQL JOINs) + 'Continuar Viendo' (MongoDB sin JOINs)")
            print("  2) Simular avance de reproducción en vivo (Heartbeat MongoDB vs SQL)")
            print("  3) Demostrar fallo de pago y ROLLBACK ACID en PostgreSQL")
            print("  4) Ejecutar Reporte Financiero con 4 INNER JOINs (PostgreSQL)")
            print("  5) Inspeccionar Índices Compuestos (Partition/Clustering Key) y B-Tree")
            print("  0) Salir")
            op = input("\nSelecciona una opción: ").strip()

            if op == "1":
                opcion_1_perfil_y_continuar_viendo(pg_conn, mongo_db)
            elif op == "2":
                opcion_2_heartbeat_en_vivo(pg_conn, mongo_db)
            elif op == "3":
                opcion_3_prueba_rollback_acid(pg_conn)
            elif op == "4":
                opcion_4_reporte_financiero_4joins(pg_conn)
            elif op == "5":
                opcion_5_inspeccionar_indices(pg_conn, mongo_db)
            elif op == "0":
                break
            else:
                print("Opción no válida.")
    finally:
        pg_conn.close()
        mongo_client.close()


if __name__ == "__main__":
    main()
