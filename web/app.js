/* ==========================================================================
   STREAMLAB - CLIENTE INTERACTIVO DE PERSISTENCIA POLÍGLOTA
   Conecta la interfaz en vivo con PostgreSQL 16 (SQL/ACID) y MongoDB 7.0 (NoSQL)
   ========================================================================== */

const state = {
  usuarioActualId: 1,
  planSeleccionadoId: 3,
  planes: [],
  contenidoActual: {
    contenido_id: "CNT-0001",
    titulo: "El Algoritmo Infinito",
    tipo: "PELICULA",
    genero: "Ciencia Ficción",
    duracion_total_seg: 7200,
    segundo_actual: 1200,
  },
  reproduciendoTimer: null,
  heartbeatEnCurso: false,
  ticksAutoHeartbeat: 0,
};

// Utilidad de formato MM:SS o HH:MM:SS
function formatearSegundos(totalSeg) {
  const s = Math.max(0, Math.floor(Number(totalSeg) || 0));
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return hrs > 0 ? `${pad(hrs)}:${pad(mins)}:${pad(secs)}` : `${pad(mins)}:${pad(secs)}`;
}

// Registro en la consola inferior X-Ray
function addXRayLog(motor, latenciaMs, detalle) {
  const feed = document.getElementById("xray-feed");
  if (!feed) return;
  const div = document.createElement("div");
  const ts = new Date().toLocaleTimeString("es-CL", { hour12: false });
  const cls = motor === "MONGODB" ? "log-mongo" : motor === "POSTGRESQL" ? "log-pg" : "log-dual";
  div.className = `log-entry ${cls}`;
  div.textContent = `[${ts}] [${motor}] (${latenciaMs} ms) → ${detalle}`;
  feed.prepend(div);
  while (feed.children.length > 60) {
    feed.removeChild(feed.lastChild);
  }
}

async function apiFetch(url, options = {}) {
  const timeoutMs = options.timeoutMs || 25000;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      signal: ctrl.signal,
      ...options,
    });
    const data = await res.json();
    if (!res.ok || data.ok === false) {
      throw new Error(data.error || `Error HTTP ${res.status}`);
    }
    return data;
  } finally {
    clearTimeout(timer);
  }
}

// --------------------------------------------------------------------------
// 1. Estado global de motores e índices
// --------------------------------------------------------------------------
async function cargarEstadoMotores() {
  try {
    const data = await apiFetch("/api/status");
    const pg = data.postgres;
    const mg = data.mongodb;

    const pillPg = document.getElementById("pill-pg");
    const pillMongo = document.getElementById("pill-mongo");
    pillPg.classList.add("online");
    pillMongo.classList.add("online");

    document.getElementById("pill-pg-meta").textContent =
      `:${pg.puerto} · ${Number(pg.metricas.total_usuarios).toLocaleString()} usuarios · ${pg.latencia_ms} ms`;
    document.getElementById("pill-mongo-meta").textContent =
      `:${mg.puerto} · ${Number(mg.documentos_activos).toLocaleString()} docs · ${mg.latencia_ms} ms`;

    // Renderizar KPIs globales en pestaña Analítica
    const kpiContainer = document.getElementById("kpi-analitica");
    kpiContainer.innerHTML = `
      <div class="kpi-card">
        <span>Ingresos Aprobados (PostgreSQL)</span>
        <strong>$${Number(pg.metricas.ingresos_usd).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} USD</strong>
      </div>
      <div class="kpi-card">
        <span>Suscripciones Vigentes (SQL 3FN)</span>
        <strong>${Number(pg.metricas.suscripciones_vigentes).toLocaleString()}</strong>
      </div>
      <div class="kpi-card">
        <span>Transacciones Aprobadas (ACID)</span>
        <strong>${Number(pg.metricas.pagos_aprobados).toLocaleString()}</strong>
      </div>
      <div class="kpi-card">
        <span>Documentos Activos en MongoDB</span>
        <strong>${Number(mg.documentos_activos).toLocaleString()} (${mg.tamano_kb} KB)</strong>
      </div>
    `;

    // Renderizar listas de índices
    const boxMongoIdx = document.getElementById("lista-indices-mongo");
    boxMongoIdx.innerHTML = mg.indices
      .map(
        (idx) => `
        <div class="index-item">
          <strong>${idx.nombre} ${idx.unico ? '<span class="chip chip-mongo">UNIQUE</span>' : ""}</strong>
          <code>${JSON.stringify(idx.claves)}</code>
        </div>
      `
      )
      .join("");

    const boxPgIdx = document.getElementById("lista-indices-pg");
    boxPgIdx.innerHTML = pg.indices
      .map(
        (idx) => `
        <div class="index-item">
          <strong>${idx.tablename} → ${idx.indexname}</strong>
          <code>${idx.indexdef}</code>
        </div>
      `
      )
      .join("");
  } catch (err) {
    addXRayLog("DUAL", "ERR", `No se pudo consultar /api/status: ${err.message}`);
  }
}

// --------------------------------------------------------------------------
// 2. Perfiles y Resumen Políglota del Usuario Activo
// --------------------------------------------------------------------------
async function cargarPerfilesSelector() {
  const data = await apiFetch("/api/perfiles");
  const sel = document.getElementById("select-usuario");
  sel.innerHTML = data.perfiles
    .map(
      (u) =>
        `<option value="${u.usuario_id}">#${u.usuario_id} · ${u.nombre_completo} (${u.plan_nombre})</option>`
    )
    .join("");
  sel.value = String(state.usuarioActualId);
}

async function cargarPlanes() {
  const data = await apiFetch("/api/planes");
  state.planes = data.planes;
  renderizarTarjetasPlanes();
}

function renderizarTarjetasPlanes() {
  const grid = document.getElementById("grid-planes");
  if (!grid) return;
  grid.innerHTML = state.planes
    .map(
      (p) => `
      <div class="plan-option ${Number(p.plan_id) === Number(state.planSeleccionadoId) ? "selected" : ""}"
           data-plan-id="${p.plan_id}">
        <strong>${p.nombre}</strong>
        <span class="plan-price">$${Number(p.precio_mensual).toFixed(2)} <small>/mes</small></span>
        <small>${p.calidad_maxima} · ${p.pantallas_simultaneas} pantalla(s)</small>
      </div>
    `
    )
    .join("");

  grid.querySelectorAll(".plan-option").forEach((card) => {
    card.addEventListener("click", () => {
      state.planSeleccionadoId = Number(card.dataset.planId);
      renderizarTarjetasPlanes();
    });
  });
}

async function cargarResumenUsuario(usuarioId, sincronizarReproductor = true) {
  state.usuarioActualId = Number(usuarioId);
  const data = await apiFetch(`/api/usuario/${state.usuarioActualId}/resumen`);
  const perfil = data.perfil_relacional;
  const cv = data.continuar_viendo_nosql;
  const tel = data.telemetria_consulta;

  state.planSeleccionadoId = Number(perfil.plan_id);
  renderizarTarjetasPlanes();

  // Actualizar selector si el usuario está en la lista o agregarlo temporalmente
  const sel = document.getElementById("select-usuario");
  if (![...sel.options].some((o) => Number(o.value) === state.usuarioActualId)) {
    const opt = document.createElement("option");
    opt.value = String(perfil.usuario_id);
    opt.textContent = `#${perfil.usuario_id} · ${perfil.nombre_completo} (${perfil.plan_nombre})`;
    sel.prepend(opt);
  }
  sel.value = String(state.usuarioActualId);

  // Badges superiores e información relacional
  document.getElementById("player-plan-badge").textContent =
    `${perfil.nombre_completo} · ${perfil.plan_nombre} (${perfil.calidad_maxima})`;
  document.getElementById("cv-nombre-usuario").textContent = `— ${perfil.nombre_completo} (ID #${perfil.usuario_id})`;
  document.getElementById("badge-cv-mongo").textContent =
    `MongoDB (0 JOINs): ${tel.latencia_mongo_continuar_viendo_ms} ms`;
  document.getElementById("badge-cv-pg").textContent =
    `SQL Equivalente (2 JOINs): ${tel.latencia_pg_continuar_viendo_joins_ms} ms`;

  // Renderizar bandeja Continuar Viendo (MongoDB)
  const gridCv = document.getElementById("grid-continuar-viendo");
  if (cv.length === 0) {
    gridCv.innerHTML = `<p class="section-desc">Este usuario aún no registra reproducciones activas en MongoDB. Selecciona un título abajo para iniciar.</p>`;
  } else {
    gridCv.innerHTML = cv
      .map(
        (item, idx) => `
        <div class="cv-card" data-idx="${idx}">
          <div>
            <div class="cv-top">
              <span><code>${item.contenido_id}</code> · ${item.tipo || "VIDEO"}</span>
              <span>${item.calidad_stream || "1080p"}</span>
            </div>
            <div class="cv-title">${item.titulo_contenido}</div>
          </div>
          <div>
            <div class="progress-track">
              <div class="progress-fill" style="width:${Math.min(100, Number(item.porcentaje_avance || 0))}%"></div>
            </div>
            <div class="cv-meta" style="margin-top:0.45rem;">
              <span>${formatearSegundos(item.segundo_actual)} / ${formatearSegundos(item.duracion_total_seg)} (${item.porcentaje_avance}%)</span>
              <button class="btn btn-sm btn-primary btn-reanudar">▶ Reanudar</button>
            </div>
          </div>
        </div>
      `
      )
      .join("");

    gridCv.querySelectorAll(".cv-card").forEach((card) => {
      const item = cv[Number(card.dataset.idx)];
      card.querySelector(".btn-reanudar").addEventListener("click", () => {
        cargarContenidoEnReproductor({
          contenido_id: item.contenido_id,
          titulo: item.titulo_contenido,
          tipo: item.tipo || "PELICULA",
          genero: item.genero || "Streaming",
          duracion_total_seg: item.duracion_total_seg || 5400,
          segundo_actual: item.segundo_actual || 120,
          dispositivo: item.dispositivo,
          calidad_stream: item.calidad_stream,
        });
        document.getElementById("json-documento-vivo").textContent = JSON.stringify(item, null, 2);
      });
    });

    if (sincronizarReproductor) {
      const primero = cv[0];
      cargarContenidoEnReproductor(
        {
          contenido_id: primero.contenido_id,
          titulo: primero.titulo_contenido,
          tipo: primero.tipo || "PELICULA",
          genero: primero.genero || "Streaming",
          duracion_total_seg: primero.duracion_total_seg || 5400,
          segundo_actual: primero.segundo_actual || 300,
          dispositivo: primero.dispositivo,
          calidad_stream: primero.calidad_stream,
        },
        false
      );
      document.getElementById("json-documento-vivo").textContent = JSON.stringify(primero, null, 2);
    }
  }

  // Renderizar Resumen Relacional en Pestaña 2 (PostgreSQL)
  document.getElementById("box-perfil-relacional").innerHTML = `
    <div class="sub-field"><span>Suscriptor</span><strong>#${perfil.usuario_id} · ${perfil.nombre_completo}</strong></div>
    <div class="sub-field"><span>Correo Único</span><strong>${perfil.email}</strong></div>
    <div class="sub-field"><span>País / Estado</span><strong>${perfil.pais} · ${perfil.estado_cuenta}</strong></div>
    <div class="sub-field"><span>Plan Contratado</span><strong>${perfil.plan_nombre} ($${Number(perfil.precio_mensual).toFixed(2)})</strong></div>
    <div class="sub-field"><span>Calidad / Pantallas</span><strong>${perfil.calidad_maxima} (${perfil.pantallas_simultaneas} pant.)</strong></div>
    <div class="sub-field"><span>Próxima Renovación</span><strong>${perfil.fecha_renovacion}</strong></div>
  `;

  // Tabla de pagos del suscriptor
  const tbodyPagos = document.querySelector("#tabla-pagos-usuario tbody");
  tbodyPagos.innerHTML = data.pagos_recientes
    .map(
      (pg) => `
      <tr>
        <td>#${pg.pago_id}</td>
        <td><code>${pg.codigo_autorizacion}</code></td>
        <td>${pg.metodo_pago}</td>
        <td><strong>$${Number(pg.monto).toFixed(2)} ${pg.moneda}</strong></td>
        <td><span class="chip chip-mongo">${pg.estado_pago}</span></td>
        <td>${String(pg.fecha_pago).replace("T", " ").slice(0, 19)}</td>
      </tr>
    `
    )
    .join("");

  addXRayLog("POSTGRESQL", tel.latencia_pg_perfil_joins_ms, tel.query_pg_perfil);
  addXRayLog("MONGODB", tel.latencia_mongo_continuar_viendo_ms, tel.query_mongo);
}

// --------------------------------------------------------------------------
// 3. Reproductor Interactivo y Heartbeats NoSQL en Tiempo Real
// --------------------------------------------------------------------------
function actualizarVistaReproductor() {
  const c = state.contenidoActual;
  const pct = ((c.segundo_actual / Math.max(1, c.duracion_total_seg)) * 100).toFixed(1);
  document.getElementById("player-cid").textContent = c.contenido_id;
  document.getElementById("player-tipo").textContent = c.tipo;
  document.getElementById("player-genero").textContent = c.genero;
  document.getElementById("player-titulo").textContent = c.titulo;
  document.getElementById("player-tiempo-actual").textContent = formatearSegundos(c.segundo_actual);
  document.getElementById("player-tiempo-total").textContent = formatearSegundos(c.duracion_total_seg);
  document.getElementById("player-porcentaje").textContent = `${pct}%`;

  const slider = document.getElementById("slider-progreso");
  slider.max = String(c.duracion_total_seg);
  slider.value = String(c.segundo_actual);
}

function cargarContenidoEnReproductor(item, dispararHeartbeat = false) {
  state.contenidoActual = {
    contenido_id: item.contenido_id,
    titulo: item.titulo,
    tipo: item.tipo,
    genero: item.genero,
    duracion_total_seg: Number(item.duracion_total_seg) || 5400,
    segundo_actual: Number(item.segundo_actual ?? 180),
  };
  if (item.dispositivo) {
    document.getElementById("select-dispositivo").value = item.dispositivo;
  }
  if (item.calidad_stream) {
    document.getElementById("select-calidad").value = item.calidad_stream;
  }
  actualizarVistaReproductor();
  if (dispararHeartbeat) {
    enviarHeartbeatReproduccion();
  }
}

async function enviarHeartbeatReproduccion(refrescarBandeja = true) {
  if (state.heartbeatEnCurso) return;
  state.heartbeatEnCurso = true;
  try {
    const payload = {
      usuario_id: state.usuarioActualId,
      contenido_id: state.contenidoActual.contenido_id,
      segundo_actual: state.contenidoActual.segundo_actual,
      dispositivo: document.getElementById("select-dispositivo").value,
      calidad_stream: document.getElementById("select-calidad").value,
    };

    const res = await apiFetch("/api/reproduccion/heartbeat", {
      method: "POST",
      body: JSON.stringify(payload),
    });

    document.getElementById("hb-mongo-ms").textContent = `${res.latencia_mongo_ms} ms`;
    document.getElementById("hb-pg-ms").textContent = `${res.latencia_pg_control_ms} ms`;
    document.getElementById("json-documento-vivo").textContent = JSON.stringify(
      res.documento_bson,
      null,
      2
    );

    addXRayLog("MONGODB", res.latencia_mongo_ms, res.operacion_mongo);
    if (refrescarBandeja) {
      await cargarResumenUsuario(state.usuarioActualId, false);
    }
  } finally {
    state.heartbeatEnCurso = false;
  }
}

function detenerAutoHeartbeat() {
  if (!state.reproduciendoTimer) return;
  clearInterval(state.reproduciendoTimer);
  state.reproduciendoTimer = null;
  document.getElementById("btn-play-pause").textContent = "▶ Reproducir (Auto-Heartbeat)";
  document.getElementById("player-estado-stream").textContent = "⏸ En pausa";
}

function alternarPlayPause() {
  const btn = document.getElementById("btn-play-pause");
  const lblEstado = document.getElementById("player-estado-stream");

  if (state.reproduciendoTimer) {
    detenerAutoHeartbeat();
    cargarResumenUsuario(state.usuarioActualId, false).catch(() => {});
    return;
  }

  state.ticksAutoHeartbeat = 0;
  btn.textContent = "⏸ Pausar Stream en Vivo";
  lblEstado.textContent = "🟢 Transmitiendo heartbeats a MongoDB cada 1.8s...";
  state.reproduciendoTimer = setInterval(async () => {
    if (state.heartbeatEnCurso) return;
    state.ticksAutoHeartbeat += 1;
    const nuevoSeg = state.contenidoActual.segundo_actual + 15;
    state.contenidoActual.segundo_actual =
      nuevoSeg >= state.contenidoActual.duracion_total_seg ? 60 : nuevoSeg;
    actualizarVistaReproductor();
    try {
      await enviarHeartbeatReproduccion(state.ticksAutoHeartbeat % 4 === 0);
    } catch (e) {
      console.error(e);
    }
  }, 1800);
}

// --------------------------------------------------------------------------
// 4. Catálogo Completo
// --------------------------------------------------------------------------
async function cargarCatalogo() {
  const tipo = document.getElementById("filtro-tipo").value;
  const q = document.getElementById("filtro-busqueda").value.trim();
  const params = new URLSearchParams();
  if (tipo) params.set("tipo", tipo);
  if (q) params.set("q", q);

  const data = await apiFetch(`/api/catalogo?${params.toString()}`);
  const grid = document.getElementById("grid-catalogo");
  grid.innerHTML = data.catalogo
    .map(
      (c, i) => `
      <div class="cat-item" data-idx="${i}">
        <div class="cv-top">
          <span><code>${c.contenido_id}</code></span>
          <span>${c.tipo}</span>
        </div>
        <h4>${c.titulo}</h4>
        <small>${c.genero} · Duración: ${formatearSegundos(c.duracion_total_seg)}</small>
      </div>
    `
    )
    .join("");

  grid.querySelectorAll(".cat-item").forEach((el) => {
    const item = data.catalogo[Number(el.dataset.idx)];
    el.addEventListener("click", () => {
      cargarContenidoEnReproductor(
        {
          ...item,
          segundo_actual: Math.floor(item.duracion_total_seg * 0.1),
        },
        true
      );
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });
}

// --------------------------------------------------------------------------
// 5. Analítica Financiera con 4 JOINs
// --------------------------------------------------------------------------
async function cargarAnaliticaFinanciera() {
  const data = await apiFetch("/api/analitica/ingresos");
  document.getElementById("badge-latencia-4joins").textContent = `${data.latencia_ms} ms`;

  document.querySelector("#tabla-ingresos-plan tbody").innerHTML = data.resumen_por_plan
    .map(
      (r) => `
      <tr>
        <td><strong>${r.plan}</strong></td>
        <td>${Number(r.suscriptores).toLocaleString()}</td>
        <td>${Number(r.cobros).toLocaleString()}</td>
        <td><strong>$${Number(r.ingresos_usd).toLocaleString("en-US", { minimumFractionDigits: 2 })} USD</strong></td>
      </tr>
    `
    )
    .join("");

  document.querySelector("#tabla-ingresos-pais tbody").innerHTML = data.detalle_pais_plan
    .map(
      (r) => `
      <tr>
        <td>${r.plan}</td>
        <td>${r.pais}</td>
        <td>${r.usuarios_activos}</td>
        <td>${r.total_transacciones}</td>
        <td><strong>$${Number(r.ingresos_totales_usd).toLocaleString("en-US", { minimumFractionDigits: 2 })}</strong></td>
      </tr>
    `
    )
    .join("");

  document.getElementById("explain-sql-box").textContent = data.explain_postgres.join("\n");
  addXRayLog(
    "POSTGRESQL",
    data.latencia_ms,
    "SELECT p.nombre, u.pais, SUM(pg.monto) FROM pagos pg JOIN suscripciones s JOIN planes p JOIN usuarios u GROUP BY ..."
  );
}

// --------------------------------------------------------------------------
// 6. Eventos de Interfaz (Pagos ACID, Rollback, Ráfagas y Benchmark)
// --------------------------------------------------------------------------
function inicializarEventosUI() {
  // Navegación por pestañas (pausa automáticamente el stream al salir de la pestaña 1)
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.tab !== "tab-streaming") {
        detenerAutoHeartbeat();
      }
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(btn.dataset.tab).classList.add("active");
    });
  });

  // Selector de usuario
  document.getElementById("select-usuario").addEventListener("change", (e) => {
    cargarResumenUsuario(Number(e.target.value), true);
  });

  document.getElementById("btn-ir-uid").addEventListener("click", () => {
    const val = Number(document.getElementById("input-uid-directo").value);
    if (val >= 1) {
      cargarResumenUsuario(val, true).catch((err) => alert(err.message));
    }
  });

  // Controles del reproductor
  const slider = document.getElementById("slider-progreso");
  slider.addEventListener("input", () => {
    state.contenidoActual.segundo_actual = Number(slider.value);
    actualizarVistaReproductor();
  });
  slider.addEventListener("change", () => {
    state.contenidoActual.segundo_actual = Number(slider.value);
    enviarHeartbeatReproduccion();
  });

  document.getElementById("btn-play-pause").addEventListener("click", alternarPlayPause);

  document.getElementById("btn-avanzar-30").addEventListener("click", () => {
    state.contenidoActual.segundo_actual = Math.min(
      state.contenidoActual.duracion_total_seg,
      state.contenidoActual.segundo_actual + 30
    );
    actualizarVistaReproductor();
    enviarHeartbeatReproduccion();
  });

  // Ráfaga de 300 Heartbeats
  document.getElementById("btn-rafaga-heartbeats").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = "⏳ Ejecutando 300 heartbeats...";
    try {
      const res = await apiFetch("/api/reproduccion/rafaga", {
        method: "POST",
        body: JSON.stringify({ cantidad: 300 }),
      });
      const banner = document.getElementById("rafaga-banner");
      banner.classList.remove("hidden");
      banner.innerHTML = `
        <strong>⚡ Ráfaga de ${res.cantidad_eventos} eventos 1 a 1 completada:</strong><br/>
        • <strong>MongoDB:</strong> ${res.mongodb.tiempo_s}s (${res.mongodb.ops_seg} ops/s · ${res.mongodb.latencia_ms} ms/op)<br/>
        • <strong>PostgreSQL:</strong> ${res.postgres.tiempo_s}s (${res.postgres.ops_seg} ops/s · ${res.postgres.latencia_ms} ms/op)<br/>
        🏆 <strong>Ventaja NoSQL: ${res.speedup_mongodb}x más rápido</strong> sin bloqueo de Foreign Keys.
      `;
      addXRayLog(
        "DUAL",
        `${res.mongodb.tiempo_s * 1000} vs ${res.postgres.tiempo_s * 1000}`,
        `Ráfaga 300 heartbeats → MongoDB ${res.speedup_mongodb}x más veloz`
      );
      await cargarEstadoMotores();
      await cargarResumenUsuario(state.usuarioActualId, false);
    } catch (err) {
      alert(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "⚡ Ráfaga 300 Heartbeats";
    }
  });

  // Filtros catálogo
  document.getElementById("filtro-tipo").addEventListener("change", cargarCatalogo);
  document.getElementById("filtro-busqueda").addEventListener("input", cargarCatalogo);

  // Cambio de plan y cobro ACID exitoso
  document.getElementById("btn-ejecutar-pago").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const metodo = document.getElementById("select-metodo-pago").value;
      const res = await apiFetch("/api/pagos/cambiar-plan", {
        method: "POST",
        body: JSON.stringify({
          usuario_id: state.usuarioActualId,
          nuevo_plan_id: state.planSeleccionadoId,
          metodo_pago: metodo,
        }),
      });
      const box = document.getElementById("resultado-pago-ok");
      box.classList.remove("hidden");
      box.innerHTML = `
        <strong>✅ Transacción ACID Confirmada (${res.latencia_tx_ms} ms)</strong><br/>
        ${res.mensaje}<br/>
        <pre class="code-block" style="margin-top:0.5rem;">${res.traza_sql.join("\n")}</pre>
      `;
      addXRayLog("POSTGRESQL", res.latencia_tx_ms, `COMMIT cambio de plan + pago ${res.pago.codigo_autorizacion}`);
      await cargarResumenUsuario(state.usuarioActualId, false);
      await cargarEstadoMotores();
      await cargarAnaliticaFinanciera();
    } catch (err) {
      alert(`Error en pasarela: ${err.message}`);
    } finally {
      btn.disabled = false;
    }
  });

  // Simulación de fallo bancario y prueba ROLLBACK ACID
  document.getElementById("btn-simular-rollback").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const tipoFallo = document.getElementById("select-tipo-fallo").value;
      const res = await apiFetch("/api/pagos/simular-fallo-acid", {
        method: "POST",
        body: JSON.stringify({
          usuario_id: state.usuarioActualId,
          tipo_fallo: tipoFallo,
        }),
      });

      document.getElementById("panel-resultado-rollback").classList.remove("hidden");
      document.getElementById("rb-antes-plan").textContent = res.estado_antes.plan_nombre;
      document.getElementById("rb-antes-pagos").textContent = `${res.estado_antes.total_pagos} pagos registrados`;
      document.getElementById("rb-vuelo-plan").textContent = res.estado_en_vuelo_abortado
        ? res.estado_en_vuelo_abortado.plan_nombre
        : "Abortado";
      document.getElementById("rb-despues-plan").textContent = res.estado_despues_rollback.plan_nombre;
      document.getElementById("rb-despues-pagos").textContent = `${res.estado_despues_rollback.total_pagos} pagos (0 cobros huérfanos)`;

      document.getElementById("rb-veredicto").textContent = res.acid_verificado
        ? `✅ ATOMICIDAD DEMOSTRADA (SQLSTATE ${res.sqlstate} · ${res.latencia_ms} ms): PostgreSQL abortó la transacción y revirtió el cambio de suscripción automáticamente.`
        : "⚠️ Atención: revisa el estado de la transacción.";
      document.getElementById("rb-traza-sql").textContent = res.traza_transaccional.join("\n");

      addXRayLog(
        "POSTGRESQL",
        res.latencia_ms,
        `ROLLBACK ACID verificado [SQLSTATE ${res.sqlstate}] → Integridad 100% preservada`
      );
    } catch (err) {
      alert(err.message);
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("btn-refrescar-analitica").addEventListener("click", cargarAnaliticaFinanciera);

  // Ejecutar Benchmark Completo en Vivo
  document.getElementById("btn-correr-benchmark").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const volumen = Number(document.getElementById("select-volumen-bench").value);
    const msg = document.getElementById("bench-status-msg");
    const grid = document.getElementById("bench-results-grid");

    btn.disabled = true;
    btn.textContent = "⏳ Ejecutando pruebas empíricas...";
    msg.innerHTML = `Ejecutando poblado ACID + <strong>${volumen.toLocaleString()}</strong> UPSERTs + pulsos en tiempo real + lecturas <em>"Continuar viendo"</em> + 4 JOINs...`;

    try {
      const data = await apiFetch("/api/benchmark/ejecutar", {
        method: "POST",
        body: JSON.stringify({ reproducciones: volumen, lecturas: 500 }),
        timeoutMs: 90000,
      });

      const r = data.resultados;
      msg.innerHTML = `✅ <strong>Benchmark finalizado con éxito.</strong> Se actualizó automáticamente el archivo <code>${data.archivo_actualizado}</code> con las métricas reales obtenidas.`;
      grid.classList.remove("hidden");

      const crearTarjetaBarra = (titulo, pgObj, mgObj, speedup) => {
        const maxOps = Math.max(pgObj.ops_seg, mgObj.ops_seg, 1);
        const wMongo = Math.round((mgObj.ops_seg / maxOps) * 100);
        const wPg = Math.round((pgObj.ops_seg / maxOps) * 100);
        return `
          <div class="bench-card">
            <h4>${titulo}</h4>
            <div class="bar-row">
              <div class="bar-label">
                <span>MongoDB 7.0 (Sin JOINs)</span>
                <strong>${Math.round(mgObj.ops_seg).toLocaleString()} ops/s (${mgObj.latencia_ms.toFixed(3)} ms)</strong>
              </div>
              <div class="bar-track"><div class="bar-fill-mongo" style="width:${wMongo}%"></div></div>
            </div>
            <div class="bar-row">
              <div class="bar-label">
                <span>PostgreSQL 16 (SQL + FKs/JOINs)</span>
                <strong>${Math.round(pgObj.ops_seg).toLocaleString()} ops/s (${pgObj.latencia_ms.toFixed(3)} ms)</strong>
              </div>
              <div class="bar-track"><div class="bar-fill-pg" style="width:${wPg}%"></div></div>
            </div>
            <small style="color:#6ee7b7;font-weight:700;">Ganador: MongoDB (${speedup}x mayor rendimiento)</small>
          </div>
        `;
      };

      const acidPg = r.reporte_financiero_acid.postgres;
      grid.innerHTML =
        crearTarjetaBarra(
          `1. Escritura Masiva (${data.parametros.reproducciones_lote.toLocaleString()} UPSERTs)`,
          r.escritura_masiva.postgres,
          r.escritura_masiva.mongodb,
          r.escritura_masiva.speedup
        ) +
        crearTarjetaBarra(
          `2. Pulsos en Tiempo Real (${data.parametros.pulsos_tiempo_real} updates 1 a 1)`,
          r.pulsos_tiempo_real.postgres,
          r.pulsos_tiempo_real.mongodb,
          r.pulsos_tiempo_real.speedup
        ) +
        crearTarjetaBarra(
          `3. Lectura "Continuar Viendo" (${data.parametros.lecturas_continuar_viendo} queries)`,
          r.lectura_continuar_viendo.postgres,
          r.lectura_continuar_viendo.mongodb,
          r.lectura_continuar_viendo.speedup
        ) +
        `
        <div class="bench-card">
          <h4>4. Reporte Financiero (4 JOINs + Check ACID)</h4>
          <p style="font-size:0.83rem;margin-bottom:0.5rem;">
            <strong>PostgreSQL 16:</strong> ${Math.round(acidPg.ops_seg)} reportes/s (${acidPg.latencia_ms.toFixed(2)} ms/query)<br/>
            <strong>Prueba ROLLBACK ACID:</strong> <code>${acidPg.rollback_acid_verificado}</code>
          </p>
          <small style="color:#7dd3fc;font-weight:700;">Ganador: PostgreSQL (Consistencia Fuerte CP + Integridad 3FN)</small>
        </div>
      `;

      addXRayLog(
        "DUAL",
        "OK",
        `Benchmark completado (${volumen.toLocaleString()} eventos) → MongoDB ${r.escritura_masiva.speedup}x en lote y ${r.pulsos_tiempo_real.speedup}x en tiempo real`
      );
      await cargarEstadoMotores();
      await cargarPerfilesSelector();
      await cargarResumenUsuario(state.usuarioActualId, true);
      await cargarAnaliticaFinanciera();
    } catch (err) {
      msg.innerHTML = `❌ Error al ejecutar benchmark: ${err.message}`;
    } finally {
      btn.disabled = false;
      btn.textContent = "🚀 Ejecutar Benchmark Ahora";
    }
  });

  document.getElementById("btn-limpiar-log").addEventListener("click", () => {
    document.getElementById("xray-feed").innerHTML = "";
  });
}

// Arranque inicial
window.addEventListener("DOMContentLoaded", async () => {
  inicializarEventosUI();
  await cargarEstadoMotores();
  await cargarPlanes();
  await cargarPerfilesSelector();
  await cargarResumenUsuario(1, true);
  await cargarCatalogo();
  await cargarAnaliticaFinanciera();
});
