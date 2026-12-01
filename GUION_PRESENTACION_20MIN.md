# Guion Completo de Exposición (20 Minutos) — Proyecto StreamLab

- **Asignatura:** Bases de Datos Avanzada
- **Docente:** Carlos Sánchez
- **Integrantes:**
  1. **Benjamín Aliaga** (~6.5 min)
  2. **Felipe Irribarra** (~7.0 min)
  3. **Leoniel Gutiérrez** (~6.5 min)
- **Duración total estimada:** **20 minutos** (14–15 min de exposición hablada + 5–6 min de ejecución e interpretación en vivo en consola).

---

## Preparación Previa (2 minutos antes de empezar a exponer)

1. Dejar una ventana de **PowerShell / Windows Terminal** abierta con letra grande (`Ctrl` + rueda del mouse, tamaño 16–18 pt para que se lea desde el fondo de la sala).
2. Ejecutar antes de pasar adelante:
   ```powershell
   cd "C:\Users\leoni\Downloads\Universidad\Big Data\Proyecto_01"
   docker compose up -d
   docker compose ps
   ```
3. Dejar escrito (o ejecutar al iniciar el Bloque 2):
   ```powershell
   python demo_cli.py
   ```
4. Tener abierto al lado en el editor (solo como apoyo visual rápido si el profesor pregunta por código): `docker-compose.yml`, `init-db/postgres/01_schema.sql`, `init-db/mongo/01_init.js` y `COMPARATIVA_STREAMLAB.md`.

---

## Cronograma Resumen de los 20 Minutos

| Bloque | Tiempo | Duración | Responsable Sugerido | Contenido Principal |
| :--- | :---: | :---: | :--- | :--- |
| **1. Contexto y Arquitectura** | `00:00 – 03:30` | 3.5 min | **Benjamín Aliaga** | Problema de negocio en *StreamLab*, por qué un solo motor no basta, arquitectura de Persistencia Políglota y orquestación en Docker Compose. |
| **2. Modelado 3FN vs NoSQL e Índices** | `03:30 – 07:30` | 4.0 min | **Felipe Irribarra** | Esquema relacional en PostgreSQL 16 (3FN, FKs, CHECKs) vs modelo desnormalizado en MongoDB 7.0 (`Partition Key` + `Clustering Key`) + **Demo Consola Opción `1`**. |
| **3. Demo en Vivo: NoSQL y Telemetría** | `07:30 – 11:30` | 4.0 min | **Felipe Irribarra** | **Demo Consola Opciones `2` y `3`**: lectura políglota de suscriptor, documento BSON sin `JOINs` y ráfaga en vivo de 300 *heartbeats* 1 a 1. |
| **4. Demo en Vivo: Pagos ACID y 4 JOINs** | `11:30 – 16:00` | 4.5 min | **Leoniel Gutiérrez** | **Demo Consola Opciones `4`, `5` y `6`**: cobro `COMMIT`, simulación de fallo bancario con `ROLLBACK` automático y reporte financiero con `4 INNER JOINs` + `EXPLAIN`. |
| **5. Benchmark, Teorema CAP y Cierre** | `16:00 – 20:00` | 4.0 min | **Benjamín + Leoniel** | **Demo Consola Opciones `7` y `8`**: análisis de métricas con `20,000` eventos, Teorema CAP (`CP` vs `AP`), escalabilidad horizontal vs vertical y conclusiones. |

---

# GUION PALABRA POR PALABRA Y ACCIONES EN PANTALLA

---

## BLOQUE 1: Introducción, Caso de Negocio y Arquitectura Políglota (`00:00 – 03:30`)
**Expositor: Benjamín Aliaga**

### [00:00 – 01:30] Saludo y Planteamiento del Problema
> **Benjamín:**
> "Buenas tardes profesor Carlos Sánchez y compañeros. Nosotros somos Benjamín Aliaga, Felipe Irribarra y Leoniel Gutiérrez, y hoy vamos a presentar e implementar en vivo la arquitectura de datos para **StreamLab**, una plataforma de streaming de video bajo demanda.
>
> Cuando analizamos cómo funciona realmente una plataforma como Netflix, Disney+ o en nuestro caso **StreamLab**, nos damos cuenta de que intentar resolver todo el sistema con una única base de datos genera un cuello de botella arquitectónico grave. ¿Por qué? Porque dentro de la misma plataforma conviven **dos naturalezas de datos completamente opuestas**:
>
> 1. Por un lado, tenemos el **núcleo comercial y financiero**: el registro de usuarios, el catálogo de planes de suscripción, el estado contractual de cada cuenta y la pasarela de pagos. Aquí el volumen de escritura es moderado —un usuario paga una vez al mes o cambia de plan ocasionalmente—, pero la **exigencia de consistencia es absoluta**: no podemos permitir jamás un cobro duplicado, un pago huérfano sin usuario, ni que a un cliente se le active el plan Premium si su tarjeta fue rechazada.
> 2. Por otro lado, tenemos la **telemetría de reproducción en vivo**: cada vez que miles de usuarios están viendo una película o serie desde un SmartTV, consola o teléfono, el reproductor envía cada pocos segundos un pulso o *heartbeat* actualizando el segundo exacto de reproducción (`segundo_actual`) y el porcentaje de avance. Además, cada vez que un usuario abre la aplicación, espera ver su bandeja de *'Continuar viendo'* en menos de un par de milisegundos."

### [01:30 – 03:30] Solución: Persistencia Políglota en Docker Compose
> *[QUÉ MOSTRAR EN PANTALLA: Mostrar brevemente `docker compose ps` en terminal o el archivo `docker-compose.yml`]*

> **Benjamín:**
> "Si metemos esos millones de *heartbeats* de reproducción en el mismo motor relacional normalizado donde procesamos los pagos, cada actualización de segundo obligaría al motor a validar claves foráneas, generar bloqueos de fila y escribir transacciones pesadas, degradando incluso la pasarela de cobros.
>
> Por eso implementamos una arquitectura de **Persistencia Políglota** orquestada localmente con **Docker Compose** sobre una red aislada llamada `streamlab-net`, compuesta por dos motores especializados:
>
> - **Primero, PostgreSQL 16 (`streamlab-postgres`)**: nuestro motor relacional **ACID** y clasificado como **CP** frente al Teorema CAP. Aquí residen `usuarios`, `planes`, `suscripciones` y `pagos`, aprovechando la integridad referencial y los cruces analíticos mediante `JOINs`. Como detalle práctico de despliegue, mapeamos el puerto `5433` del host hacia el `5432` del contenedor para convivir limpiamente en cualquier computador que ya tenga un PostgreSQL nativo instalado.
> - **Segundo, MongoDB 7.0 (`streamlab-mongo`)** en el puerto `27017`: nuestro motor NoSQL documental orientado a **escrituras masivas de baja latencia y alta disponibilidad**, donde almacenamos el `historial_reproducciones` de forma desnormalizada y **sin `JOINs`**.
>
> Ambos contenedores cuentan con volúmenes persistentes y `healthchecks` automáticos (`pg_isready` en PostgreSQL y `db.adminCommand('ping')` en MongoDB) para garantizar que la capa de aplicación en Python solo opere cuando ambos motores están saludables. Le doy el pase a Felipe para revisar el diseño de esquemas e índices y comenzar la demostración en consola."

---

## BLOQUE 2: Diseño de Datos (3FN vs Desnormalizado) e Indexación (`03:30 – 07:30`)
**Expositor: Felipe Irribarra**

### [03:30 – 05:30] Contraste de Modelado: 3FN con `JOINs` vs Documento con Clave Compuesta
> **Felipe:**
> "Gracias Benjamín. Antes de ejecutar las consultas en vivo, quiero explicar la decisión clave de modelado que tomamos en ambos motores.
>
> En **PostgreSQL** (`01_schema.sql`), diseñamos el modelo comercial estrictamente en **Tercera Forma Normal (3FN)**:
> - Separamos `planes`, `usuarios`, `suscripciones` y `pagos`, evitando cualquier redundancia de precios o nombres de planes.
> - Aplicamos restricciones de dominio a nivel de motor: por ejemplo, `CHECK (monto > 0)` en pagos, `UNIQUE` en `email` y `codigo_autorizacion`, y claves foráneas con `ON DELETE RESTRICT` para que sea físicamente imposible borrar un plan o una suscripción que tenga historial contable asociado.
> - Además, para que nuestra comparativa de rendimiento fuera **100% científica y en igualdad de condiciones**, creamos también en PostgreSQL las tablas de control `catalogo_contenidos` e `historial_reproducciones_sql` con sus dos claves foráneas. Así podemos medir en esta misma máquina cuánto cuesta exactamente hacer *heartbeats* y lecturas con `JOINs` en SQL versus hacerlos sin `JOINs` en NoSQL.
>
> En cambio, en **MongoDB** (`01_init.js`), aplicamos el principio fundamental del diseño NoSQL: **modelar en torno al patrón de consulta, no en torno a las entidades**.
> Cuando el usuario abre StreamLab y pide su bandeja *'Continuar viendo'*, necesita el título del contenido, el tipo, el segundo donde quedó, el porcentaje de avance y el dispositivo. En lugar de repartir eso en tres tablas y hacer `JOINs`, guardamos un **documento BSON desnormalizado** por cada par usuario-contenido activo.
>
> Y para cumplir con el patrón de particionamiento de bases NoSQL de gran escala como Cassandra o MongoDB Sharded, definimos dos índices compuestos estratégicos:
> 1. `idx_partition_usuario_clustering_contenido`: un índice **único** sobre `{ usuario_id: 1, contenido_id: 1 }`. Aquí `usuario_id` cumple el rol de **Partition Key (o Shard Key)**, asegurando que todas las reproducciones de un mismo suscriptor vivan juntas en la misma partición lógica, mientras que `contenido_id` actúa como **Clustering Key**, identificando de forma única cada película o serie vista por ese usuario.
> 2. `idx_usuario_ultima_actualizacion_desc`: sobre `{ usuario_id: 1, ultima_actualizacion: -1 }`, que permite traer las últimas reproducciones ordenadas de más reciente a más antigua directamente desde el árbol del índice en menos de 1 milisegundo."

### [05:30 – 07:30] Arranque de Consola en Vivo — Opción `1` (Estado e Índices)
> *[ACCIÓN EN CONSOLA: Ejecutar `python demo_cli.py`, mostrar el encabezado con los dos motores activos, escribir `1` y presionar `Enter`]*

> **Felipe:**
> "Vamos a verlo corriendo en vivo en nuestra consola interactiva. Al abrir `demo_cli.py`, vemos en la cabecera ambos contenedores conectados en tiempo real: PostgreSQL con `1,000` usuarios activos, `1,000` suscripciones vigentes y más de `2,000` pagos aprobados; y MongoDB con más de `19,000` documentos de reproducción activos.
>
> Al seleccionar la **Opción 1**, consultamos directamente los metadatos internos de ambos motores:
> - Arriba vemos MongoDB reportando la colección `historial_reproducciones`, el peso en kilobytes de los datos e índices, y exactamente nuestros dos índices compuestos activos: la clave única `(usuario_id, contenido_id)` y el índice de ordenamiento temporal `(usuario_id, ultima_actualizacion)`.
> - Y abajo vemos el catálogo `pg_indexes` de PostgreSQL con los **15 índices B-Tree** que respaldan las claves primarias, unicidad de códigos de pago y claves foráneas para acelerar los `JOINs`."

---

## BLOQUE 3: Demostración en Vivo Parte 1 — Lectura Políglota y Ráfaga de Heartbeats (`07:30 – 11:30`)
**Expositor: Felipe Irribarra**

### [07:30 – 09:30] Opción `2`: Cómo la App Combina SQL + NoSQL para un Suscriptor
> *[ACCIÓN EN CONSOLA: Presionar `Enter` para volver al menú, elegir `2` + `Enter`, y luego `Enter` para consultar al usuario `1` (o probar también el usuario `4`, Carlos Sánchez)]*

> **Felipe:**
> "Ahora pasemos a la **Opción 2** para demostrar cómo trabaja la persistencia políglota cuando un usuario inicia sesión en StreamLab. Vamos a consultar el perfil `#1` (también tenemos precargados los perfiles del equipo y el `#4` con su nombre, profesor, por si quiere que consultemos otro ID).
>
> Fíjense en las tres secciones que acaban de responder en pocos milisegundos:
> - En **[A] y [B]**, PostgreSQL ejecutó un `INNER JOIN` entre `usuarios`, `suscripciones` y `planes` junto con sus últimos cobros aprobados en la tabla `pagos`. Aquí obtenemos certeza transaccional de que su suscripción está `VIGENTE`, su calidad contratada es `4K Ultra HD + HDR` y vemos cada código de autorización bancaria.
> - En **[C]**, para construir la bandeja *'Continuar Viendo'*, la plataforma **no toca PostgreSQL**: va directo a MongoDB filtrando por `usuario_id = 1` sin ningún `JOIN`. Observen abajo el documento BSON crudo: ya trae embebido `titulo_contenido`, `tipo`, `segundo_actual`, `porcentaje_avance`, `dispositivo` y `calidad_stream`.
> - Si miramos los tiempos medidos ahí mismo en consola, MongoDB resolvió la bandeja sin `JOINs` en alrededor de **1 a 1.5 milisegundos**, superando la consulta SQL equivalente que tuvo que cruzar tres tablas."

### [09:30 – 11:30] Opción `3`: Avance de Video y Ráfaga de 300 Heartbeats Concurrentes
> *[ACCIÓN EN CONSOLA: Volver al menú, elegir `3` + `Enter`, presionar `Enter` en los valores sugeridos para disparar el pulso individual y la ráfaga de 300 heartbeats en vivo]*

> **Felipe:**
> "Pero donde la diferencia arquitectónica se vuelve dramática es en la **escritura continua de marcas de tiempo**, que vamos a probar ahora con la **Opción 3**.
>
> Primero simulamos que el usuario avanza en la película *'El Algoritmo Infinito'* hasta el segundo `3,900` (`01:05:00`, `54.17%` de avance), y enseguida lanzamos una **ráfaga en vivo de 300 *heartbeats* individuales uno a uno**, simulando cientos de reproductores reportando su segundo actual al servidor.
>
> Miren la tabla que acaba de terminar en pantalla:
> - **MongoDB 7.0** completó las 300 actualizaciones en cerca de **0.18 a 0.25 segundos** (~`1,600 ops/seg`, apenas **`0.5 ms` por operación**).
> - **PostgreSQL 16** tardó casi **3 veces más** (~`0.55 segundos`, **`1.8 ms` por operación**).
>
> ¿Por qué ocurre esta diferencia de casi **3x** en la misma máquina? Porque en PostgreSQL, cada `UPSERT` individual debe: (1) verificar en dos índices externos que el `usuario_id` y el `contenido_id` existan como claves foráneas, (2) crear una nueva versión de fila por su arquitectura **MVCC**, y (3) forzar la escritura del registro de transacción (`WAL`) a disco en el `COMMIT`. En cambio, MongoDB localiza el documento en memoria por `{ usuario_id, contenido_id }` y sobreescribe el entero `segundo_actual` directamente en caché de WiredTiger sin validar tablas externas.
>
> Ahora le paso la palabra a Leoniel para demostrar el escenario inverso: por qué en la pasarela de pagos PostgreSQL es insustituible."

---

## BLOQUE 4: Etapa Final Tecnológica — Interfaz Transaccional, Evidencia en BD y Dashboard de Negocio (`11:30 – 16:00`)
**Expositor: Leoniel Gutiérrez**

### [11:30 – 13:15] Pestaña 1: Interfaz de Transaccionalidad y Evidencia Post-`COMMIT` + Prueba `ROLLBACK`
> *[ACCIÓN EN PANTALLA: En `http://127.0.0.1:8080` (Pestaña 1: Interfaz de Transaccionalidad), hacer clic en **"💳 Registrar Suscripción + Procesar Pago ACID + Guardar en BD"** y señalar a la derecha el panel de Evidencia Directa en Base de Datos; luego presionar **"🧪 Provocar Fallo en Mitad de Transacción y Verificar ROLLBACK"**]*

> **Leoniel:**
> "Gracias Felipe. Como cierre tecnológico del proyecto para esta tercera entrega, construimos una **Interfaz Web de Transaccionalidad** conectada mediante un *pool* acotado de conexiones a ambos motores, junto con un **Dashboard Ejecutivo de Negocio en vivo**.
>
> En la **Pestaña 1**, registramos el alta comercial completa de un nuevo cliente: elegimos país, plan contratado, método de pago y su primera película a reproducir. Al presionar **Registrar Suscripción y Pago ACID**, nuestro servidor abre un bloque `BEGIN TRANSACTION ISOLATION LEVEL READ COMMITTED` en PostgreSQL 16, inserta secuencialmente en `usuarios`, `suscripciones` y `pagos` generando un código de autorización único (`AUTH-P3-*`), confirma con `COMMIT`, e inicializa su marcador de video en MongoDB.
>
> Miren a la derecha el **Panel de Evidencia Directa Persistida en Base de Datos**: inmediatamente después del `COMMIT`, el sistema ejecuta un `SELECT` independiente cruzando las cuatro tablas y un `findOne()` en MongoDB, mostrándonos las llaves primarias reales recién creadas (`usuario_id`, `suscripcion_id`, `pago_id`), la hora exacta del servidor y el comando `psql` de auditoría.
>
> Y si justo debajo disparamos la **Prueba de Fallo Bancario (`-$50.00 USD`)**, vemos las tres etapas (**Antes → En Vuelo → Después de `ROLLBACK`**): PostgreSQL intercepta la violación con `SQLSTATE 23514` y revierte automáticamente el cambio previo de suscripción con **cero cobros huérfanos**."

### [13:15 – 16:00] Pestaña 2: Dashboard Ejecutivo de Negocio Recogiendo la Transacción Almacenada
> *[ACCIÓN EN PANTALLA: Hacer clic en el botón verde **"📊 Abrir Dashboard de Negocio y Ver Esta Transacción Reflejada →"** (Pestaña 2). Señalar el banner verde, los 5 KPIs, la Fila #1 marcada como `★ NUEVA EN BD` y bajar hacia los 4 gráficos visuales]*

> **Leoniel:**
> "Ahora pasemos al **Dashboard Ejecutivo del Negocio** en la **Pestaña 2** para responder la pregunta clave de gestión: **¿cómo va el negocio de StreamLab en este instante y cómo impactó la transacción que acabamos de guardar?**
>
> Fíjense arriba: el Dashboard consulta en vivo ambos motores y **recoge automáticamente desde PostgreSQL la transacción que acabamos de almacenar**:
> 1. Vemos actualizarse al instante los **5 KPIs ejecutivos**: los **Ingresos Totales Aprobados**, el **Ingreso Mensual Recurrente (MRR)** de la cartera vigente, el total de **Suscriptores Activos** (que acaba de subir en `+1`), el **Ticket Promedio Mensual (ARPU)** y el total de **Streams Activos en MongoDB**.
> 2. En la tabla central —ordenada por `pago_id DESC`— aparece en la **Fila #1 con la etiqueta `★ NUEVA EN BD`** exactamente el cliente, plan, país, monto y código de autorización que acabamos de registrar hace unos segundos.
> 3. Y más abajo, el Dashboard cruza ambos mundos en **4 gráficos ejecutivos**: desde **PostgreSQL** obtenemos la participación de ingresos por Plan, la recaudación geográfica por País y el mix de medios de pago; y desde **MongoDB** ejecutamos un *Aggregation Pipeline* sin `JOINs` para visualizar el **Top de Contenidos con mayor audiencia**, el porcentaje promedio de avance y los dispositivos preferidos por los usuarios."

---

## BLOQUE 5: Benchmark de 20,000 Eventos, Teorema CAP y Conclusiones (`16:00 – 20:00`)
**Expositores: Benjamín Aliaga (Benchmark + CAP) y Leoniel Gutiérrez (Cierre)**

### [16:00 – 18:00] Resultados Empíricos a Escala (`20,000` Eventos) y Cuadro Teórico CAP
> *[ACCIÓN EN CONSOLA: Volver al menú y elegir `8` + `Enter` para dejar proyectado el Cuadro Comparativo en consola (o mostrar `COMPARATIVA_STREAMLAB.md` / Opción `7` si el profesor desea correr el benchmark completo en vivo)]*

> **Benjamín:**
> "Para consolidar toda la evidencia empírica, ejecutamos nuestra suite completa de benchmark (`benchmark_streamlab.py`) con **1,000 usuarios, 4,120 registros transaccionales y 20,000 eventos de reproducción**, cuyos resultados quedaron documentados en `COMPARATIVA_STREAMLAB.md`:
>
> - **En ingesta masiva por lotes (20,000 `UPSERTs`)**: MongoDB alcanzó **~7,600 a 8,900 operaciones/segundo** frente a **~3,900 a 4,100 ops/seg** en PostgreSQL, logrando el **doble de throughput (~2x)**.
> - **En pulsos de tiempo real uno a uno (1,000 *heartbeats*)**: MongoDB promedió **~0.55 ms por evento** frente a **~1.60 ms** en PostgreSQL, siendo casi **3 veces más veloz (~2.9x a 3.0x)**.
> - **En lecturas de la bandeja *'Continuar viendo'* (500 consultas)**: MongoDB mantuvo menor latencia promedio (**~0.60 ms** vs **~0.79 ms**, **~1.3x**), con una ventaja que crece aún más a medida que aumenta la concurrencia porque evita los `JOINs`.
> - **Y en reportes financieros de 4 `JOINs` + validación ACID**: PostgreSQL resolvió cada reporte global en **~4 ms** garantizando el 100% de integridad en las pruebas de `ROLLBACK`.
>
> Si miramos en pantalla la **Opción 8**, esto se explica directamente desde la teoría de sistemas distribuidos:
> - Frente al **Teorema CAP**, ante una partición de red, el módulo de facturación en PostgreSQL prioriza **CP (Consistencia + Tolerancia a Particiones)**: preferimos rechazar temporalmente una operación de pago antes que procesar un cobro sobre un estado desincronizado.
> - En cambio, el historial de reproducciones prioriza **AP (Disponibilidad + Tolerancia a Particiones)** bajo filosofía **BASE**: si un nodo secundario tiene unos milisegundos de retraso de sincronización, el reproductor de video **jamás debe detener la película del usuario**; basta con consistencia eventual sobre su última marca de tiempo.
> - Finalmente, en **escalabilidad y ecosistema Big Data**: PostgreSQL escala principalmente de forma **vertical (Scale-Up)** y con réplicas de lectura, mientras que nuestro diseño en MongoDB (al igual que en Apache Cassandra) está listo desde el día uno para **escalabilidad horizontal (Scale-Out / Sharding)** usando `usuario_id` como clave de partición. Además, aunque MongoDB incluye su propio *Aggregation Framework* para consultas operacionales, en una etapa siguiente de Big Data se conecta nativamente mediante el **MongoDB Connector for Apache Spark**: así **Spark** puede leer en paralelo las particiones de reproducciones como *DataFrames* en memoria para entrenar modelos de recomendación con *MLlib*, sin sobrecargar el motor operacional que atiende a los usuarios viendo video en vivo."

### [18:00 – 20:00] Conclusiones Finales del Equipo y Cierre
> **Leoniel:**
> "Para cerrar nuestra presentación, nos quedamos con tres conclusiones principales de ingeniería:
>
> 1. **No existe una base de datos 'mejor para todo', sino arquitecturas adecuadas a cada patrón de acceso**: forzar un motor relacional a recibir telemetría de alta frecuencia desperdicia CPU en bloqueos y chequeos referenciales, del mismo modo que forzar un motor NoSQL a llevar contabilidad multi-tabla sacrifica integridad ACID.
> 2. **El diseño de claves en NoSQL reemplaza a los `JOINs`**: haber definido el índice compuesto `{ usuario_id: 1, contenido_id: 1 }` como equivalente a *Partition Key + Clustering Key*, junto con la desnormalización controlada del título del contenido, fue lo que nos permitió reducir la latencia de escritura casi a la tercera parte y leer la bandeja *'Continuar viendo'* en una sola operación.
> 3. **La Persistencia Políglota en contenedores es viable, limpia y reproducible**: con un solo `docker compose up -d` y nuestros scripts en Python publicados en GitHub, todo el equipo pudo levantar exactamente el mismo laboratorio local, medir tiempos reales y demostrar empíricamente la teoría vista en clases.
>
> Muchas gracias profesor y compañeros. Quedamos atentos a sus preguntas o a cualquier prueba adicional que quiera que ejecutemos aquí mismo en la consola."

---

# ANEXO PARA EL EQUIPO: Preguntas Frecuentes del Profesor y Cómo Responderlas

1. **Pregunta:** *"En el contexto del proyecto se mencionaba Apache Cassandra o MongoDB. ¿Qué cambiaría si hoy cambiaran MongoDB por Cassandra?"*
   - **Respuesta clave:** *"El modelado lógico que hicimos ya está diseñado pensando en Cassandra: nuestra tabla en CQL tendría `PRIMARY KEY ((usuario_id), ultima_actualizacion, contenido_id) WITH CLUSTERING ORDER BY (ultima_actualizacion DESC)`. La diferencia arquitectónica es que MongoDB usa una topología con primario por shard (consistencia ajustable mediante `WriteConcern` y `ReadPreference`), mientras que Cassandra tiene una arquitectura **masterless (anillo peer-to-peer sin nodo maestro)** con motor **LSM-Tree** en vez de B-Tree/WiredTiger, siendo **AP puro** con escrituras secuenciales aún más agresivas a escala multi-datacenter, a cambio de mayor consumo de RAM local en JVM."*

2. **Pregunta:** *"¿Qué desventaja tiene haber desnormalizado `titulo_contenido` dentro de MongoDB? ¿Qué pasa si cambia el título de una película?"*
   - **Respuesta clave:** *"Esa es la compensación clásica de NoSQL: ganamos velocidad de lectura sin `JOINs` a cambio de costo de actualización eventual. Como el título de una película casi nunca cambia después de estrenarse (es un dato prácticamente inmutable), desnormalizarlo es óptimo. Si llegara a corregirse un título en el catálogo maestro de PostgreSQL, se resuelve con un evento asíncrono (`updateMany` por `contenido_id`) bajo consistencia eventual, sin afectar la experiencia en vivo."*

3. **Pregunta:** *"¿Por qué en la lectura 'Continuar Viendo' la diferencia fue 1.3x y no 10x entre MongoDB y PostgreSQL?"*
   - **Respuesta clave:** *"Porque en un entorno local con 1,000 usuarios y 120 películas, las tablas de PostgreSQL caben completas en la memoria RAM (`shared_buffers`) y nosotros optimizamos honestamente PostgreSQL creándole índices B-Tree (`idx_historial_sql_usuario_fecha`). Sin embargo, cuando pasamos a millones de usuarios concurrentes y el catálogo ya no cabe en caché o requiere particionamiento en varios servidores, un `JOIN` distribuido por red en SQL degrada exponencialmente, mientras que en NoSQL cada consulta va enrutada por `usuario_id` a un único nodo (Single-Shard Query)."*

4. **Pregunta:** *"¿Qué propiedad específica de ACID se demostró en la Opción 5 cuando falló el pago de -$50 USD?"*
   - **Respuesta clave:** *"Se demostraron dos propiedades trabajando juntas: **Consistencia (C)**, porque la restricción `CHECK (monto > 0)` impidió que la base pasara a un estado inválido; y **Atomicidad (A)**, porque al fallar la segunda sentencia (`INSERT INTO pagos`), el motor deshizo por completo la primera sentencia (`UPDATE suscripciones`) mediante `ROLLBACK` bajo la regla de 'todo o nada'."*

5. **Pregunta:** *"¿MongoDB incluye procesamiento tipo Apache Spark o cómo se haría analítica masiva / recomendaciones sobre el historial?"*
   - **Respuesta clave:** *"Cumplen roles complementarios: **MongoDB** es el motor de almacenamiento operacional de baja latencia (e incluye su propio **Aggregation Framework** para agregaciones directas), mientras que **Apache Spark** es un motor de cómputo distribuido en memoria. Ambos se integran oficialmente mediante el **MongoDB Connector for Apache Spark**, que permite leer en paralelo nuestras particiones por `usuario_id` desde nodos secundarios hacia *Spark DataFrames* para entrenar motores de recomendación (*MLlib*) o ETL masivos sin impactar la reproducción en vivo."*
