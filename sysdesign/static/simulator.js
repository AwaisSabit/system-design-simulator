"use strict";
/* System Design Simulator frontend.
 *
 * The browser polls the engine state four times a second and renders
 * it. Metrics, loads and counters are exact engine values. The moving
 * dots are a visual sample of the real request flow (spawn rates are
 * proportional to measured throughput), not extra data.
 */

const $ = (id) => document.getElementById(id);
const svg = $("diagram");
const NS = "http://www.w3.org/2000/svg";

let state = null;
let playing = true;

/* ---------------- API helpers ---------------- */
async function api(path, body) {
  const opts = body === undefined
    ? {}
    : { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body) };
  const res = await fetch(path, opts);
  return res.json();
}

/* ---------------- geometry ---------------- */
const GEO = {
  clients: { x: 20, y: 240, w: 120, h: 100 },
  gateway: { x: 200, y: 240, w: 150, h: 100 },
  cdn:     { x: 200, y: 50,  w: 150, h: 90 },
  lb:      { x: 410, y: 240, w: 150, h: 100 },
  servers: { x: 620, w: 185, cy: 290, budget: 430 },
  cache:   { x: 865, y: 105, w: 150, h: 105 },
  db:      { x: 1050, y: 70, w: 160, h: 260 },
  queue:   { x: 620, y: 485, w: 395, h: 90 },
};

function serverBoxes(servers) {
  const n = Math.max(1, servers.length);
  const gap = 8;
  const h = Math.min(56, (GEO.servers.budget - (n - 1) * gap) / n);
  const total = n * h + (n - 1) * gap;
  const top = GEO.servers.cy - total / 2;
  return servers.map((s, i) => ({
    server: s, x: GEO.servers.x, y: top + i * (h + gap),
    w: GEO.servers.w, h,
  }));
}

const mid = (b) => ({ x: b.x + b.w / 2, y: b.y + b.h / 2 });
const right = (b) => ({ x: b.x + b.w, y: b.y + b.h / 2 });
const left = (b) => ({ x: b.x, y: b.y + b.h / 2 });

/* ---------------- SVG helpers ---------------- */
function el(tag, attrs, text) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}

function box(g, b, title, lines, opts = {}) {
  const fill = opts.dead ? "#3b1d1d" : opts.dim ? "#131c2a" : "#1b2940";
  const stroke = opts.dead ? "#f87171" : opts.accent || "#2a3c58";
  const rect = el("rect", {
    x: b.x, y: b.y, width: b.w, height: b.h, rx: 10,
    fill, stroke, "stroke-width": opts.dead ? 2 : 1.2,
    "stroke-dasharray": opts.draining ? "5 4" : "none",
    style: opts.clickable ? "cursor:pointer" : "",
  });
  if (opts.onClick) rect.addEventListener("click", opts.onClick);
  g.appendChild(rect);
  const titleEl = el("text", {
    x: b.x + b.w / 2, y: b.y + 20, "text-anchor": "middle",
    fill: opts.dim ? "#5b6b82" : "#e8eef7",
    "font-size": 14, "font-weight": 700,
    style: opts.clickable ? "cursor:pointer" : "",
  }, title);
  if (opts.onClick) titleEl.addEventListener("click", opts.onClick);
  g.appendChild(titleEl);
  lines.forEach((line, i) => {
    g.appendChild(el("text", {
      x: b.x + b.w / 2, y: b.y + 40 + i * 16, "text-anchor": "middle",
      fill: line.color || "#93a5bf", "font-size": 12,
    }, line.text));
  });
  if (opts.load !== undefined) {
    const bw = b.w - 24;
    g.appendChild(el("rect", {
      x: b.x + 12, y: b.y + b.h - 14, width: bw, height: 6, rx: 3,
      fill: "#0e1420",
    }));
    const pct = Math.min(1, opts.load);
    g.appendChild(el("rect", {
      x: b.x + 12, y: b.y + b.h - 14, width: bw * pct, height: 6, rx: 3,
      fill: pct > 0.9 ? "#f87171" : pct > 0.7 ? "#fbbf24" : "#34d399",
    }));
  }
}

function link(g, a, b, color = "#2a3c58") {
  g.appendChild(el("line", {
    x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: color, "stroke-width": 1.6,
  }));
}

/* ---------------- diagram rendering ---------------- */
let flowPaths = [];   // {points:[{x,y}...], rate, kind}

function renderDiagram(st) {
  svg.innerHTML = "";
  const links = el("g", {});
  const boxes = el("g", {});
  const dots = el("g", { id: "dots" });
  svg.append(links, boxes, dots);
  dotLayer = dots;

  const cfg = st.config;
  const sBoxes = serverBoxes(st.servers);
  const serversMidY = GEO.servers.cy;

  // links
  link(links, right(GEO.clients), left(GEO.gateway));
  link(links, { x: mid(GEO.gateway).x, y: GEO.gateway.y },
       { x: mid(GEO.cdn).x, y: GEO.cdn.y + GEO.cdn.h },
       cfg.cdn_enabled ? "#14532d" : "#22314a");
  link(links, right(GEO.gateway), left(GEO.lb));
  for (const sb of sBoxes) link(links, right(GEO.lb), left(sb));
  link(links, { x: GEO.servers.x + GEO.servers.w, y: serversMidY - 60 },
       left(GEO.cache));
  link(links, right(GEO.cache), { x: GEO.db.x, y: 140 });
  link(links, { x: GEO.servers.x + GEO.servers.w, y: serversMidY + 40 },
       { x: GEO.db.x, y: 240 });
  link(links, { x: GEO.servers.x + 60, y: serversMidY + 190 },
       { x: GEO.queue.x + 60, y: GEO.queue.y });

  // clients
  box(boxes, GEO.clients, "Clients", [
    { text: `${Math.round(st.current_rate)} req/s arriving` },
    { text: `${cfg.clients} clients` },
    { text: cfg.burst_pattern === "spikes" ? "spike pattern" : "steady" },
  ]);

  // gateway
  box(boxes, GEO.gateway, "API Gateway", [
    { text: cfg.rate_limit_enabled
        ? `rate limit ${Math.round(cfg.rate_limit_rps)}/s`
        : "rate limit off",
      color: cfg.rate_limit_enabled ? "#fbbf24" : "#93a5bf" },
    { text: `rejected ${st.rate_limiter.rejected}` },
  ], { accent: "#7c5a1e" });

  // CDN
  box(boxes, GEO.cdn, "CDN edge", cfg.cdn_enabled ? [
    { text: `hit ${Math.round(st.cdn.hit_ratio * 100)}%` },
    { text: `${st.cdn.entries}/${st.cdn.size} assets` },
  ] : [{ text: "off" }], { dim: !cfg.cdn_enabled, accent: "#14532d" });

  // load balancer
  box(boxes, GEO.lb, "Load Balancer", [
    { text: cfg.lb_strategy.replaceAll("_", " ") },
    { text: `${st.servers.filter(s => s.alive).length} alive servers` },
  ], { accent: "#155e75" });

  // servers
  for (const sb of sBoxes) {
    const s = sb.server;
    box(boxes, sb, `Server ${s.id}${s.alive ? "" : " ✕"}`, [
      { text: s.alive
          ? `${s.active}/${s.capacity} busy · queue ${s.queued}`
          : "dead — click to revive",
        color: s.alive ? "#93a5bf" : "#fca5a5" },
    ], {
      dead: !s.alive, draining: s.draining, load: s.alive ? s.load : 0,
      clickable: true,
      onClick: () => toggleServer(s),
    });
  }

  // cache
  box(boxes, GEO.cache, "Cache", cfg.cache_enabled ? [
    { text: `hit ${Math.round(st.cache.hit_ratio * 100)}%` },
    { text: `${st.cache.entries}/${st.cache.size} entries` },
    { text: `TTL ${Math.round(st.cache.ttl_s)}s` },
  ] : [{ text: "off — DB takes all reads" }],
  { dim: !cfg.cache_enabled, accent: "#7c5a1e" });

  // database
  const dbLines = [];
  st.shards.forEach((shard) => {
    const p = shard.primary;
    dbLines.push({
      text: `shard ${shard.id}: primary ${p.alive ? "up" : "DOWN"}` +
            ` · q ${p.queued}`,
      color: p.alive ? "#93a5bf" : "#fca5a5",
    });
    dbLines.push({
      text: `  ${shard.replicas.length} replicas · ${shard.queries} queries`,
    });
  });
  dbLines.push({ text: cfg.consistency + " reads" });
  const anyPrimaryDead = st.shards.some(s => !s.primary.alive);
  box(boxes, GEO.db, "Database", dbLines.slice(0, 10),
      { dead: anyPrimaryDead, accent: "#5b21b6" });

  // queue
  const q = st.queue;
  box(boxes, GEO.queue, "Message Queue + Workers", [
    { text: cfg.queue_enabled
        ? `depth ${q.depth} jobs · workers ${q.busy_workers}/${q.workers} busy`
        : "off — jobs run inline on servers",
      color: q.depth > 200 ? "#fca5a5" : "#93a5bf" },
    { text: `done ${q.completed} · avg wait ${q.avg_wait_s}s` },
  ], { dim: !cfg.queue_enabled, accent: "#155e75",
       load: Math.min(1, q.depth / 500) });

  buildFlowPaths(st, sBoxes);
}

function buildFlowPaths(st, sBoxes) {
  const cfg = st.config;
  const thr = Math.max(st.metrics.throughput_rps, 1);
  const scale = (rps) => Math.min(14, rps / 45);   // dots per second
  flowPaths = [
    { points: [right(GEO.clients), left(GEO.gateway)],
      rate: scale(st.current_rate), kind: "in" },
    { points: [right(GEO.gateway), left(GEO.lb)],
      rate: scale(thr), kind: "in" },
  ];
  if (cfg.cdn_enabled && cfg.static_ratio > 0) {
    flowPaths.push({
      points: [{ x: mid(GEO.gateway).x, y: GEO.gateway.y },
               { x: mid(GEO.cdn).x, y: GEO.cdn.y + GEO.cdn.h }],
      rate: scale(st.current_rate * cfg.static_ratio), kind: "static",
    });
  }
  const totalBusy = st.servers.reduce((a, s) => a + s.active + s.queued, 0) || 1;
  sBoxes.forEach((sb) => {
    if (!sb.server.alive) return;
    const share = (sb.server.active + sb.server.queued) / totalBusy;
    flowPaths.push({
      points: [right(GEO.lb), left(sb)],
      rate: scale(thr * Math.max(share, 0.08)), kind: "in",
    });
  });
  const readFlow = thr * (1 - cfg.static_ratio) * cfg.read_ratio;
  if (cfg.cache_enabled) {
    flowPaths.push({
      points: [{ x: GEO.servers.x + GEO.servers.w, y: GEO.servers.cy - 60 },
               left(GEO.cache)],
      rate: scale(readFlow), kind: "read",
    });
    flowPaths.push({
      points: [right(GEO.cache), { x: GEO.db.x, y: 140 }],
      rate: scale(readFlow * (1 - st.cache.hit_ratio)), kind: "read",
    });
  }
  flowPaths.push({
    points: [{ x: GEO.servers.x + GEO.servers.w, y: GEO.servers.cy + 40 },
             { x: GEO.db.x, y: 240 }],
    rate: scale(thr * (1 - cfg.static_ratio) * (1 - cfg.read_ratio) +
                (cfg.cache_enabled ? 0 : readFlow)),
    kind: "write",
  });
  if (cfg.queue_enabled) {
    flowPaths.push({
      points: [{ x: GEO.servers.x + 60, y: GEO.servers.cy + 190 },
               { x: GEO.queue.x + 60, y: GEO.queue.y }],
      rate: scale(thr * (1 - cfg.read_ratio) * cfg.job_ratio),
      kind: "job",
    });
  }
}

/* ---------------- animated dots ---------------- */
let dotLayer = null;
let dots = [];
let lastFrame = performance.now();
const DOT_COLORS = { in: "#38bdf8", read: "#38bdf8", write: "#f39a32",
                     static: "#34d399", job: "#a78bfa" };

function animateDots(nowMs) {
  const dt = Math.min(0.05, (nowMs - lastFrame) / 1000);
  lastFrame = nowMs;
  if (dotLayer && playing) {
    for (const path of flowPaths) {
      if (Math.random() < path.rate * dt && dots.length < 170) {
        dots.push({ path, t: 0, speed: 0.55 + Math.random() * 0.5 });
      }
    }
    dots = dots.filter((d) => (d.t += dt * d.speed) < 1);
    dotLayer.innerHTML = "";
    for (const d of dots) {
      const [a, b] = d.path.points;
      const x = a.x + (b.x - a.x) * d.t;
      const y = a.y + (b.y - a.y) * d.t;
      dotLayer.appendChild(el("circle", {
        cx: x, cy: y, r: 3.4,
        fill: DOT_COLORS[d.path.kind] || "#38bdf8", opacity: 0.9,
      }));
    }
  }
  requestAnimationFrame(animateDots);
}
requestAnimationFrame(animateDots);

/* ---------------- metrics + charts ---------------- */
function setMetric(id, value, cls) {
  const node = $(id);
  node.textContent = value;
  node.className = "m-value" + (cls ? " " + cls : "");
}

function renderMetrics(st) {
  const m = st.metrics;
  setMetric("m-throughput", Math.round(m.throughput_rps));
  setMetric("m-avg", Math.round(m.avg_latency_ms));
  setMetric("m-p95", Math.round(m.p95_latency_ms),
            m.p95_latency_ms > 800 ? "bad" : m.p95_latency_ms > 300 ? "warn" : "");
  const errPct = m.error_rate * 100;
  setMetric("m-errors", errPct.toFixed(1),
            errPct > 5 ? "bad" : errPct > 0.5 ? "warn" : "good");
  setMetric("m-cache", st.config.cache_enabled
    ? Math.round(st.cache.hit_ratio * 100) : "off");
  setMetric("m-cdn", st.config.cdn_enabled
    ? Math.round(st.cdn.hit_ratio * 100) : "off");
  setMetric("m-queue", st.queue.depth,
            st.queue.depth > 500 ? "bad" : st.queue.depth > 100 ? "warn" : "");
  setMetric("m-stale", m.stale_reads);
  setMetric("m-limited", m.rate_limited);
  setMetric("m-db", m.db_queries);
  $("sim-clock").textContent = st.now.toFixed(1) + "s";
  drawChart($("chart-throughput"), st.history.map(h => h.throughput_rps), "#38bdf8");
  drawChart($("chart-p95"), st.history.map(h => h.p95_latency_ms), "#f39a32");
  drawChart($("chart-queue"), st.history.map(h => h.queue_depth), "#a78bfa");
}

function drawChart(canvas, values, color) {
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  if (values.length < 2) return;
  const max = Math.max(...values, 1) * 1.15;
  ctx.beginPath();
  values.forEach((v, i) => {
    const x = (i / (values.length - 1)) * (w - 8) + 4;
    const y = h - 6 - (v / max) * (h - 16);
    i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
  });
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.fillStyle = "#93a5bf";
  ctx.font = "11px sans-serif";
  ctx.fillText(Math.round(max / 1.15).toLocaleString(), 6, 13);
}

function renderEvents(st) {
  $("events").innerHTML = st.events.slice().reverse()
    .map(e => `<li><strong>${e.t.toFixed(0)}s</strong> ${e.message}</li>`)
    .join("");
}

/* ---------------- controls ---------------- */
const SLIDERS = ["request_rate", "read_ratio", "static_ratio", "zipf",
  "server_count", "server_capacity", "cache_size", "cache_ttl_s",
  "replica_count", "replication_lag_s", "shard_count", "worker_count",
  "job_ratio", "rate_limit_rps"];
const SELECTS = ["burst_pattern", "lb_strategy", "consistency"];
const CHECKS = ["cache_enabled", "queue_enabled", "rate_limit_enabled",
  "cdn_enabled"];
const PCT = new Set(["read_ratio", "static_ratio", "job_ratio"]);

function formatVal(key, value) {
  if (PCT.has(key)) return Math.round(value * 100) + "%";
  if (key === "zipf" || key === "replication_lag_s")
    return Number(value).toFixed(key === "zipf" ? 1 : 2).replace(/0$/, "");
  return Math.round(value);
}

const debounceTimers = {};
function postConfig(key, value) {
  clearTimeout(debounceTimers[key]);
  debounceTimers[key] = setTimeout(() => api("/api/sim/config", { [key]: value }), 120);
}

function syncControls(cfg) {
  for (const key of SLIDERS) {
    const input = $("c-" + key);
    if (input && document.activeElement !== input) input.value = cfg[key];
    const label = $("v-" + key);
    if (label) label.textContent = formatVal(key, cfg[key]);
  }
  for (const key of SELECTS) {
    const input = $("c-" + key);
    if (input) input.value = cfg[key];
  }
  for (const key of CHECKS) {
    const input = $("c-" + key);
    if (input) input.checked = !!cfg[key];
  }
}

function wireControls() {
  for (const key of SLIDERS) {
    const input = $("c-" + key);
    input.addEventListener("input", () => {
      $("v-" + key).textContent = formatVal(key, parseFloat(input.value));
      postConfig(key, parseFloat(input.value));
    });
  }
  for (const key of SELECTS) {
    $("c-" + key).addEventListener("change", (e) =>
      api("/api/sim/config", { [key]: e.target.value }));
  }
  for (const key of CHECKS) {
    $("c-" + key).addEventListener("change", (e) =>
      api("/api/sim/config", { [key]: e.target.checked }));
  }
}

/* ---------------- transport + scenarios + failures ---------------- */
async function toggleServer(server) {
  const path = server.alive ? "/api/sim/kill-server" : "/api/sim/revive-server";
  const res = await api(path, { server_id: server.id });
  if (res.state) applyState(res.state);
}

function wireTransport() {
  $("btn-play").addEventListener("click", async () => {
    playing = !playing;
    $("btn-play").textContent = playing ? "Pause" : "Play";
    await api(playing ? "/api/sim/play" : "/api/sim/pause", {});
  });
  $("btn-step").addEventListener("click", async () => {
    const st = await api("/api/sim/step", { seconds: 1 });
    applyState(st);
  });
  $("sel-speed").addEventListener("change", (e) =>
    api("/api/sim/speed", { speed: parseFloat(e.target.value) }));
  $("btn-reset").addEventListener("click", async () => {
    const st = await api("/api/sim/reset", {});
    document.querySelectorAll(".btn.scenario")
      .forEach(b => b.classList.remove("active"));
    $("scenario-panel").hidden = true;
    applyState(st, true);
  });
  document.querySelectorAll(".btn.scenario").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const res = await api(`/api/sim/scenario/${btn.dataset.scenario}`, {});
      document.querySelectorAll(".btn.scenario")
        .forEach(b => b.classList.toggle("active", b === btn));
      const s = res.scenario;
      $("scenario-panel").hidden = false;
      $("scenario-title").textContent = s.title;
      $("scenario-concept").textContent = s.concept;
      $("scenario-explanation").textContent = s.explanation;
      $("scenario-watch").textContent = s.watch;
      $("scenario-try").textContent = s.try;
      playing = true;
      $("btn-play").textContent = "Pause";
      applyState(res.state, true);
    });
  });
  $("btn-kill-server").addEventListener("click", async () => {
    const res = await api("/api/sim/kill-server", {});
    if (res.state) applyState(res.state);
  });
  $("btn-revive-server").addEventListener("click", async () => {
    const res = await api("/api/sim/revive-server", {});
    if (res.state) applyState(res.state);
  });
  $("btn-kill-primary").addEventListener("click", async () => {
    const res = await api("/api/sim/kill-primary", {});
    if (res.state) applyState(res.state);
  });
  $("btn-revive-primary").addEventListener("click", async () => {
    const res = await api("/api/sim/revive-primary", {});
    if (res.state) applyState(res.state);
  });
  $("btn-expire").addEventListener("click", async () => {
    const res = await api("/api/sim/expire-hot-keys", {});
    if (res.state) applyState(res.state);
  });
}

/* ---------------- main loop ---------------- */
function applyState(st, sync = false) {
  state = st;
  renderDiagram(st);
  renderMetrics(st);
  renderEvents(st);
  if (sync) syncControls(st.config);
}

async function poll() {
  try {
    const st = await api("/api/sim/state");
    applyState(st);
  } catch (err) {
    /* server restarting; keep polling */
  }
}

wireControls();
wireTransport();
poll().then(() => { if (state) syncControls(state.config); });
setInterval(poll, 250);
