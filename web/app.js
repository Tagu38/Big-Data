/* ==========================================================================
   STREAMLAB - INTERFAZ TRANSACCIONAL + DASHBOARD DE NEGOCIO (ENTREGABLE 3)
   100% bajo demanda (cero timers en bucle, cero bloqueo de conexiones o RAM)
   ========================================================================== */

const state = {
  usuarioActualId: 1,
  planSeleccionadoId: 3,
  planes: [],
  ultimoPagoRegistradoId: null,
  ultimaTransaccionResumen: null,
  contenidoActual: {
    contenido_id: "CNT-0001",
    titulo: "El Algoritmo Infinito",
    tipo: "PELICULA",
    genero: "Ciencia Ficción",
    duracion_total_seg: 7200,
    segundo_actual: 1200,
  },
};

const NOMBRES_DEMO_RAPIDOS = [
  ["Camila Valdés Soto", "Chile"],
  ["Ignacio Morales Rojas", "Chile"],
  ["Valentina Herrera Díaz", "Argentina"],
  ["Sebastián Castro Ruiz", "México"],
  ["Martina Gómez Vargas", "Colombia"],
  ["Cristóbal Núñez Tapia", "Perú"],
];

function formatearSegundos(totalSeg) {
  const s = Math.max(0, Math.floor(Number(totalSeg) || 0));
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return hrs > 0 ? `${pad(hrs)}:${pad(mins)}:${pad(secs)}` : `${pad(mins)}:${pad(secs)}`;
}

function fmtUSD(num) {
  return "$" + Number(num || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function addXRayLog(motor, latenciaMs, detalle) {
  const feed = document.getElementById("xray-feed");
  if (!feed) return;
  const div = document.createElement("div");
  const ts = new Date().toLocaleTimeString("es-CL", { hour12: false });
  const cls = motor === "MONGODB" ? "log-mongo" : motor === "POSTGRESQL" ? "log-pg" : "log-dual";
  div.className = `log-entry ${cls}`;
  div.textContent = `[${ts}] [${motor}] (${latenciaMs} ms) → ${detalle}`;
  feed.prepend(div);
  while (feed.children.length > 50) {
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

function activarPestana(tabId) {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabId);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === tabId);
  });
  window.scrollTo({ top: 0, behavior: "smooth" });
}

// --------------------------------------------------------------------------
// 1. Estado de Motores e Índices
// --------------------------------------------------------------------------
async function cargarEstadoMotores() {
  const data = await apiFetch("/api/status");
  const pg = data.postgres;
  const mg = data.mongodb;

  document.getElementById("pill-pg").classList.add("online");
  document.getElementById("pill-mongo").classList.add("online");

  document.getElementById("pill-pg-meta").textContent =
    `:${pg.puerto} · ${Number(pg.metricas.total_usuarios).toLocaleString()} clientes · ${fmtUSD(pg.metricas.ingresos_usd)}`;
  document.getElementById("pill-mongo-meta").textContent =
    `:${mg.puerto} · ${Number(mg.documentos_activos).toLocaleString()} streams · ${mg.latencia_ms} ms`;

  document.getElementById("lista-indices-mongo").innerHTML = mg.indices
    .map(
      (idx) => `
      <div class="index-item">
        <strong>${idx.nombre} ${idx.unico ? '<span class="chip chip-mongo">UNIQUE</span>' : ""}</strong>
        <code>${JSON.stringify(idx.claves)}</code>
      </div>`
    )
    .join("");

  document.getElementById("lista-indices-pg").innerHTML = pg.indices
    .map(
      (idx) => `
      <div class="index-item">
        <strong>${idx.tablename} → ${idx.indexname}</strong>
        <code>${idx.indexdef}</code>
      </div>`
    )
    .join("");
}

// --------------------------------------------------------------------------
// 2. Planes, Perfiles y Formulario de Alta
// --------------------------------------------------------------------------
function generarDatosDemoAleatorios() {
  const [nombre, pais] = NOMBRES_DEMO_RAPIDOS[Math.floor(Math.random() * NOMBRES_DEMO_RAPIDOS.length)];
  const sufijo = Math.floor(100 + Math.random() * 899);
  const slug = nombre
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .split(" ")
    .slice(0, 2)
    .join(".");
  document.getElementById("alta-nombre").value = nombre;
  document.getElementById("alta-email").value = `${slug}.${sufijo}@streamlab.cl`;
  document.getElementById("alta-pais").value = pais;
}

async function cargarPlanes() {
  const data = await apiFetch("/api/planes");
  state.planes = data.planes;

  const selAlta = document.getElementById("alta-plan");
  selAlta.innerHTML = state.planes
    .map(
      (p) =>
        `<option value="${p.plan_id}" ${Number(p.plan_id) === 4 ? "selected" : ""}>${p.nombre} — $${Number(p.precio_mensual).toFixed(2)} USD (${p.calidad_maxima})</option>`
    )
    .join("");

  renderizarTarjetasPlanes();
}

function renderizarTarjetasPlanes() {
  const grid = document.getElementById("grid-planes");
  grid.innerHTML = state.planes
    .map(
      (p) => `
      <div class="plan-option ${Number(p.plan_id) === Number(state.planSeleccionadoId) ? "selected" : ""}" data-plan-id="${p.plan_id}">
        <strong>${p.nombre}</strong>
        <span class="plan-price">$${Number(p.precio_mensual).toFixed(2)} <small>/mes</small></span>
        <small>${p.calidad_maxima} · ${p.pantallas_simultaneas} pant.</small>
      </div>`
    )
    .join("");

  grid.querySelectorAll(".plan-option").forEach((card) => {
    card.addEventListener("click", () => {
      state.planSeleccionadoId = Number(card.dataset.planId);
      renderizarTarjetasPlanes();
    });
  });
}

async function cargarPerfilesSelector() {
  const data = await apiFetch("/api/perfiles");
  const sel = document.getElementById("select-usuario");
  sel.innerHTML = data.perfiles
    .map((u) => `<option value="${u.usuario_id}">#${u.usuario_id} · ${u.nombre_completo} (${u.plan_nombre})</option>`)
    .join("");
  if ([...sel.options].some((o) => Number(o.value) === state.usuarioActualId)) {
    sel.value = String(state.usuarioActualId);
  }
}

function mostrarEvidenciaCommitEnPanel(info) {
  document.getElementById("evidencia-vacia").classList.add("hidden");
  document.getElementById("panel-resultado-rollback").classList.add("hidden");
  document.getElementById("evidencia-commit-panel").classList.remove("hidden");

  const ev = info.evidencia_sql;
  document.getElementById("evidencia-estado-badge").textContent = `COMMIT OK · Pago #${ev.pago_id}`;
  document.getElementById("evidencia-resumen-msg").innerHTML = `
    <strong>✅ Transacción Persistida y Verificada en Base de Datos (${info.latencia_tx_ms} ms)</strong><br/>
    ${info.mensaje}
  `;

  document.getElementById("evidencia-sql-grid").innerHTML = `
    <div class="ev-item"><span>usuario_id (PK)</span><strong>#${ev.usuario_id} · ${ev.nombre_completo}</strong></div>
    <div class="ev-item"><span>email (UNIQUE)</span><strong>${ev.email}</strong></div>
    <div class="ev-item"><span>país / estado</span><strong>${ev.pais} · ${ev.estado_cuenta || "ACTIVO"}</strong></div>
    <div class="ev-item"><span>suscripcion_id (FK)</span><strong>#${ev.suscripcion_id} (${ev.plan_nombre})</strong></div>
    <div class="ev-item"><span>pago_id (PK) / Monto</span><strong>#${ev.pago_id} · $${Number(ev.monto).toFixed(2)} ${ev.moneda}</strong></div>
    <div class="ev-item"><span>codigo_autorizacion</span><strong><code>${ev.codigo_autorizacion}</code></strong></div>
    <div class="ev-item"><span>metodo_pago / estado</span><strong>${ev.metodo_pago} · ${ev.estado_pago}</strong></div>
    <div class="ev-item"><span>fecha_pago (BD)</span><strong>${String(ev.fecha_pago).replace("T", " ").slice(0, 19)}</strong></div>
  `;

  document.getElementById("evidencia-traza-sql").textContent = (info.traza_sql || []).join("\n");
  document.getElementById("evidencia-cmd-psql").textContent = info.comando_verificacion_psql || "";

  const bloqueMongo = document.getElementById("bloque-evidencia-mongo");
  if (info.evidencia_mongo) {
    bloqueMongo.classList.remove("hidden");
    document.getElementById("evidencia-json-mongo").textContent = JSON.stringify(info.evidencia_mongo, null, 2);
  } else {
    bloqueMongo.classList.add("hidden");
  }
}

// --------------------------------------------------------------------------
// 3. Dashboard Ejecutivo del Negocio (/api/dashboard/negocio)
// --------------------------------------------------------------------------
function renderBarras(containerId, items, labelFn, valueFn, subFn, fillClass) {
  const el = document.getElementById(containerId);
  if (!el) return;
  const maxVal = Math.max(...items.map(valueFn), 1);
  el.innerHTML = items
    .map((it) => {
      const val = valueFn(it);
      const pct = Math.max(4, Math.round((val / maxVal) * 100));
      return `
        <div class="vbar-item">
          <div class="vbar-head">
            <strong>${labelFn(it)}</strong>
            <span>${subFn(it)}</span>
          </div>
          <div class="vbar-track">
            <div class="${fillClass}" style="width:${pct}%"></div>
          </div>
        </div>
      `;
    })
    .join("");
}

async function cargarDashboardNegocio() {
  const data = await apiFetch("/api/dashboard/negocio");
  const k = data.kpis;

  document.getElementById("dash-lat-pg").textContent = `SQL: ${data.latencia_pg_ms} ms`;
  document.getElementById("dash-lat-mongo").textContent = `NoSQL: ${data.latencia_mongo_ms} ms`;

  // Banner si hay una transacción recién registrada en esta sesión
  const banner = document.getElementById("dash-highlight-banner");
  if (state.ultimaTransaccionResumen) {
    const tx = state.ultimaTransaccionResumen;
    banner.classList.remove("hidden");
    banner.innerHTML = `
      <strong>🟢 Transacción Recogida en Vivo desde PostgreSQL:</strong>
      Pago <code>#${tx.pago_id}</code> (<code>${tx.codigo_autorizacion}</code>) de <strong>${tx.nombre_completo}</strong>
      por <strong>$${Number(tx.monto).toFixed(2)} USD</strong> (${tx.plan_nombre} · ${tx.metodo_pago}) ya está sumado en los KPIs y resaltado en la fila #1 abajo.
    `;
  }

  // 5 KPIs Ejecutivos
  document.getElementById("dash-kpis").innerHTML = `
    <div class="kpi-card kpi-pg">
      <span>Ingresos Totales Aprobados</span>
      <strong>${fmtUSD(k.ingresos_totales_usd)}</strong>
      <small>${Number(k.pagos_aprobados).toLocaleString()} cobros válidos en PostgreSQL</small>
    </div>
    <div class="kpi-card kpi-pg">
      <span>Ingreso Mensual Recurrente (MRR)</span>
      <strong>${fmtUSD(k.mrr_usd)}</strong>
      <small>Cartera contractual vigente</small>
    </div>
    <div class="kpi-card kpi-pg">
      <span>Suscriptores Activos</span>
      <strong>${Number(k.usuarios_activos).toLocaleString()}</strong>
      <small>${Number(k.suscripciones_vigentes).toLocaleString()} suscripciones vigentes</small>
    </div>
    <div class="kpi-card kpi-pg">
      <span>Ticket Promedio Mensual (ARPU)</span>
      <strong>${fmtUSD(k.arpu_usd)}</strong>
      <small>Ingreso medio por suscriptor</small>
    </div>
    <div class="kpi-card kpi-mongo">
      <span>Streams Activos en MongoDB</span>
      <strong>${Number(k.reproducciones_activas_nosql).toLocaleString()}</strong>
      <small>Bandejas "Continuar viendo" sin JOINs</small>
    </div>
  `;

  // Tabla de últimas transacciones almacenadas en PostgreSQL
  document.querySelector("#tabla-ultimas-transacciones tbody").innerHTML = data.ultimas_transacciones_bd
    .map((tx) => {
      const esNueva = state.ultimoPagoRegistradoId && Number(tx.pago_id) === Number(state.ultimoPagoRegistradoId);
      return `
        <tr class="${esNueva ? "row-new-tx" : ""}">
          <td><strong>#${tx.pago_id}</strong> ${esNueva ? '<span class="badge-new">★ NUEVA EN BD</span>' : ""}</td>
          <td><code>${tx.codigo_autorizacion}</code></td>
          <td><strong>#${tx.usuario_id} · ${tx.nombre_completo}</strong><br/><small style="color:#94a3b8;">${tx.email}</small></td>
          <td>${tx.pais}</td>
          <td>${tx.plan_nombre}</td>
          <td>${tx.metodo_pago}</td>
          <td><strong>$${Number(tx.monto).toFixed(2)} ${tx.moneda}</strong></td>
          <td>${String(tx.fecha_pago).replace("T", " ").slice(0, 19)}</td>
        </tr>
      `;
    })
    .join("");

  // Gráficos de barras ejecutivos
  renderBarras(
    "chart-por-plan",
    data.por_plan,
    (p) => `${p.plan} ($${Number(p.precio_mensual).toFixed(2)})`,
    (p) => Number(p.ingresos_usd),
    (p) => `${fmtUSD(p.ingresos_usd)} · ${Number(p.suscriptores).toLocaleString()} suscriptores`,
    "vbar-fill-pg"
  );

  renderBarras(
    "chart-por-pais",
    data.por_pais,
    (p) => p.pais,
    (p) => Number(p.ingresos_usd),
    (p) => `${fmtUSD(p.ingresos_usd)} (${p.usuarios} clientes · ${p.cobros} cobros)`,
    "vbar-fill-pg"
  );

  renderBarras(
    "chart-por-metodo",
    data.por_metodo_pago,
    (m) => m.metodo_pago,
    (m) => Number(m.ingresos_usd),
    (m) => `${fmtUSD(m.ingresos_usd)} · ${Number(m.transacciones).toLocaleString()} pagos`,
    "vbar-fill-amber"
  );

  renderBarras(
    "chart-top-contenidos",
    data.engagement_nosql.top_contenidos,
    (c) => `${c.titulo} (${c.tipo})`,
    (c) => Number(c.espectadores),
    (c) => `${c.espectadores} espectadores · Avance medio ${c.avance_promedio}%`,
    "vbar-fill-mongo"
  );

  document.getElementById("chips-dispositivos").innerHTML = data.engagement_nosql.por_dispositivo
    .map((d) => `<span class="chip chip-mongo">${d.dispositivo}: <strong>${Number(d.streams).toLocaleString()}</strong></span>`)
    .join("");

  document.querySelector("#tabla-ultimas-reproducciones tbody").innerHTML = data.engagement_nosql.ultimas_reproducciones
    .map(
      (r) => `
      <tr>
        <td><strong>#${r.usuario_id}</strong></td>
        <td><code>${r.contenido_id}</code></td>
        <td>${r.titulo_contenido}</td>
        <td>${formatearSegundos(r.segundo_actual)} / ${formatearSegundos(r.duracion_total_seg)} (${r.porcentaje_avance}%)</td>
        <td>${r.dispositivo || "-"}</td>
        <td>${r.calidad_stream || "-"}</td>
        <td>${String(r.ultima_actualizacion).replace("T", " ").slice(0, 19)}</td>
      </tr>`
    )
    .join("");

  addXRayLog(
    "DUAL",
    `${data.latencia_pg_ms}ms SQL + ${data.latencia_mongo_ms}ms NoSQL`,
    "Dashboard de Negocio actualizado (KPIs, ingresos por plan/país, últimas transacciones y agregación MongoDB)"
  );
}

// --------------------------------------------------------------------------
// 4. Resumen del Usuario Seleccionado y Reproductor Manual NoSQL
// --------------------------------------------------------------------------
async function cargarResumenUsuario(usuarioId, sincronizarReproductor = true) {
  state.usuarioActualId = Number(usuarioId);
  const data = await apiFetch(`/api/usuario/${state.usuarioActualId}/resumen`);
  const perfil = data.perfil_relacional;
  const cv = data.continuar_viendo_nosql;
  const tel = data.telemetria_consulta;

  state.planSeleccionadoId = Number(perfil.plan_id);
  renderizarTarjetasPlanes();

  const sel = document.getElementById("select-usuario");
  if (![...sel.options].some((o) => Number(o.value) === state.usuarioActualId)) {
    const opt = document.createElement("option");
    opt.value = String(perfil.usuario_id);
    opt.textContent = `#${perfil.usuario_id} · ${perfil.nombre_completo} (${perfil.plan_nombre})`;
    sel.prepend(opt);
  }
  sel.value = String(state.usuarioActualId);

  document.getElementById("player-plan-badge").textContent =
    `#${perfil.usuario_id} ${perfil.nombre_completo} · ${perfil.plan_nombre}`;
  document.getElementById("cv-nombre-usuario").textContent = `— ${perfil.nombre_completo} (#${perfil.usuario_id})`;
  document.getElementById("badge-cv-mongo").textContent = `MongoDB (0 JOINs): ${tel.latencia_mongo_continuar_viendo_ms} ms`;
  document.getElementById("badge-cv-pg").textContent = `SQL Equivalente (2 JOINs): ${tel.latencia_pg_continuar_viendo_joins_ms} ms`;

  document.getElementById("box-perfil-relacional").innerHTML = `
    <div class="sub-field"><span>Suscriptor</span><strong>#${perfil.usuario_id} · ${perfil.nombre_completo}</strong></div>
    <div class="sub-field"><span>Correo Único</span><strong>${perfil.email}</strong></div>
    <div class="sub-field"><span>País / Estado</span><strong>${perfil.pais} · ${perfil.estado_cuenta}</strong></div>
    <div class="sub-field"><span>Plan Vigente</span><strong>${perfil.plan_nombre} ($${Number(perfil.precio_mensual).toFixed(2)})</strong></div>
  `;

  document.querySelector("#tabla-pagos-usuario tbody").innerHTML = data.pagos_recientes
    .map(
      (pg) => `
      <tr>
        <td>#${pg.pago_id}</td>
        <td><code>${pg.codigo_autorizacion}</code></td>
        <td>${pg.metodo_pago}</td>
        <td><strong>$${Number(pg.monto).toFixed(2)}</strong></td>
        <td><span class="chip chip-mongo">${pg.estado_pago}</span></td>
        <td>${String(pg.fecha_pago).replace("T", " ").slice(0, 19)}</td>
      </tr>`
    )
    .join("");

  const gridCv = document.getElementById("grid-continuar-viendo");
  if (cv.length === 0) {
    gridCv.innerHTML = `<p class="section-desc">Sin reproducciones activas para este usuario.</p>`;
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
              <button class="btn btn-sm btn-primary btn-reanudar" type="button">▶ Cargar</button>
            </div>
          </div>
        </div>`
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
      const p0 = cv[0];
      cargarContenidoEnReproductor({
        contenido_id: p0.contenido_id,
        titulo: p0.titulo_contenido,
        tipo: p0.tipo || "PELICULA",
        genero: p0.genero || "Streaming",
        duracion_total_seg: p0.duracion_total_seg || 5400,
        segundo_actual: p0.segundo_actual || 300,
        dispositivo: p0.dispositivo,
        calidad_stream: p0.calidad_stream,
      });
      document.getElementById("json-documento-vivo").textContent = JSON.stringify(p0, null, 2);
    }
  }
}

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

function cargarContenidoEnReproductor(item, guardarPulso = false) {
  state.contenidoActual = {
    contenido_id: item.contenido_id,
    titulo: item.titulo,
    tipo: item.tipo,
    genero: item.genero,
    duracion_total_seg: Number(item.duracion_total_seg) || 5400,
    segundo_actual: Number(item.segundo_actual ?? 180),
  };
  actualizarVistaReproductor();
  if (guardarPulso) {
    enviarHeartbeatManual();
  }
}

async function enviarHeartbeatManual() {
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
  document.getElementById("player-estado-stream").textContent = `✅ Guardado en MongoDB (${res.latencia_mongo_ms} ms)`;
  document.getElementById("json-documento-vivo").textContent = JSON.stringify(res.documento_bson, null, 2);

  addXRayLog("MONGODB", res.latencia_mongo_ms, res.operacion_mongo);
  await cargarResumenUsuario(state.usuarioActualId, false);
  await cargarEstadoMotores();
}

async function cargarCatalogo() {
  const tipo = document.getElementById("filtro-tipo").value;
  const q = document.getElementById("filtro-busqueda").value.trim();
  const params = new URLSearchParams();
  if (tipo) params.set("tipo", tipo);
  if (q) params.set("q", q);

  const data = await apiFetch(`/api/catalogo?${params.toString()}`);

  // Poblar también el selector de primera reproducción en el formulario de Alta si está vacío
  const selAltaCont = document.getElementById("alta-contenido");
  if (selAltaCont.options.length === 0) {
    selAltaCont.innerHTML = data.catalogo
      .slice(0, 15)
      .map((c) => `<option value="${c.contenido_id}">${c.contenido_id} · ${c.titulo} (${c.tipo})</option>`)
      .join("");
  }

  const grid = document.getElementById("grid-catalogo");
  grid.innerHTML = data.catalogo
    .map(
      (c, i) => `
      <div class="cat-item" data-idx="${i}">
        <div class="cv-top"><span><code>${c.contenido_id}</code></span><span>${c.tipo}</span></div>
        <h4>${c.titulo}</h4>
        <small>${c.genero} · ${formatearSegundos(c.duracion_total_seg)}</small>
      </div>`
    )
    .join("");

  grid.querySelectorAll(".cat-item").forEach((el) => {
    const item = data.catalogo[Number(el.dataset.idx)];
    el.addEventListener("click", () => {
      cargarContenidoEnReproductor({ ...item, segundo_actual: Math.floor(item.duracion_total_seg * 0.15) }, true);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });
}

async function cargarExplainSQL() {
  const data = await apiFetch("/api/analitica/ingresos");
  document.getElementById("explain-sql-box").textContent = data.explain_postgres.join("\n");
}

// --------------------------------------------------------------------------
// 5. Inicialización de Eventos (100% Clic-Driven)
// --------------------------------------------------------------------------
function inicializarEventos() {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      activarPestana(btn.dataset.tab);
      if (btn.dataset.tab === "tab-dashboard") {
        cargarDashboardNegocio().catch(console.error);
      }
    });
  });

  document.getElementById("btn-autocompletar-demo").addEventListener("click", generarDatosDemoAleatorios);

  document.getElementById("btn-ir-dashboard-evidencia").addEventListener("click", async () => {
    activarPestana("tab-dashboard");
    await cargarDashboardNegocio();
  });

  document.getElementById("btn-refrescar-dashboard").addEventListener("click", cargarDashboardNegocio);

  // Alta Transaccional Completa de Nuevo Suscriptor
  document.getElementById("form-alta-suscriptor").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("btn-submit-alta");
    btn.disabled = true;
    try {
      const payload = {
        nombre_completo: document.getElementById("alta-nombre").value.trim(),
        email: document.getElementById("alta-email").value.trim(),
        pais: document.getElementById("alta-pais").value,
        plan_id: Number(document.getElementById("alta-plan").value),
        metodo_pago: document.getElementById("alta-metodo").value,
        contenido_inicial_id: document.getElementById("alta-contenido").value,
        dispositivo: document.getElementById("alta-dispositivo").value,
      };

      const res = await apiFetch("/api/transaccion/alta-suscriptor", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      state.ultimoPagoRegistradoId = res.evidencia_sql.pago_id;
      state.ultimaTransaccionResumen = res.evidencia_sql;

      mostrarEvidenciaCommitEnPanel(res);
      addXRayLog(
        "POSTGRESQL",
        res.latencia_tx_ms,
        `COMMIT Alta Cliente #${res.usuario.usuario_id} + Pago #${res.pago.pago_id} (${res.pago.codigo_autorizacion})`
      );
      if (res.evidencia_mongo) {
        addXRayLog(
          "MONGODB",
          "OK",
          `UPSERT primera reproducción usuario_id=${res.usuario.usuario_id}, contenido_id='${res.evidencia_mongo.contenido_id}'`
        );
      }

      generarDatosDemoAleatorios();
      await cargarEstadoMotores();
      await cargarResumenUsuario(res.usuario.usuario_id, true);
      await cargarDashboardNegocio();
    } catch (err) {
      alert(`Error en transacción: ${err.message}`);
    } finally {
      btn.disabled = false;
    }
  });

  // Cambio de Plan + Pago ACID a suscriptor existente
  document.getElementById("btn-ejecutar-pago").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/pagos/cambiar-plan", {
        method: "POST",
        body: JSON.stringify({
          usuario_id: state.usuarioActualId,
          nuevo_plan_id: state.planSeleccionadoId,
          metodo_pago: document.getElementById("select-metodo-pago").value,
        }),
      });

      state.ultimoPagoRegistradoId = res.evidencia_sql.pago_id;
      state.ultimaTransaccionResumen = res.evidencia_sql;
      mostrarEvidenciaCommitEnPanel(res);

      addXRayLog("POSTGRESQL", res.latencia_tx_ms, `COMMIT Cambio de Plan + Pago #${res.pago.pago_id} (${res.pago.codigo_autorizacion})`);
      await cargarEstadoMotores();
      await cargarResumenUsuario(state.usuarioActualId, false);
      await cargarDashboardNegocio();
    } catch (err) {
      alert(`Error en pasarela: ${err.message}`);
    } finally {
      btn.disabled = false;
    }
  });

  // Simulación de Fallo Bancario y Prueba de ROLLBACK ACID
  document.getElementById("btn-simular-rollback").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/pagos/simular-fallo-acid", {
        method: "POST",
        body: JSON.stringify({
          usuario_id: state.usuarioActualId,
          tipo_fallo: document.getElementById("select-tipo-fallo").value,
        }),
      });

      document.getElementById("evidencia-vacia").classList.add("hidden");
      document.getElementById("evidencia-commit-panel").classList.add("hidden");
      document.getElementById("panel-resultado-rollback").classList.remove("hidden");
      document.getElementById("evidencia-estado-badge").textContent = `ROLLBACK · SQLSTATE ${res.sqlstate}`;

      document.getElementById("rb-antes-plan").textContent = res.estado_antes.plan_nombre;
      document.getElementById("rb-antes-pagos").textContent = `${res.estado_antes.total_pagos} pagos en BD`;
      document.getElementById("rb-vuelo-plan").textContent = res.estado_en_vuelo_abortado
        ? res.estado_en_vuelo_abortado.plan_nombre
        : "Abortado";
      document.getElementById("rb-despues-plan").textContent = res.estado_despues_rollback.plan_nombre;
      document.getElementById("rb-despues-pagos").textContent = `${res.estado_despues_rollback.total_pagos} pagos (0 cobros huérfanos)`;

      document.getElementById("rb-veredicto").textContent =
        `✅ ATOMICIDAD VERIFICADA (SQLSTATE ${res.sqlstate} · ${res.latencia_ms} ms): PostgreSQL abortó el cobro inválido y revirtió automáticamente el cambio de suscripción.`;
      document.getElementById("rb-traza-sql").textContent = res.traza_transaccional.join("\n");

      addXRayLog("POSTGRESQL", res.latencia_ms, `ROLLBACK ACID [SQLSTATE ${res.sqlstate}] → Integridad intacta`);
    } catch (err) {
      alert(err.message);
    } finally {
      btn.disabled = false;
    }
  });

  // Selector de suscriptor
  document.getElementById("select-usuario").addEventListener("change", (e) => {
    cargarResumenUsuario(Number(e.target.value), true);
  });
  document.getElementById("btn-ir-uid").addEventListener("click", () => {
    const v = Number(document.getElementById("input-uid-directo").value);
    if (v >= 1) cargarResumenUsuario(v, true).catch((err) => alert(err.message));
  });

  // Controles Reproductor Manual (Pestaña 3)
  const slider = document.getElementById("slider-progreso");
  slider.addEventListener("input", () => {
    state.contenidoActual.segundo_actual = Number(slider.value);
    actualizarVistaReproductor();
  });
  slider.addEventListener("change", () => {
    state.contenidoActual.segundo_actual = Number(slider.value);
    enviarHeartbeatManual();
  });

  document.getElementById("btn-avanzar-30").addEventListener("click", () => {
    state.contenidoActual.segundo_actual = Math.min(
      state.contenidoActual.duracion_total_seg,
      state.contenidoActual.segundo_actual + 30
    );
    actualizarVistaReproductor();
    enviarHeartbeatManual();
  });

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
        🏆 <strong>Ventaja NoSQL: ${res.speedup_mongodb}x más rápido</strong>
      `;
      addXRayLog("DUAL", `${res.mongodb.tiempo_s}s vs ${res.postgres.tiempo_s}s`, `Ráfaga 300 heartbeats → MongoDB ${res.speedup_mongodb}x`);
      await cargarEstadoMotores();
      await cargarResumenUsuario(state.usuarioActualId, false);
    } catch (err) {
      alert(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "⚡ Simular Ráfaga 300 Heartbeats";
    }
  });

  document.getElementById("filtro-tipo").addEventListener("change", cargarCatalogo);
  document.getElementById("filtro-busqueda").addEventListener("input", cargarCatalogo);

  // Benchmark bajo demanda (Pestaña 4)
  document.getElementById("btn-correr-benchmark").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const volumen = Number(document.getElementById("select-volumen-bench").value);
    const msg = document.getElementById("bench-status-msg");
    const grid = document.getElementById("bench-results-grid");
    btn.disabled = true;
    msg.innerHTML = `Ejecutando benchmark con <strong>${volumen.toLocaleString()}</strong> eventos...`;
    try {
      const data = await apiFetch("/api/benchmark/ejecutar", {
        method: "POST",
        body: JSON.stringify({ reproducciones: volumen, lecturas: 500 }),
        timeoutMs: 90000,
      });
      const r = data.resultados;
      msg.innerHTML = `✅ Benchmark completado y <code>${data.archivo_actualizado}</code> actualizado.`;
      grid.classList.remove("hidden");

      const cardBar = (titulo, pgObj, mgObj, sp) => {
        const mx = Math.max(pgObj.ops_seg, mgObj.ops_seg, 1);
        return `
          <div class="bench-card">
            <h4>${titulo}</h4>
            <div class="bar-row">
              <div class="bar-label"><span>MongoDB</span><strong>${Math.round(mgObj.ops_seg).toLocaleString()} ops/s (${mgObj.latencia_ms.toFixed(3)} ms)</strong></div>
              <div class="bar-track"><div class="bar-fill-mongo" style="width:${Math.round((mgObj.ops_seg / mx) * 100)}%"></div></div>
            </div>
            <div class="bar-row">
              <div class="bar-label"><span>PostgreSQL</span><strong>${Math.round(pgObj.ops_seg).toLocaleString()} ops/s (${pgObj.latencia_ms.toFixed(3)} ms)</strong></div>
              <div class="bar-track"><div class="bar-fill-pg" style="width:${Math.round((pgObj.ops_seg / mx) * 100)}%"></div></div>
            </div>
            <small style="color:#6ee7b7;font-weight:700;">Ventaja MongoDB: ${sp}x</small>
          </div>`;
      };
      grid.innerHTML =
        cardBar("1. Escritura Masiva", r.escritura_masiva.postgres, r.escritura_masiva.mongodb, r.escritura_masiva.speedup) +
        cardBar("2. Pulsos 1 a 1", r.pulsos_tiempo_real.postgres, r.pulsos_tiempo_real.mongodb, r.pulsos_tiempo_real.speedup) +
        cardBar("3.Continuar Viendo", r.lectura_continuar_viendo.postgres, r.lectura_continuar_viendo.mongodb, r.lectura_continuar_viendo.speedup);

      await cargarEstadoMotores();
      await cargarDashboardNegocio();
    } catch (err) {
      msg.innerHTML = `❌ Error: ${err.message}`;
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("btn-limpiar-log").addEventListener("click", () => {
    document.getElementById("xray-feed").innerHTML = "";
  });

  const btnToggleXray = document.getElementById("btn-toggle-xray");
  if (btnToggleXray) {
    btnToggleXray.addEventListener("click", () => {
      const drawer = document.getElementById("xray-drawer");
      const isCol = drawer.classList.toggle("collapsed");
      btnToggleXray.textContent = isCol ? "▲ Ver Monitor X-Ray" : "▼ Ocultar Monitor X-Ray";
    });
  }
}

window.addEventListener("DOMContentLoaded", async () => {
  inicializarEventos();
  generarDatosDemoAleatorios();
  await cargarEstadoMotores();
  await cargarPlanes();
  await cargarCatalogo();
  await cargarPerfilesSelector();
  await cargarResumenUsuario(1, true);
  await cargarDashboardNegocio();
  await cargarExplainSQL();
});
