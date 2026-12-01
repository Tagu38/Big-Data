# Informe Comparativo: Arquitectura Políglota StreamLab (Relacional vs NoSQL)

- **Asignatura:** Bases de Datos Avanzada
- **Docente:** Carlos Sánchez
- **Integrantes:**
  - Benjamín Aliaga
  - Felipe Irribarra
  - Leoniel Gutiérrez
- **Fecha de ejecución de pruebas:** 2026-11-27 19:57:28

---

## 1. Resumen Arquitectónico (Persistencia Políglota en StreamLab)

La plataforma de streaming **StreamLab** divide su persistencia en dos motores especializados levantados localmente mediante **Docker Compose**:

1. **PostgreSQL 16 (Relacional / ACID / CP):**
   - **Propósito:** Gestión de `usuarios`, `planes`, `suscripciones` y `pagos`.
   - **Justificación:** Un cobro duplicado, una suscripción sin usuario válido o un pago con monto inconsistente es inaceptable. PostgreSQL garantiza **atomicidad, consistencia, aislamiento y durabilidad (ACID)** junto con integridad referencial (`FOREIGN KEY`) y cruces analíticos mediante `JOINs`.
2. **MongoDB 7.0 (NoSQL Documental / Alta Disponibilidad y Escrituras Masivas):**
   - **Propósito:** Almacenar el `historial_reproducciones` activo y las marcas de tiempo (`segundo_actual`, `porcentaje_avance`, `ultima_actualizacion`) enviadas continuamente por los reproductores de video.
   - **Modelado de Claves (Equivalencia `partition_key` + `clustering_key`):**
     - Se implementó el índice compuesto único `{ usuario_id: 1, contenido_id: 1 }` y el índice de ordenamiento temporal `{ usuario_id: 1, ultima_actualizacion: -1 }`.
     - `usuario_id` actúa como **clave de partición (`partition_key` / Shard Key)** agrupando todos los eventos de un mismo suscriptor en una misma partición lógica, mientras que `contenido_id` actúa como **clave de agrupamiento (`clustering_key`)**, eliminando por completo la necesidad de `JOINs`.

---

## 2. Resultados Empíricos del Benchmark Local (Python + Docker)

Parámetros del experimento ejecutado con `benchmark_streamlab.py`:
- **Usuarios y Suscripciones activas en PostgreSQL:** `1,000` usuarios (`4,120` registros relacionales insertados en `0.475 s`).
- **Eventos de reproducción (`heartbeats` de marca de tiempo):** `20,000` actualizaciones.
- **Consultas de bandeja *"Continuar viendo"*:** `500` lecturas por `usuario_id`.

### 2.1. Tabla de Rendimiento Medido

| Escenario de Prueba | PostgreSQL 16 (Con `JOINs` / FK) | MongoDB 7.0 (Sin `JOINs` / Documento) | Comparativa / Ganador |
| :--- | :---: | :---: | :--- |
| **1. Escritura Masiva de Reproducciones** (`20,000` `UPSERTs` en lotes) | `5.100 s` (`3,921 ops/s` · `0.255 ms/op`) | `2.617 s` (`7,643 ops/s` · `0.131 ms/op`) | **MongoDB (1.95x)** en ingesta sin bloqueo de FKs |
| **2. Pulsos de Reproducción en Tiempo Real** (`1,000` actualizaciones 1 a 1) | `1.603 s` (`624 ops/s` · `1.602 ms/op`) | `0.549 s` (`1,821 ops/s` · `0.549 ms/op`) | **MongoDB (2.92x)** menor latencia por evento |
| **3. Lectura *"Continuar Viendo"*** (`500` consultas Top 10 por usuario) | `0.397 s` (`1,259 ops/s` · `0.793 ms/op`) | `0.302 s` (`1,655 ops/s` · `0.604 ms/op`) | **MongoDB (1.31x)** lectura directa sin `JOINs` |
| **4. Reporte Financiero Multi-Tabla (`4 JOINs`) + Validación ACID** | `0.807 s` (`248 queries/s` · `4.035 ms/query`) | *No aplica (requeriría `$lookup` costoso y sin FKs nativas)* | **PostgreSQL** (Integridad 100% + `ROLLBACK` verificado: `True`) |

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
| **Claves e Indexación Principal** | Claves primarias subrogadas (`SERIAL`/`INT`) + Claves Foráneas (`FOREIGN KEY`). | Clave compuesta de partición y agrupamiento: `(usuario_id, contenido_id)` + ordenamiento por `ultima_actualizacion DESC`. | Garantiza tiempo de búsqueda $O(\log N)$ o acceso directo a la partición del usuario para recuperar su segundo exacto de pausa. |
| **Ecosistema Analítico / Apache Spark** | Conexión vía **JDBC** (lectura particionada para reportes BI / Data Warehouse). | **Aggregation Framework** interno + **MongoDB Connector for Apache Spark** nativo sobre particiones/nodos secundarios. | Permite que **Apache Spark** lea el historial masivo como *DataFrames* en memoria para entrenar recomendaciones (*Spark MLlib*) sin frenar el streaming en vivo. |

---

## 4. Conclusiones para la Demostración

1. **Por qué NoSQL gana en el Historial de Reproducciones:**
   - Al desnormalizar los metadatos básicos del contenido dentro del documento de reproducción e indexar por `(usuario_id, contenido_id)`, el motor NoSQL actualiza la marca de tiempo (`segundo_actual`) sin verificar restricciones de clave foránea en múltiples tablas ni ejecutar `JOINs` al momento de mostrar la bandeja *"Continuar viendo"*.
2. **Por qué PostgreSQL es irremplazable en Usuarios y Pagos:**
   - Las operaciones de suscripción y facturación requieren consistencia inmediata (ACID), restricciones de dominio (`CHECK (monto > 0)`) e integridad referencial entre `usuarios`, `suscripciones`, `planes` y `pagos`. Además, los reportes financieros multi-tabla se resuelven en milisegundos gracias al optimizador relacional.
3. **Integración con Procesamiento Distribuido (Apache Spark):**
   - MongoDB actúa como capa de almacenamiento operacional de baja latencia y se integra de forma nativa mediante el **MongoDB Connector for Apache Spark**, permitiendo procesar millones de eventos de reproducción en memoria (*Spark DataFrames / MLlib*) para motores de recomendación sin degradar la experiencia de reproducción en vivo.
