# Guion de Demostración en Vivo por Consola — Proyecto StreamLab

- **Asignatura:** Bases de Datos Avanzada
- **Docente:** Carlos Sánchez
- **Integrantes:** Benjamín Aliaga · Felipe Irribarra · Leoniel Gutiérrez
- **Modo Recomendado:** **100% Consola Interactiva (`python demo_cli.py`)** — consumo mínimo de RAM (~15 MB), sin servidor web ni pestañas pesadas en segundo plano.

---

## 1. Preparación Antes de Pasar Adelante (20 segundos)

Abre una terminal en la carpeta del proyecto y ejecuta:

```powershell
docker compose up -d
python demo_cli.py
```

*(O simplemente ejecuta `.\iniciar_demo.ps1`).*

Verás de inmediato el panel superior con ambos motores activos:
- **PostgreSQL 16 (`:5433` → `:5432`)**: `1,000` usuarios, planes, suscripciones y pagos aprobados (**ACID / CP**).
- **MongoDB 7.0 (`:27017`)**: `+19,000` documentos de reproducción activos sin `JOINs` (**Partition + Clustering Key**).

---

## 2. Cómo Hacer la Demostración Frente al Profesor (2 Modalidades)

### Modalidad A (La más fluida y segura): Opción `9` — Modo Presentación Guiada
Escribe **`9`** y presiona **`Enter`**. El programa ejecutará las **6 etapas completas en orden** y se detendrá después de cada una esperando que presiones **`Enter`** mientras explican:

1. **Etapa 1/6 — Estado e Índices (Benjamín / Equipo):**
   - Muestra los índices compuestos activos en MongoDB (`idx_partition_usuario_clustering_contenido` `{ usuario_id: 1, contenido_id: 1 } UNIQUE` y `{ usuario_id: 1, ultima_actualizacion: -1 }`) frente a los `15` índices `B-Tree` y claves foráneas de PostgreSQL en **3ra Forma Normal (3FN)**.
2. **Etapa 2/6 — Consulta Políglota de Suscriptor (Felipe / Equipo):**
   - Muestra cómo StreamLab combina ambos motores: obtiene el plan y los pagos de **Leoniel Gutiérrez** desde **PostgreSQL (`2 INNER JOINs`)** y recupera la bandeja *"Continuar Viendo"* desde **MongoDB (`0 JOINs`)** junto con el documento BSON crudo desnormalizado.
3. **Etapa 3/6 — Telemetría del Reproductor y Ráfaga de 300 Heartbeats:**
   - Guarda un avance de tiempo en vivo y dispara **300 actualizaciones 1 a 1**, demostrando en pantalla que **MongoDB supera entre 2.5x y 3x a PostgreSQL** al no validar claves foráneas ni bloquear filas en cada pulso de video.
4. **Etapa 4/6 — Cambio de Plan y Cobro Exitoso (`BEGIN ... COMMIT` ACID):**
   - Ejecuta una transacción real en PostgreSQL actualizando la suscripción y registrando el pago aprobado con código de autorización único.
5. **Etapa 5/6 — Fallo Bancario y Prueba de `ROLLBACK` Automático (Leoniel / Equipo):**
   - Modifica temporalmente el plan dentro de `BEGIN;`, inyecta un pago inválido (`monto = -50.00 USD`), captura el error nativo `SQLSTATE 23514` de PostgreSQL, ejecuta `ROLLBACK` y muestra la tabla **Antes → En Vuelo → Después**, probando que el plan volvió solo a su valor original con **`0` cobros huérfanos**.
6. **Etapa 6/6 — Reporte Financiero con `4 INNER JOINs` + `EXPLAIN` + Matriz CAP:**
   - Cruza `pagos ⋈ suscripciones ⋈ planes ⋈ usuarios` en pocos milisegundos, imprime el árbol `Hash Join` del optimizador y cierra con el cuadro resumen del **Teorema CAP (`CP` vs `AP`)** y escalabilidad.

---

### Modalidad B (Si el profesor pide probar un caso puntual en vivo)
Desde el mismo menú de `python demo_cli.py`, puedes elegir cualquier opción individual (`1` a `8`):
- **`2`**: Consultar cualquier `usuario_id` del `1` al `1000` (`1=Leoniel`, `2=Benjamín`, `3=Felipe`, `4=Carlos Sánchez`).
- **`3`**: Ingresar manualmente un contenido (`CNT-0001`..`CNT-0120`) y un segundo de reproducción.
- **`5`**: Elegir cuál restricción violar en vivo (`CHECK` monto negativo, `FOREIGN KEY` usuario inexistente o `CHECK` método inválido).
- **`7`**: Correr el benchmark completo en vivo y regenerar `COMPARATIVA_STREAMLAB.md`.

---

## 3. Comando para Liberar Memoria RAM al Terminar la Clase
Cuando terminen la demostración y quieras liberar la memoria de Docker en tu computador:
```powershell
docker compose stop
```
*(Tus datos quedan persistidos en los volúmenes `postgres_data` y `mongo_data` para la próxima vez que hagas `docker compose up -d`).*
