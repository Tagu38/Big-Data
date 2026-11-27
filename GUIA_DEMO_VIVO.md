# Guion de Demostración en Vivo — Proyecto StreamLab (Bases de Datos Avanzada)

- **Docente:** Carlos Sánchez
- **Integrantes:** Benjamín Aliaga · Felipe Irribarra · Leoniel Gutiérrez
- **Arquitectura:** Persistencia Políglota Local con **PostgreSQL 16 (ACID / CP)** + **MongoDB 7.0 (NoSQL / Alta Escritura sin JOINs)**

---

## Preparación antes de pasar adelante (30 segundos)

1. Asegurar que Docker Desktop esté abierto y levantar los contenedores:
   ```powershell
   docker compose up -d
   docker compose ps
   ```
2. Iniciar la plataforma interactiva **StreamLab Live Demo**:
   ```powershell
   python app_streamlab.py
   ```
3. Abrir en el navegador: **http://127.0.0.1:8080**

*(El servidor verifica automáticamente ambos motores y, si están vacíos, carga los `1,000` suscriptores, planes, pagos, `120` contenidos y `20,000` marcas de reproducción).*

---

## Estructura Sugerida de Presentación (5 a 7 minutos)

### Parte 1 — Arquitectura Políglota y Selección de Motores (Benjamín / Equipo)
- Mostrar la barra superior de **StreamLab (`http://127.0.0.1:8080`)** con ambos motores activos en verde:
  - **PostgreSQL 16 (`:5433` → `:5432`)**: Modelo en **3FN** con `INNER JOINs` y `FOREIGN KEYs` para `usuarios`, `planes`, `suscripciones` y `pagos` (**Teorema CAP: CP / ACID**).
  - **MongoDB 7.0 (`:27017`)**: Colección documental desnormalizada `historial_reproducciones` con índice compuesto único `{ usuario_id: 1, contenido_id: 1 }` equivalente a **`partition_key` + `clustering_key`**, eliminando `JOINs` (**orientado a AP / Escrituras Masivas**).

### Parte 2 — Demostración NoSQL en Vivo: Reproductor y "Continuar Viendo" (Felipe / Equipo)
1. En la **Pestaña 1 (Reproductor & "Continuar Viendo")**:
   - Cambiar entre los perfiles reales (`#1 Leoniel Gutiérrez`, `#2 Benjamín Aliaga`, `#3 Felipe Irribarra`, `#4 Carlos Sánchez`).
   - Señalar en el **Monitor X-Ray inferior** que el encabezado del plan viene de **PostgreSQL (`JOIN`)** y la bandeja *"Continuar Viendo"* viene directo de **MongoDB (`0 JOINs`)** en menos de `1 ms`.
2. **Mover la barra de progreso del video** o presionar **`▶ Reproducir (Auto-Heartbeat)`**:
   - Mostrar en el **Inspector de Escritura en Tiempo Real** el documento BSON desnormalizado y cómo el `updateOne` en MongoDB responde en fracción de milisegundo frente al `UPSERT` relacional que debe validar 2 claves foráneas y hacer `COMMIT` en WAL.
3. Presionar el botón **`⚡ Ráfaga 300 Heartbeats`**:
   - Demostrar en 1 segundo cómo MongoDB procesa entre **2x y 3x más actualizaciones por segundo** que PostgreSQL bajo carga de telemetría en tiempo real.

### Parte 3 — Demostración Relacional ACID y Prueba de `ROLLBACK` (Leoniel / Equipo)
1. Ir a la **Pestaña 2 (Planes, Pagos & Prueba ROLLBACK)**:
   - Seleccionar un nuevo plan (ej. *StreamLab Familiar Max $19.99*) y presionar **`💳 Ejecutar Cambio de Plan + Pago ACID`**.
   - Mostrar la traza `BEGIN -> UPDATE suscripciones -> INSERT INTO pagos -> COMMIT` y el nuevo pago aprobado en la tabla inferior.
2. **Momento clave de la demo — Provocar fallo bancario en vivo**:
   - En el panel derecho (**Laboratorio ROLLBACK ACID**), elegir *"Violación CHECK: Cobro con monto negativo (-$50.00 USD)"* o *"Violación FOREIGN KEY"* y presionar **`🧪 Disparar Transacción Fallida y Verificar ROLLBACK en Vivo`**.
   - Explicar las 3 cajas: aunque en mitad de la transacción el plan había cambiado temporalmente, al fallar el cobro PostgreSQL lanzó `SQLSTATE 23514 / 23503`, ejecutó `ROLLBACK` automático y **el usuario conservó su plan original con 0 cobros corruptos**.

### Parte 4 — Reporte Financiero Multi-Tabla (`4 JOINs`) y Benchmark Final
1. En la **Pestaña 3 (Reporte Financiero & Índices)**:
   - Mostrar la recaudación agrupada por Plan y País cruzando **4 tablas (`pagos ⋈ suscripciones ⋈ planes ⋈ usuarios`)** junto al plan real del optimizador (`EXPLAIN`) y los índices activos en ambos motores.
2. En la **Pestaña 4 (Benchmark en Vivo & Comparativa)**:
   - Presionar **`🚀 Ejecutar Benchmark Ahora`** (modo `5,000` eventos para demo rápida o `20,000` completo) y cerrar con el **Cuadro Comparativo Arquitectónico (CAP, ACID vs BASE, Escalabilidad Vertical vs Horizontal)**.

---

## Plan de Respaldo por Consola (Si el docente pide terminal pura)

Ejecutar el menú interactivo en consola:
```powershell
python demo_cli.py
```
O el script completo de benchmark automatizado:
```powershell
python benchmark_streamlab.py
```
