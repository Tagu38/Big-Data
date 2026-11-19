-- ============================================================================
-- STREAMLAB - ESQUEMA RELACIONAL (PostgreSQL 16)
-- Codificación estricta: UTF-8 sin BOM
-- Propósito: Gestión ACID de Usuarios, Planes, Suscripciones y Pasarela de Pagos
--            + Tablas de control para comparativa empírica vs NoSQL
-- ============================================================================

SET client_encoding = 'UTF8';

-- Limpieza previa en caso de reinicialización manual
DROP TABLE IF EXISTS historial_reproducciones_sql CASCADE;
DROP TABLE IF EXISTS catalogo_contenidos CASCADE;
DROP TABLE IF EXISTS pagos CASCADE;
DROP TABLE IF EXISTS suscripciones CASCADE;
DROP TABLE IF EXISTS usuarios CASCADE;
DROP TABLE IF EXISTS planes CASCADE;

-- 1. Tabla de Planes de Suscripción
CREATE TABLE planes (
    plan_id SERIAL PRIMARY KEY,
    codigo VARCHAR(20) UNIQUE NOT NULL,
    nombre VARCHAR(50) NOT NULL,
    precio_mensual NUMERIC(10, 2) NOT NULL CHECK (precio_mensual >= 0),
    calidad_maxima VARCHAR(30) NOT NULL,
    pantallas_simultaneas SMALLINT NOT NULL CHECK (pantallas_simultaneas BETWEEN 1 AND 10),
    descargas_offline BOOLEAN NOT NULL DEFAULT FALSE
);

-- 2. Tabla de Usuarios
CREATE TABLE usuarios (
    usuario_id INT PRIMARY KEY,
    nombre_completo VARCHAR(100) NOT NULL,
    email VARCHAR(120) UNIQUE NOT NULL,
    pais VARCHAR(50) NOT NULL,
    fecha_registro TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    estado_cuenta VARCHAR(20) NOT NULL DEFAULT 'ACTIVO'
        CHECK (estado_cuenta IN ('ACTIVO', 'SUSPENDIDO', 'CANCELADO'))
);

-- 3. Tabla de Suscripciones (Relación Usuarios <-> Planes)
CREATE TABLE suscripciones (
    suscripcion_id SERIAL PRIMARY KEY,
    usuario_id INT NOT NULL REFERENCES usuarios(usuario_id) ON DELETE CASCADE,
    plan_id INT NOT NULL REFERENCES planes(plan_id) ON DELETE RESTRICT,
    fecha_inicio DATE NOT NULL DEFAULT CURRENT_DATE,
    fecha_renovacion DATE NOT NULL,
    renovacion_automatica BOOLEAN NOT NULL DEFAULT TRUE,
    estado_suscripcion VARCHAR(20) NOT NULL DEFAULT 'VIGENTE'
        CHECK (estado_suscripcion IN ('VIGENTE', 'PAUSADA', 'EXPIRADA'))
);

-- 4. Tabla de Pasarela de Pagos (Transaccional ACID)
CREATE TABLE pagos (
    pago_id SERIAL PRIMARY KEY,
    suscripcion_id INT NOT NULL REFERENCES suscripciones(suscripcion_id) ON DELETE RESTRICT,
    usuario_id INT NOT NULL REFERENCES usuarios(usuario_id) ON DELETE RESTRICT,
    monto NUMERIC(10, 2) NOT NULL CHECK (monto > 0),
    moneda VARCHAR(5) NOT NULL DEFAULT 'USD',
    metodo_pago VARCHAR(30) NOT NULL
        CHECK (metodo_pago IN ('TARJETA_CREDITO', 'TARJETA_DEBITO', 'PAYPAL', 'TRANSFERENCIA')),
    estado_pago VARCHAR(20) NOT NULL
        CHECK (estado_pago IN ('APROBADO', 'PENDIENTE', 'RECHAZADO', 'REEMBOLSADO')),
    codigo_autorizacion VARCHAR(40) UNIQUE NOT NULL,
    fecha_pago TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 5. Tablas de Control para Comparativa Empírica de Reproducciones en SQL (con JOINs)
CREATE TABLE catalogo_contenidos (
    contenido_id VARCHAR(20) PRIMARY KEY,
    titulo VARCHAR(150) NOT NULL,
    tipo VARCHAR(20) NOT NULL CHECK (tipo IN ('PELICULA', 'SERIE', 'DOCUMENTAL')),
    genero VARCHAR(40) NOT NULL,
    duracion_total_seg INT NOT NULL CHECK (duracion_total_seg > 0)
);

CREATE TABLE historial_reproducciones_sql (
    usuario_id INT NOT NULL REFERENCES usuarios(usuario_id) ON DELETE CASCADE,
    contenido_id VARCHAR(20) NOT NULL REFERENCES catalogo_contenidos(contenido_id) ON DELETE CASCADE,
    segundo_actual INT NOT NULL CHECK (segundo_actual >= 0),
    porcentaje_avance NUMERIC(5, 2) NOT NULL CHECK (porcentaje_avance BETWEEN 0 AND 100),
    dispositivo VARCHAR(50) NOT NULL,
    calidad_stream VARCHAR(30) NOT NULL,
    ultima_actualizacion TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (usuario_id, contenido_id)
);

-- Índices para optimizar JOINs y búsquedas frecuentes en SQL
CREATE INDEX idx_suscripciones_usuario ON suscripciones(usuario_id);
CREATE INDEX idx_suscripciones_plan ON suscripciones(plan_id);
CREATE INDEX idx_pagos_usuario ON pagos(usuario_id);
CREATE INDEX idx_pagos_suscripcion ON pagos(suscripcion_id);
CREATE INDEX idx_pagos_fecha_estado ON pagos(estado_pago, fecha_pago DESC);
CREATE INDEX idx_historial_sql_usuario_fecha ON historial_reproducciones_sql(usuario_id, ultima_actualizacion DESC);

-- Semilla inicial de Planes de StreamLab
INSERT INTO planes (codigo, nombre, precio_mensual, calidad_maxima, pantallas_simultaneas, descargas_offline)
VALUES
    ('PLAN_BASICO', 'StreamLab Básico', 5.99, '720p HD', 1, FALSE),
    ('PLAN_ESTANDAR', 'StreamLab Estándar', 9.99, '1080p Full HD', 2, TRUE),
    ('PLAN_PREMIUM', 'StreamLab Premium 4K', 14.99, '4K Ultra HD + HDR', 4, TRUE),
    ('PLAN_FAMILIAR', 'StreamLab Familiar Max', 19.99, '4K Ultra HD + HDR', 6, TRUE)
ON CONFLICT (codigo) DO NOTHING;
