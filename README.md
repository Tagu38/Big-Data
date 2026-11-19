# Proyecto StreamLab: Persistencia Políglota (PostgreSQL + MongoDB)

- **Asignatura:** Bases de Datos Avanzada
- **Docente:** Carlos Sánchez
- **Integrantes:**
  - Benjamín Aliaga
  - Felipe Irribarra
  - Leoniel Gutiérrez

---

## 1. Descripción del Proyecto

**StreamLab** implementa una arquitectura de persistencia políglota en entorno local mediante **Docker Compose**:

1. **PostgreSQL 16 (`streamlab-postgres` — Puerto `5432`)**:
   - **Rol:** Base de datos relacional (**ACID / CP**) para almacenar `usuarios`, `planes`, `suscripciones` y `pagos`.
   - **Características:** Modelo en 3ra Forma Normal (3FN), integridad referencial (`FOREIGN KEY`), restricciones de dominio (`CHECK`) y consultas analíticas/financieras mediante múltiples `JOINs`.
2. **MongoDB 7.0 (`streamlab-mongo` — Puerto `27017`)**:
   - **Rol:** Base de datos NoSQL documental orientada a **escrituras masivas de marcas de tiempo** y lecturas de baja latencia para el `historial_reproducciones`.
   - **Características:** Documentos desnormalizados (**sin `JOINs`**) con índice compuesto único `{ usuario_id: 1, contenido_id: 1 }` (equivalente al diseño de `partition_key` por `usuario_id` y `clustering_key` por `contenido_id`) e índice secundario `{ usuario_id: 1, ultima_actualizacion: -1 }` para la bandeja *"Continuar viendo"*.

---

## 2. Estructura del Repositorio

```text
Proyecto_01/
├── AGENTS.md                        # Contexto y requerimientos del proyecto
├── README.md                        # Guía de uso y comandos de verificación
├── docker-compose.yml               # Orquestación local de PostgreSQL 16 y MongoDB 7.0
├── requirements.txt                 # Librerías Python (psycopg2-binary, pymongo, tabulate)
├── init-db/
│   ├── postgres/
│   │   └── 01_schema.sql            # Creación de tablas relacionales, FKs, índices y planes
│   └── mongo/
│       └── 01_init.js               # Creación de colección NoSQL, JSON Schema e índices compuestos
├── benchmark_streamlab.py           # Script de carga de datos (~1.000 usuarios, ~20.000 eventos) y benchmark
└── COMPARATIVA_STREAMLAB.md         # Cuadro comparativo (CAP, escalabilidad, arquitectura) + métricas reales
```

---

## 3. Instrucciones de Ejecución Rápida

### Paso 1: Levantar los contenedores en Docker Compose
```powershell
docker compose up -d
```

Verificar que ambos servicios estén saludables (`healthy`):
```powershell
docker compose ps
```

### Paso 2: Instalar dependencias de Python
```powershell
pip install -r requirements.txt
```

### Paso 3: Ejecutar el script de poblado y benchmark
```powershell
python benchmark_streamlab.py
```

*(Opcional)* Puedes personalizar el volumen de datos con argumentos:
```powershell
python benchmark_streamlab.py --usuarios 1000 --reproducciones 20000 --lecturas 500
```

Al finalizar, el script imprimirá la tabla de resultados en consola y actualizará automáticamente el informe [COMPARATIVA_STREAMLAB.md](./COMPARATIVA_STREAMLAB.md).

---

## 4. Comandos Útiles para Demostración en Vivo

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
