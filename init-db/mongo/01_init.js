// ============================================================================
// STREAMLAB - INICIALIZACIÓN NOSQL (MongoDB 7.0)
// Propósito: Almacenamiento de alta velocidad para historial de reproducciones
//            activas y marcas de tiempo (sin JOINs).
// Equivalencia con modelo de partición (AGENTS.md):
//   - Partition Key lógica / Shard Key: usuario_id
//   - Clustering Key lógica:            contenido_id + ultima_actualizacion
// ============================================================================

const dbStreamlab = db.getSiblingDB("streamlab_nosql");

// Crear colección de historial de reproducciones con validación ligera
dbStreamlab.createCollection("historial_reproducciones", {
  validator: {
    $jsonSchema: {
      bsonType: "object",
      required: [
        "usuario_id",
        "contenido_id",
        "titulo_contenido",
        "segundo_actual",
        "ultima_actualizacion"
      ],
      properties: {
        usuario_id: {
          bsonType: "int",
          description: "Clave de partición por usuario (Partition Key)"
        },
        contenido_id: {
          bsonType: "string",
          description: "Identificador del contenido reproducido (Clustering Key)"
        },
        titulo_contenido: {
          bsonType: "string",
          description: "Atributo desnormalizado para evitar JOINs al listar 'Continuar viendo'"
        },
        tipo: {
          bsonType: "string"
        },
        genero: {
          bsonType: "string"
        },
        segundo_actual: {
          bsonType: "int",
          minimum: 0,
          description: "Marca de tiempo actual del reproductor en segundos"
        },
        duracion_total_seg: {
          bsonType: "int"
        },
        porcentaje_avance: {
          bsonType: ["double", "int"]
        },
        dispositivo: {
          bsonType: "string"
        },
        calidad_stream: {
          bsonType: "string"
        },
        ultima_actualizacion: {
          bsonType: "date"
        }
      }
    }
  }
});

// 1. Índice compuesto único: equivalente a PRIMARY KEY ((usuario_id), contenido_id)
dbStreamlab.historial_reproducciones.createIndex(
  { usuario_id: 1, contenido_id: 1 },
  {
    unique: true,
    name: "idx_partition_usuario_clustering_contenido"
  }
);

// 2. Índice compuesto para consulta "Continuar viendo" ordenada por marca de tiempo
dbStreamlab.historial_reproducciones.createIndex(
  { usuario_id: 1, ultima_actualizacion: -1 },
  {
    name: "idx_usuario_ultima_actualizacion_desc"
  }
);

print("[StreamLab NoSQL] Base 'streamlab_nosql' e índices compuestos creados correctamente.");
