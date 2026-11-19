# Contexto del Proyecto: StreamLab (Bases de Datos Avanzada)

## Objetivo
Comparar y levantar en entorno local (Docker Compose) un modelo de base de datos relacional y uno NoSQL para la plataforma de streaming "StreamLab", cumpliendo con los requerimientos del docente Carlos Sánchez.

## Integrantes
- Benjamín Aliaga
- Felipe Irribarra
- Leoniel Gutiérrez

## Tecnologías a Implementar en Local
1. **Base de Datos Relacional (ACID / Consistencia):** 
   - **Tecnología:** PostgreSQL.
   - **Propósito:** Almacenar usuarios, planes de suscripción y pasarela de pagos (modelo relacional con `JOINs`).
2. **Base de Datos NoSQL (AP / Disponibilidad y Escrituras Masivas):** 
   - **Tecnología:** Apache Cassandra (o MongoDB como alternativa local rápida).
   - **Propósito:** Almacenar el historial de reproducciones activas y marcas de tiempo (`partition_key` por `usuario_id` y `clustering_key` por `contenido_id`, sin `JOINs`).

## Requerimientos para el Viernes
- Archivo `docker-compose.yml` funcional en local.
- Scripts de inicialización y carga de datos de prueba.
- Cuadro comparativo de rendimiento y características (CAP, escalabilidad, arquitectura).
