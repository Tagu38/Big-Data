# Proyecto StreamLab: Persistencia Políglota (PostgreSQL 16 + MongoDB 7.0)

- **Asignatura:** Bases de Datos Avanzada
- **Docente:** Carlos Sánchez
- **Integrantes:**
  - Benjamín Aliaga
  - Felipe Irribarra
  - Leoniel Gutiérrez

---

## 1. Descripción del Proyecto

**StreamLab** implementa una plataforma funcional con arquitectura de **persistencia políglota** levantada en entorno local mediante **Docker Compose**, acompañada de una **Aplicación Web Interactiva de Demostración en Vivo**, una consola CLI interactiva y una suite automatizada de benchmark:

1. **PostgreSQL 16 (`streamlab-postgres` — Puerto Host `5433` → `5432`)**:
   - **Rol:** Base de datos relacional (**ACID / CP**) para almacenar `usuarios`, `planes`, `suscripciones` y pasarela de `pagos`.
   - **Características:** Modelo en 3ra Forma Normal (3FN), integridad referencial (`FOREIGN KEY`), restricciones de dominio (`CHECK`), transacciones atómicas (`BEGIN / COMMIT / ROLLBACK`) y reportes financieros multi-tabla con hasta `4 INNER JOINs`.
2. **MongoDB 7.0 (`streamlab-mongo` — Puerto `27017`)**:
   - **Rol:** Base de datos NoSQL documental orientada a **escrituras masivas de marcas de tiempo (`heartbeats`)** y lecturas de baja latencia para `historial_reproducciones`.
   - **Características:** Documentos desnormalizados (**sin `JOINs`**) con índice compuesto único `{ usuario_id: 1, contenido_id: 1 }` (equivalente al diseño de `partition_key` por `usuario_id` y `clustering_key` por `contenido_id`) e índice secundario `{ usuario_id: 1, ultima_actualizacion: -1 }` para la bandeja *"Continuar viendo"*.

---

## 2. Estructura del Repositorio

```text
Proyecto_01/
├── AGENTS.md                        # Contexto y requerimientos del proyecto
├── README.md                        # Guía general de instalación y ejecución
├── GUIA_DEMO_VIVO.md                # Guion paso a paso para la presentación en vivo
├── docker-compose.yml               # Orquestación local de PostgreSQL 16 y MongoDB 7.0
├── requirements.txt                 # Dependencias Python (psycopg2-binary, pymongo, tabulate)
├── iniciar_demo.ps1                 # Script de arranque rápido en Windows (Docker + Web)
├── app_streamlab.py                 # Servidor Web interactivo y API políglota (Puerto 8080)
├── web/                             # Interfaz Web de StreamLab + Monitor X-Ray en vivo
│   ├── index.html                   # Reproductor, Pasarela ACID, Analítica 4-JOINs y Benchmark
│   ├── styles.css                   # Diseño visual proyectable modo oscuro
│   └── app.js                       # Lógica cliente en tiempo real
├── demo_cli.py                      # Menú interactivo por consola (Plan de respaldo en terminal)
├── benchmark_streamlab.py           # Poblado de datos (1,000 usuarios, 20,000 eventos) y benchmark
├── COMPARATIVA_STREAMLAB.md         # Informe comparativo (CAP, escalabilidad) + métricas medidas
└── init-db/
    ├── postgres/
    │   └── 01_schema.sql            # Tablas relacionales 3FN, FKs, CHECKs, índices y semilla
    └── mongo/
        └── 01_init.js               # Colección NoSQL, validación JSON Schema e índices compuestos
```

---

## 3. Ejecución Rápida para Demostración en Vivo

### Paso 1: Levantar los motores en Docker Compose
```powershell
docker compose up -d
docker compose ps
```

### Paso 2: Instalar dependencias de Python
```powershell
pip install -r requirements.txt
```

### Paso 3: Poblar y medir rendimiento base (opcional, la Web también auto-inicializa)
```powershell
python benchmark_streamlab.py
```

### Paso 4: Iniciar la Aplicación Web Interactiva de StreamLab
```powershell
python app_streamlab.py
```
Abre en tu navegador **http://127.0.0.1:8080** para interactuar en vivo con:
- **Reproductor de Video y Bandeja *"Continuar Viendo"*** conectada a MongoDB (`0 JOINs`) con monitor de latencia en milisegundos y ráfagas de *heartbeats*.
- **Pasarela de Pagos y Cambio de Plan ACID** en PostgreSQL + **Simulador de Fallo y `ROLLBACK` en Vivo**.
- **Reporte Financiero con `4 INNER JOINs`**, plan de ejecución `EXPLAIN` e inspector de índices activos.
- **Ejecutor de Benchmark en Vivo** y matriz arquitectónica (**Teorema CAP**, **ACID vs BASE**, **Escalabilidad**).

*(Alternativa por terminal)*: También puedes abrir el menú interactivo en consola con:
```powershell
python demo_cli.py
```

Consulta el guion recomendado para presentar frente al docente en [GUIA_DEMO_VIVO.md](./GUIA_DEMO_VIVO.md) y los resultados detallados en [COMPARATIVA_STREAMLAB.md](./COMPARATIVA_STREAMLAB.md).

---

## 4. Comandos Directos de Verificación en Contenedores

### Consultar Usuarios, Planes y Pagos con `JOIN` en PostgreSQL
```powershell
docker exec -it streamlab-postgres psql -U streamlab_user -d streamlab_relacional -c "SELECT u.usuario_id, u.nombre_completo, p.nombre AS plan, pg.monto, pg.metodo_pago, pg.estado_pago FROM pagos pg JOIN suscripciones s ON pg.suscripcion_id = s.suscripcion_id JOIN planes p ON s.plan_id = p.plan_id JOIN usuarios u ON pg.usuario_id = u.usuario_id LIMIT 10;"
```

### Consultar Historial de Reproducciones ("Continuar Viendo") en MongoDB (Sin `JOINs`)
```powershell
docker exec -it streamlab-mongo mongosh -u streamlab_admin -p streamlab_pass --authenticationDatabase admin streamlab_nosql --eval "db.historial_reproducciones.find({usuario_id: 1}, {_id: 0}).sort({ultima_actualizacion: -1}).limit(5)"
```

### Verificar Índices Compuestos en MongoDB (`usuario_id` + `contenido_id`)
```powershell
docker exec -it streamlab-mongo mongosh -u streamlab_admin -p streamlab_pass --authenticationDatabase admin streamlab_nosql --eval "db.historial_reproducciones.getIndexes()"
```
