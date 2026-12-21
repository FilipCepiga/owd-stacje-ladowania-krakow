/* EV Siting Lab · Kraków – logika interfejsu. Obliczenia wykonuje Python (window.pywebview.api). */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtInt = (v) => (v == null ? "–" : Math.round(v).toLocaleString("pl-PL"));
const fmtPct = (x, d = 1) => (x == null ? "–" : (100 * x).toLocaleString("pl-PL", { minimumFractionDigits: d, maximumFractionDigits: d }) + "%");
const fmtKm = (m) => (m / 1000).toLocaleString("pl-PL", { maximumFractionDigits: 1 }) + " km";

const METHOD_COL = { "MILP (leksykograficzny)": "#3B82F6", "MILP jednocelowy": "#F97316", "Suma ważona (MILP)": "#14B8A6", "zachłanny": "#EAB308", "ELECTRE III (grupa)": "#E879F9", "RSM (grupa)": "#F43F5E", "enumeracja": "#94A3B8" };
const METHOD_DASH = { "MILP (leksykograficzny)": null, "MILP jednocelowy": "7 4", "Suma ważona (MILP)": "2 4", "zachłanny": "9 3 2 3", "ELECTRE III (grupa)": "4 2", "RSM (grupa)": "1 2", "enumeracja": "1 3" };
const METHOD_SHORT = { "MILP (leksykograficzny)": ["LEX", "MILP leksykograficzny", "pokrycie → równość → nakład"], "MILP jednocelowy": ["1C", "MILP jednocelowy", "tylko nowe pokrycie"], "Suma ważona (MILP)": ["Σw", "Suma ważona", "wagi kryteriów"], "zachłanny": ["GR", "Heurystyka zachłanna", "szybki punkt odniesienia"], "ELECTRE III (grupa)": ["EL", "ELECTRE III", "grupa ekspertów – przewyższanie, veto"], "RSM (grupa)": ["RS", "RSM", "grupa ekspertów – punkty odniesienia"] };
const ELECTRE = "ELECTRE III (grupa)", RSM = "RSM (grupa)";
const NO_EPS = ["zachłanny", ELECTRE, RSM];   // metody bez ograniczenia ε
const usesWeights = (m) => m === WEIGHTED;
const usesExperts = (m) => m === ELECTRE || m === RSM;
const WEIGHTED = "Suma ważona (MILP)";
const GREEDY = "zachłanny";

const S = {
  boot: null, metas: {}, meta: null, p: null, ui: { useBudget: false, budget: 40, epsOn: false, eps: 5, weights: [1, 0.5, 0.2], cLimOn: false, cLim: 1, rho: {} },
  sol: null, history: [], histNr: 0, view: "map", cardId: null, seq: 0, dirty: new Set(),
  layers: { density: true, base: true, new: true, districts: true, stations: true, gpz: true, candidates: true, basemap: true },
  sweepParam: "P", sweepMethods: null, markers: [],
};
const api = (name, ...a) => window.pywebview.api[name](...a);

/* ====================================================================== parametry */
function defaultParams(meta) {
  return {
    dataset: meta.dataset, threshold: meta.threshold.default, scenario: "S3_tylko_udokumentowane", P: 3, budget: null,
    variants: [...meta.base_variants], method: S.boot.methods[0], custom: { connection: true, exclude_c: false, limit_c: null },
    effort: Object.fromEntries(meta.effort.map((e) => [e.key, e.default])), exclude: [], force: [], min_share: null,
    weights: [1, 0, 0], time_limit: 60, front_idx: null, gpz_year: null,
  };
}
/** Parametry wysyłane do Pythona – spójne z kluczem bufora (wagi tylko dla sumy ważonej, ε nie dla zachłannej). */
function wire(p = S.p) {
  const q = JSON.parse(JSON.stringify(p));
  q.weights = usesWeights(q.method) ? S.ui.weights.map(Number) : [1, 0, 0];
  q.experts = usesExperts(q.method) ? expertRho() : {};
  q.budget = S.ui.useBudget ? Number(S.ui.budget) : null;
  q.min_share = S.ui.epsOn && !NO_EPS.includes(q.method) ? Number(S.ui.eps) / 100 : null;
  q.custom = { connection: q.custom.connection, exclude_c: q.custom.exclude_c, limit_c: S.ui.cLimOn && !q.custom.exclude_c ? Number(S.ui.cLim) : null };
  return q;
}
/** Wiarygodności ekspertów różne od konfiguracji (pusty obiekt = konfiguracja – ten sam klucz bufora). */
function expertRho() {
  const ex = S.meta.mcda?.experts || [], out = {};
  if (ex.some((e) => (S.ui.rho[e.id] ?? e.reliability) !== e.reliability)) ex.forEach((e) => (out[e.id] = +(S.ui.rho[e.id] ?? e.reliability)));
  return out;
}
function buildExpertControls() {
  const box = $("#experts-list"), ex = S.meta.mcda?.experts || [];
  if (box.dataset.ids === ex.map((e) => e.id).join(",")) return;
  box.dataset.ids = ex.map((e) => e.id).join(",");
  box.innerHTML = ex.map((e) => `<label class="field" title="${e.name}"><span class="field-row"><span>${e.name}</span><output class="val" id="rho-${e.id}-out"></output></span><input type="range" id="rho-${e.id}" data-id="${e.id}" min="0" max="1" step="0.05"></label>`).join("");
  $$("input", box).forEach((r) => r.addEventListener("input", (ev) => { paintRange(r); S.ui.rho[r.dataset.id] = +ev.target.value; changed(); }));
}
function changed(opts = {}) {
  if (!opts.keepFront) S.p.front_idx = null;
  syncControls();
  scheduleRun();
}
let runTimer = null;
function scheduleRun() { clearTimeout(runTimer); runTimer = setTimeout(run, 90); }

/* ====================================================================== panel boczny */
function setRange(input, v) { input.value = v; paintRange(input); }
function paintRange(input) {
  const min = +input.min, max = +input.max, v = +input.value;
  input.style.setProperty("--p", ((v - min) / (max - min || 1)) * 100 + "%");
}
function buildStaticControls() {
  $$('input[type="range"]').forEach((r) => r.addEventListener("input", () => paintRange(r)));

  const thr = $("#thr");
  thr.addEventListener("input", () => { S.p.threshold = +thr.value; changed(); });
  $("#P").addEventListener("input", (e) => { S.p.P = +e.target.value; changed(); });
  $("#use-budget").addEventListener("change", (e) => { S.ui.useBudget = e.target.checked; changed(); });
  $("#budget").addEventListener("input", (e) => { S.ui.budget = +e.target.value; changed(); });
  $("#c-conn").addEventListener("change", (e) => { S.p.custom.connection = e.target.checked; changed(); });
  $("#c-excl").addEventListener("change", (e) => { S.p.custom.exclude_c = e.target.checked; changed(); });
  $("#c-lim-on").addEventListener("change", (e) => { S.ui.cLimOn = e.target.checked; changed(); });
  $("#c-lim").addEventListener("input", (e) => { S.ui.cLim = +e.target.value; changed(); });
  ["w0", "w1", "w2"].forEach((id, i) => $("#" + id).addEventListener("input", (e) => { S.ui.weights[i] = +e.target.value; changed(); }));
  $("#eps-on").addEventListener("change", (e) => { S.ui.epsOn = e.target.checked; changed(); });
  $("#eps").addEventListener("input", (e) => { S.ui.eps = +e.target.value; changed(); });
  $("#tl").addEventListener("input", (e) => { S.p.time_limit = +e.target.value; changed(); });
  $("#gpz-year").addEventListener("input", (e) => { const y = +e.target.value, ys = S.meta.gpz_years || []; S.p.gpz_year = ys.length && y !== ys[0] ? y : null; changed(); });
  $("#effort-reset").addEventListener("click", () => { S.meta.effort.forEach((e) => (S.p.effort[e.key] = e.default)); changed(); });

  const ml = $("#method-list");
  S.boot.methods.forEach((m) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "opt"; b.dataset.m = m; b.setAttribute("role", "radio");
    const [code, name, desc] = METHOD_SHORT[m] || [m, m, ""];
    b.innerHTML = `<span class="opt-code" style="color:${METHOD_COL[m]}">${code}</span><span class="opt-label">${esc(name)}<br><span class="hint" style="margin:0">${esc(desc)}</span></span>`;
    b.addEventListener("click", () => { S.p.method = m; changed(); });
    ml.appendChild(b);
  });

  $("#tabs").addEventListener("click", (e) => { const t = e.target.closest(".tab"); if (t) showView(t.dataset.view); });
  $("#theme-btn").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
  $("#front-banner-clear").addEventListener("click", () => { S.p.front_idx = null; changed(); });
  $$("[data-export]").forEach((b) => b.addEventListener("click", () => doExport(b.dataset.export)));
}

function buildDatasetControls() {
  const m = S.meta;
  // zbiór danych
  const seg = $("#ds-seg");
  seg.innerHTML = "";
  S.boot.datasets.forEach((d) => {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = d.id === "real" ? "Kraków – rzeczywiste" : "DEMO"; b.title = d.label;
    b.disabled = !d.available; b.dataset.ds = d.id; b.setAttribute("role", "radio");
    b.addEventListener("click", () => switchDataset(d.id));
    seg.appendChild(b);
  });
  const thr = $("#thr");
  thr.min = m.threshold.min; thr.max = m.threshold.max; thr.step = m.threshold.step;

  // scenariusze
  const sl = $("#scen-list");
  sl.innerHTML = "";
  [...m.scenarios, { id: S.boot.custom, short: "WŁ", label: "Własny – ustaw poniżej", description: "" }].forEach((s) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "opt"; b.dataset.s = s.id; b.setAttribute("role", "radio");
    b.innerHTML = `<span class="opt-code">${esc(s.short)}</span><span class="opt-label">${esc(s.label)}</span>`;
    b.addEventListener("click", () => { S.p.scenario = s.id; changed(); });
    sl.appendChild(b);
  });

  // warianty
  const vb = $("#variant-box");
  if (m.variant_choice) {
    vb.innerHTML = `<div class="field-row" style="margin-top:8px"><span>Warianty stacji</span></div><div class="chips" id="variant-chips"></div>`;
    m.variants.forEach((v) => {
      const c = document.createElement("button");
      c.type = "button"; c.className = "chip"; c.dataset.v = v.id; c.textContent = v.label;
      c.addEventListener("click", () => {
        const on = S.p.variants.includes(v.id);
        if (on && S.p.variants.length === 1) return;
        S.p.variants = on ? S.p.variants.filter((x) => x !== v.id) : [...S.p.variants, v.id];
        changed();
      });
      $("#variant-chips").appendChild(c);
    });
  } else {
    const lab = m.variants.filter((v) => m.base_variants.includes(v.id)).map((v) => v.label).join(", ");
    vb.innerHTML = `<p class="hint">Wariant stacji: ${esc(lab)}. W danych rzeczywistych brak danych odróżniających warianty (2×22 kW tylko w DEMO).</p>`;
  }

  // skala nakładu
  const eb = $("#effort-box");
  eb.innerHTML = "";
  m.effort.forEach((e) => {
    const f = document.createElement("label");
    f.className = "field";
    f.innerHTML = `<span class="field-row"><span>${esc(e.label)}</span><output class="val"></output></span><input type="range" min="${e.min}" max="${e.max}" step="1">`;
    const inp = $("input", f);
    inp.dataset.key = e.key;
    inp.addEventListener("input", () => { paintRange(inp); S.p.effort[e.key] = +inp.value; changed(); });
    eb.appendChild(f);
  });
  $("#solver-info").textContent = `Solver: ${m.solver} (PuLP), przerwa optymalności ${m.gap}.`;

  // wymuś / wyklucz
  const pb = $("#pick-box");
  pb.innerHTML = "";
  [...m.candidates].sort((a, b) => a.name.localeCompare(b.name, "pl")).forEach((c) => {
    const r = document.createElement("div");
    r.className = "pick-row";
    r.innerHTML = `<span title="${esc(c.name)}">${esc(c.name)}</span><span class="tri"><button type="button" class="f" title="Wymuś">✓</button><button type="button" class="n" title="Model decyduje">·</button><button type="button" class="x" title="Wyklucz">✕</button></span>`;
    r.dataset.id = c.id;
    const [bf, bn, bx] = $$("button", r);
    bf.addEventListener("click", () => setPick(c.id, "force"));
    bn.addEventListener("click", () => setPick(c.id, null));
    bx.addEventListener("click", () => setPick(c.id, "exclude"));
    pb.appendChild(r);
  });
}

function setPick(id, mode) {
  S.p.force = S.p.force.filter((x) => x !== id);
  S.p.exclude = S.p.exclude.filter((x) => x !== id);
  if (mode === "force") S.p.force.push(id);
  if (mode === "exclude") S.p.exclude.push(id);
  changed();
}

/** Ustawia wszystkie kontrolki zgodnie z S.p i S.ui (używane też przy przywracaniu z historii). */
function syncControls() {
  const p = S.p, m = S.meta, u = S.ui;
  $$("#ds-seg button").forEach((b) => b.classList.toggle("on", b.dataset.ds === p.dataset));
  setRange($("#thr"), p.threshold); $("#thr-out").textContent = fmtKm(p.threshold);
  setRange($("#P"), p.P); $("#P-out").textContent = p.P;
  $("#use-budget").checked = u.useBudget; $("#budget-field").hidden = !u.useBudget;
  setRange($("#budget"), u.budget); $("#budget-out").textContent = u.budget + " pkt";
  $$("#scen-list .opt").forEach((b) => b.classList.toggle("on", b.dataset.s === p.scenario));
  const custom = p.scenario === S.boot.custom;
  $("#custom-box").hidden = !custom;
  $("#c-conn").checked = p.custom.connection; $("#c-excl").checked = p.custom.exclude_c;
  $("#c-lim-row").hidden = p.custom.exclude_c; $("#c-lim-on").checked = u.cLimOn;
  $("#c-lim-field").hidden = !u.cLimOn || p.custom.exclude_c;
  setRange($("#c-lim"), u.cLim); $("#c-lim-out").textContent = u.cLim;
  const sc = m.scenarios.find((s) => s.id === p.scenario);
  $("#scen-desc").textContent = custom ? "" : sc ? sc.description : "";
  const ys = m.gpz_years || [];
  $("#year-field").hidden = !ys.length;
  if (ys.length) { const yr = $("#gpz-year"); yr.min = ys[0]; yr.max = ys[ys.length - 1]; setRange(yr, p.gpz_year || ys[0]); $("#year-out").textContent = (p.gpz_year || ys[0]) + (p.gpz_year ? " (prognoza)" : " (mapa)"); }
  $$("#variant-chips .chip").forEach((c) => c.classList.toggle("on", p.variants.includes(c.dataset.v)));
  $$("#method-list .opt").forEach((b) => b.classList.toggle("on", b.dataset.m === p.method));
  $("#weights-box").hidden = !usesWeights(p.method);
  $("#experts-box").hidden = !usesExperts(p.method);
  buildExpertControls();
  (m.mcda?.experts || []).forEach((e) => { const v = S.ui.rho[e.id] ?? e.reliability; setRange($("#rho-" + e.id), v); $("#rho-" + e.id + "-out").textContent = (+v).toFixed(2); });
  ["w0", "w1", "w2"].forEach((id, i) => { setRange($("#" + id), u.weights[i]); $("#" + id + "-out").textContent = (+u.weights[i]).toFixed(2); });
  const greedy = NO_EPS.includes(p.method);
  $("#eps-on").disabled = greedy; $("#eps-on").checked = u.epsOn && !greedy;
  $("#eps-field").hidden = !(u.epsOn && !greedy);
  setRange($("#eps"), u.eps); $("#eps-out").textContent = (+u.eps).toLocaleString("pl-PL", { minimumFractionDigits: 1 }) + "%";
  $$("#effort-box input").forEach((inp) => { setRange(inp, p.effort[inp.dataset.key]); inp.closest(".field").querySelector("output").textContent = p.effort[inp.dataset.key] + " pkt"; });
  setRange($("#tl"), p.time_limit); $("#tl-out").textContent = p.time_limit + " s";
  $$("#pick-box .pick-row").forEach((r) => {
    const id = r.dataset.id, st = p.force.includes(id) ? "f" : p.exclude.includes(id) ? "x" : "n";
    $$("button", r).forEach((b) => b.classList.toggle("on", b.classList.contains(st)));
  });
  const pill = $("#ds-pill");
  pill.textContent = m.is_demo ? "DEMO · dane syntetyczne" : "Dane rzeczywiste";
  pill.classList.toggle("demo", m.is_demo);
}

/* ====================================================================== obliczenia */
async function run() {
  const seq = ++S.seq;
  setBusy(true);
  const q = wire();
  let sol;
  try { sol = await api("solve", q); } catch (e) { setBusy(false); toast("Błąd obliczeń: " + e); return; }
  if (seq !== S.seq) return;
  const prev = S.sol;
  S.sol = sol;
  pushHistory(q, sol);
  renderKpis(sol);
  renderStatus(sol);
  renderMapSolution(sol);
  renderPlan(sol);
  renderDistrictBars(sol);
  if (S.cardId) openCard(S.cardId, { keepView: true });
  const fb = $("#front-banner");
  fb.hidden = q.front_idx == null;
  if (q.front_idx != null) $("#front-banner-text").textContent = `Na mapie: ${sol.source}. Limit nakładu i ε z panelu nie dotyczą tego rozwiązania.`;
  S.dirty = new Set(["lab", "scen", "pareto", "export"]);
  refreshView();
  void prev;
}
function setBusy(b) {
  $("#status-pill .dot").className = "dot " + (b ? "busy" : S.sol && S.sol.feasible ? "ok" : "err");
  if (b) $("#status-text").textContent = "Optymalizacja…";
}
function renderStatus(sol) {
  const ok = sol.feasible;
  $("#status-pill .dot").className = "dot " + (ok ? "ok" : "err");
  $("#status-text").textContent = `${sol.message} · ${sol.runtime.toLocaleString("pl-PL", { maximumFractionDigits: 3 })} s`;
  $("#foot-dot").className = "dot " + (ok ? "ok" : "err");
  $("#foot-text").textContent = `${sol.n_cells_relevant} komórek do objęcia · ${sol.n_options} opcji · ${sol.source}`;
}

function metricsOf(sol) { return { nc: sol.new_covered, tot: sol.total_share, min: sol.min_share, eff: sol.effort, c: sol.n_unverified }; }
function pushHistory(q, sol) {
  const last = S.history[S.history.length - 1];
  const key = JSON.stringify([q, S.ui]);
  if (last && last.key === key) return;
  S.histNr += 1;
  S.history.push({ nr: S.histNr, time: new Date().toLocaleTimeString("pl-PL"), key, q, ui: JSON.parse(JSON.stringify(S.ui)), m: metricsOf(sol), status: sol.status, names: sol.names, source: sol.source });
  if (S.history.length > 60) S.history.shift();
}

/* ====================================================================== KPI */
function renderKpis(sol) {
  const h = S.history.filter((x) => x.q.dataset === S.p.dataset);
  const prev = h.length >= 2 ? h[h.length - 2].m : null;
  const cur = metricsOf(sol);
  const delta = (k, fmt, higher = true) => {
    if (!prev) return "";
    const d = cur[k] - prev[k];
    if (Math.abs(d) < 1e-9) return "";
    const good = d > 0 === higher;
    return `<span class="kpi-delta ${good ? "up" : "down"}">${d > 0 ? "▲" : "▼"} ${fmt(d)}</span>`;
  };
  const sg = (d) => (d > 0 ? "+" : "−");
  const pp = (d) => `${sg(d)}${Math.abs(100 * d).toLocaleString("pl-PL", { maximumFractionDigits: 2 })} pp`;
  const cards = [
    ["hero", "Nowo objęci mieszkańcy", fmtInt(sol.new_covered), `próg ${fmtKm(sol.threshold)} po drogach`, delta("nc", (d) => sg(d) + fmtInt(Math.abs(d)))],
    ["", "Mieszkańcy w zasięgu", fmtPct(sol.total_share), `sieć bazowa ${fmtPct(sol.base_share)}`, delta("tot", pp)],
    ["", "Najsłabsza dzielnica", fmtPct(sol.min_share), sol.worst || "–", delta("min", pp)],
    ["", "Nakład", `${sol.effort} pkt`, `${sol.n_selected} z ${sol.P} inwestycji`, delta("eff", (d) => `${sg(d)}${Math.abs(d)} pkt`, false)],
    ["", "Bez danych o zasilaniu", `${sol.n_unverified}`, "wybrane lokalizacje klasy C", delta("c", (d) => `${sg(d)}${Math.abs(d)}`, false)],
  ];
  $("#kpis").innerHTML = cards.map(([cls, l, v, s, d]) => `<div class="kpi ${cls}"><div class="kpi-label">${l}</div><div class="kpi-row"><div class="kpi-value flash">${v}</div>${d}</div><div class="kpi-sub">${esc(s)}</div></div>`).join("");
}

/* ====================================================================== mapa */
let map = null;
const STYLE_URL = { dark: "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json", light: "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json" };
const styleCache = {};
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const theme = () => document.documentElement.dataset.theme;
const isEv = (id) => id.startsWith("ev-");

/** Styl podkładu (wektorowy CARTO). Bez sieci – sam kolor tła; warstwy danych działają dalej. */
async function baseStyle(t) {
  if (styleCache[t]) return styleCache[t];
  try {
    const r = await fetch(STYLE_URL[t]);
    styleCache[t] = await r.json();
  } catch (e) {
    styleCache[t] = { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": t === "dark" ? "#0D1422" : "#FFFFFF" } }] };
    toast("Podkład mapowy niedostępny (brak sieci) – widoczne są same warstwy danych.");
  }
  return styleCache[t];
}
/** Warstwy danych wstawiamy pod etykietami podkładu, żeby nazwy ulic i dzielnic były czytelne. */
function firstSymbol(style) { const l = (style.layers || []).find((x) => x.type === "symbol"); return l ? l.id : undefined; }

async function initMap() {
  const style = await baseStyle(theme());
  map = new maplibregl.Map({ container: "map", style, attributionControl: false, dragRotate: false, pitchWithRotate: false, bounds: S.meta.bounds, fitBoundsOptions: { padding: 30 } });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  map.on("load", () => { addDataLayers(firstSymbol(map.getStyle())); applyLayers(); if (S.sol) renderMapSolution(S.sol); });
  setAttrib();
  buildLayerChips();
}
async function setMapTheme(t) {
  if (!map) return;
  const next = await baseStyle(t);
  map.setStyle(next, {
    transformStyle: (prev, nxt) => {
      const evSrc = Object.fromEntries(Object.entries(prev.sources).filter(([k]) => isEv(k)));
      const evLayers = prev.layers.filter((l) => isEv(l.id));
      const layers = [...nxt.layers];
      const i = layers.findIndex((l) => l.type === "symbol");
      layers.splice(i < 0 ? layers.length : i, 0, ...evLayers);
      return { ...nxt, sources: { ...nxt.sources, ...evSrc }, layers };
    },
  });
  map.once("idle", () => { applyLayers(); lastStateCells = []; if (S.sol) renderMapSolution(S.sol); });
}

function addDataLayers(beforeId) {
  const m = S.meta;
  map.addSource("ev-cells", { type: "geojson", data: m.cells, promoteId: "i" });
  map.addSource("ev-districts", { type: "geojson", data: m.districts });
  map.addSource("ev-stations", { type: "geojson", data: stationsFC() });
  map.addSource("ev-cands", { type: "geojson", data: candFC() });
  map.addLayer({ id: "ev-cells", type: "fill", source: "ev-cells", paint: {} }, beforeId);
  map.addLayer({ id: "ev-districts", type: "line", source: "ev-districts", paint: { "line-width": 1.2 } }, beforeId);
  map.addLayer({ id: "ev-stations", type: "circle", source: "ev-stations", paint: { "circle-radius": 3.6, "circle-color": "#60A5FA", "circle-stroke-width": 1.2, "circle-stroke-color": "rgba(7,11,20,.8)" } });
  map.addSource("ev-gpz", { type: "geojson", data: gpzFC() });
  map.addLayer({ id: "ev-gpz", type: "circle", source: "ev-gpz", paint: {
    "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 4.5, 14, 9],
    "circle-color": ["case", ["<=", ["get", "mw"], 0], "#F43F5E", "rgba(0,0,0,0)"], "circle-stroke-width": 2,
    "circle-stroke-color": ["case", ["<=", ["get", "mw"], 0], "#F43F5E", "#F59E0B"] } });
  map.addLayer({ id: "ev-gpz-label", type: "symbol", source: "ev-gpz", minzoom: 10.5, layout: {
    "text-field": ["concat", ["to-string", ["get", "mw"]], " MW"], "text-size": 10, "text-offset": [0, 1.15], "text-anchor": "top",
    "text-font": ["Montserrat SemiBold", "Open Sans Bold", "Noto Sans Regular"] }, paint: { "text-color": ["case", ["<=", ["get", "mw"], 0], "#F43F5E", "#F59E0B"], "text-halo-width": 1.2, "text-halo-color": "rgba(7,11,20,.85)" } });
  map.addLayer({
    id: "ev-cands", type: "circle", source: "ev-cands", filter: ["!=", ["get", "st"], "sel"],
    paint: {
      "circle-radius": ["case", ["==", ["get", "st"], "focus"], 8, 5.5],
      "circle-color": ["case", ["==", ["get", "st"], "excl"], "rgba(120,130,150,.35)", "rgba(0,0,0,0)"],
      "circle-stroke-width": 2,
    },
  });
  const pop = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 10 });
  const hover = (layer, html) => {
    map.on("mousemove", layer, (e) => { map.getCanvas().style.cursor = "pointer"; pop.setLngLat(e.lngLat).setHTML(html(e.features[0].properties)).addTo(map); });
    map.on("mouseleave", layer, () => { map.getCanvas().style.cursor = ""; pop.remove(); });
  };
  hover("ev-cands", (p) => `<div class="pop-title">${esc(p.name)}</div><div class="pop-sub">${esc(p.district)} · klasa ${esc(p.cls)}${p.st === "excl" ? " · wykluczony" : ""}</div>`);
  hover("ev-stations", (p) => `<div class="pop-title">${esc(p.name)}</div><div class="pop-sub">istniejąca ładowarka DC · ${esc(p.source)}</div>`);
  hover("ev-gpz", (p) => `<div class="pop-title">GPZ ${esc(p.name)} (${esc(p.code)})</div><div class="pop-sub">wolna moc SN dla odbiorców: <b>${esc(p.mw)} MW</b> · TAURON, dane orientacyjne<br>poziom GPZ – nie moc dostępna na parkingu</div>`);
  map.on("click", "ev-cands", (e) => openCard(e.features[0].properties.id));
}
function setAttrib() {
  $("#attrib").textContent = S.meta.is_demo ? "© OpenStreetMap contributors © CARTO · Dane: DEMO – syntetyczne" : S.boot.attribution;
}
function pointsFC(arr, props) {
  return { type: "FeatureCollection", features: arr.map((a) => ({ type: "Feature", geometry: { type: "Point", coordinates: [a.lon, a.lat] }, properties: props(a) })) };
}
const stationsFC = () => pointsFC(S.meta.stations, (s) => ({ name: s.name, source: s.source }));
const gpzFC = () => pointsFC(S.meta.gpz || [], (g) => ({ name: g.name, code: g.code, mw: g.mw }));
function candFC() {
  const sel = new Set(S.sol ? S.sol.selected : []);
  return pointsFC(S.meta.candidates, (c) => ({
    id: c.id, name: c.name, district: c.district, cls: c.cls,
    st: sel.has(c.id) ? "sel" : S.p.exclude.includes(c.id) ? "excl" : S.cardId === c.id ? "focus" : "none",
  }));
}

function applyLayers() {
  if (!map || !map.getLayer("ev-cells")) return;
  const L = S.layers, dark = theme() === "dark";
  const st = ["coalesce", ["feature-state", "st"], 0];
  const popRamp = ["interpolate", ["linear"], ["coalesce", ["get", "pop"], 0], 0, 0.0, 200, 0.14, 1500, 0.34, 4000, 0.52];
  map.setPaintProperty("ev-cells", "fill-color", ["case", ["==", st, 2], css("--accent"), ["==", st, 1], css("--base-cell"), dark ? "#8FA3BF" : "#475569"]);
  map.setPaintProperty("ev-cells", "fill-opacity", ["case",
    ["==", st, 2], L.new ? 0.88 : L.density ? popRamp : 0,
    ["==", st, 1], L.base ? 0.45 : L.density ? popRamp : 0,
    L.density ? popRamp : 0]);
  map.setPaintProperty("ev-cells", "fill-outline-color", "rgba(0,0,0,0)");
  map.setPaintProperty("ev-districts", "line-color", dark ? "rgba(232,238,246,.4)" : "rgba(15,23,42,.4)");
  map.setLayoutProperty("ev-districts", "visibility", L.districts ? "visible" : "none");
  map.setLayoutProperty("ev-stations", "visibility", L.stations ? "visible" : "none");
  ["ev-gpz", "ev-gpz-label"].forEach((id) => map.getLayer(id) && map.setLayoutProperty(id, "visibility", L.gpz ? "visible" : "none"));
  map.setLayoutProperty("ev-cands", "visibility", L.candidates ? "visible" : "none");
  map.setPaintProperty("ev-cands", "circle-stroke-color", ["case", ["==", ["get", "st"], "excl"], "#7A869A", ["==", ["get", "st"], "focus"], dark ? css("--accent") : "#4B6B00", dark ? "#E8EEF6" : "#0B1220"]);
  map.getStyle().layers.filter((l) => !isEv(l.id)).forEach((l) => map.setLayoutProperty(l.id, "visibility", L.basemap ? "visible" : "none"));
  renderLegend();
}

function buildLayerChips() {
  const defs = [["new", "Nowo objęte", "var(--accent)"], ["base", "Zasięg bazowy", "var(--base-cell)"], ["density", "Ludność 250 m", "#8FA3BF"], ["stations", "Istniejące DC", "#60A5FA"], ["gpz", "GPZ (TAURON)", "#F59E0B"], ["candidates", "Kandydaci", "transparent"], ["districts", "Dzielnice", "transparent"], ["basemap", "Podkład", "transparent"]];
  $("#layer-chips").innerHTML = defs.map(([k, l, c]) => `<button type="button" class="chip" data-layer="${k}"><span class="sw" style="background:${c};${c === "transparent" ? "border:1.5px solid var(--muted)" : ""}"></span>${l}</button>`).join("");
  $$("#layer-chips .chip").forEach((b) => b.addEventListener("click", () => { S.layers[b.dataset.layer] = !S.layers[b.dataset.layer]; syncChips(); applyLayers(); }));
  syncChips();
}
function syncChips() { $$("#layer-chips .chip").forEach((b) => b.classList.toggle("on", S.layers[b.dataset.layer])); }
function renderLegend() {
  $("#legend").innerHTML = [
    `<div class="lg"><span class="marker" style="width:16px;height:16px;font-size:9px;border-width:2px">1</span>rekomendowana lokalizacja</div>`,
    `<div class="lg"><span class="ring" style="border-color:var(--text)"></span>kandydat (parking)</div>`,
    `<div class="lg"><span class="ring" style="border-color:#7A869A;background:rgba(120,130,150,.35)"></span>wykluczony</div>`,
    `<div class="lg"><span class="ring" style="border-color:#60A5FA;background:#60A5FA"></span>istniejąca ładowarka DC</div>`,
    ...((S.meta.gpz || []).length ? [`<div class="lg"><span class="ring" style="border-color:#F59E0B;border-width:2px"></span>GPZ z wolną mocą SN · <span class="ring" style="border-color:#F43F5E;background:#F43F5E;margin-left:4px"></span>GPZ 0 MW</div>`] : []),
    `<div class="lg"><span class="sw" style="background:var(--accent)"></span>komórka 250 m nowo objęta</div>`,
    `<div class="lg"><span class="sw" style="background:var(--base-cell);opacity:.7"></span>objęta przez sieć bazową</div>`,
  ].join("");
}

let lastStateCells = [];
function renderMapSolution(sol) {
  if (!map || !map.getSource("ev-cells")) return;
  lastStateCells.forEach((i) => map.removeFeatureState({ source: "ev-cells", id: i }));
  sol.base_cells.forEach((i) => map.setFeatureState({ source: "ev-cells", id: i }, { st: 1 }));
  sol.new_cells.forEach((i) => map.setFeatureState({ source: "ev-cells", id: i }, { st: 2 }));
  lastStateCells = [...sol.base_cells, ...sol.new_cells];
  map.getSource("ev-cands").setData(candFC());
  S.markers.forEach((mk) => mk.remove());
  S.markers = sol.selected_full.map((s, i) => {
    const e = document.createElement("div");
    e.className = "marker" + (s.forced ? " forced" : "") + (S.cardId === s.id ? " sel" : "");
    e.textContent = i + 1;
    e.title = s.name;
    e.addEventListener("click", (ev) => { ev.stopPropagation(); openCard(s.id); });
    return new maplibregl.Marker({ element: e }).setLngLat([s.lon, s.lat]).addTo(map);
  });
}

/* ====================================================================== inspektor */
function renderPlan(sol) {
  const ol = $("#plan-list");
  if (!sol.selected_full.length) { ol.innerHTML = `<li class="empty">${esc(sol.message)}</li>`; return; }
  ol.innerHTML = sol.selected_full.map((s, i) => `<li><button type="button" class="plan-item${S.cardId === s.id ? " sel" : ""}" data-id="${esc(s.id)}">
    <span class="plan-n">${i + 1}</span>
    <span style="min-width:0"><div class="plan-name">${esc(s.name)}</div><div class="plan-meta">${esc(s.variant_label)} · ${esc(s.district)} · ${esc(s.investment_type)}${s.forced ? " · wymuszony" : ""}</div></span>
    <span class="plan-eff"><span class="badge ${esc(s.cls)}">${esc(s.cls)}</span><div style="margin-top:3px">${s.effort} pkt</div></span></button></li>`).join("");
  $$(".plan-item", ol).forEach((b) => b.addEventListener("click", () => openCard(b.dataset.id, { fly: true })));
}
function renderDistrictBars(sol) {
  const rows = [...sol.districts].sort((a, b) => a.after - b.after);
  $("#district-bars").innerHTML = rows.map((d) => `<div class="dbar" title="${esc(d.name)}: ${d.base.toFixed(2)}% → ${d.after.toFixed(2)}%">
    <span class="dbar-name${d.name === sol.worst ? " worst" : ""}">${esc(d.name)}</span>
    <span class="dbar-track"><span class="dbar-base" style="width:${d.base}%"></span><span class="dbar-gain" style="left:${d.base}%;width:${Math.max(0, d.after - d.base)}%"></span></span>
    <span class="dbar-val">${d.after.toLocaleString("pl-PL", { maximumFractionDigits: 1 })}%</span></div>`).join("");
}

async function openCard(id, opts = {}) {
  S.cardId = id;
  if (map && map.getSource("ev-cands") && !opts.keepView) map.getSource("ev-cands").setData(candFC());
  $$(".plan-item").forEach((b) => b.classList.toggle("sel", b.dataset.id === id));
  S.markers.forEach((mk) => mk.getElement().classList.toggle("sel", mk.getElement().title === (S.meta.candidates.find((c) => c.id === id) || {}).name));
  const c = await api("card", wire(), id);
  if (S.cardId !== id) return;
  const inPlan = S.sol && S.sol.selected.includes(id);
  const forced = S.p.force.includes(id), excluded = S.p.exclude.includes(id);
  const k = c.card || {};
  const rows = [
    ["Status w planie", inPlan ? "rekomendowany" : excluded ? "wykluczony przez użytkownika" : "niewybrany"],
    ["Dzielnica", c.district], ["Rodzaj", c.kind], ["Typ inwestycji", c.investment_type], ["Pojemność", c.capacity],
    ["Infrastruktura", k.infrastruktura_typ], ["Źródło infrastruktury", k.infrastruktura_zrodlo],
    ["Najbliższy GPZ (TAURON)", k.gpz_nazwa && k.gpz_nazwa !== "brak danych" ? `${k.gpz_nazwa}, ${k.gpz_odleglosc_m} m` : null],
    ["Wolna moc SN w GPZ", k.gpz_wolna_moc_sn_mw && k.gpz_wolna_moc_sn_mw !== "brak danych" ? `${k.gpz_wolna_moc_sn_mw} MW (poziom GPZ, dane orientacyjne – nie moc na parkingu)` : null],
    ["Potwierdzona dodatkowa moc", k.potwierdzona_dodatkowa_moc_kw], ["Ocena oparta na", k.ocena_oparta_na],
    ["Istniejące urządzenia", k.istniejace_urzadzenia], ["Źródło", c.source], ["Weryfikacja", k.status_weryfikacji],
    ["Uwagi", k.uwagi],
  ].filter((r) => r[1] != null && r[1] !== "");
  $("#card").innerHTML = `<div class="card-head"><div class="card-name">${esc(c.name)}</div><span class="badge ${esc(c.screening_class)}">klasa ${esc(c.screening_class)}</span></div>
    ${c.gain != null ? `<div class="gain"><b>+${fmtInt(c.gain)}</b><span class="hint" style="margin:0">mieszkańców, gdyby była to jedyna nowa stacja</span></div>` : ""}
    <div class="card-actions">
      <button type="button" class="btn ${forced ? "primary" : ""}" id="card-force">${forced ? "Wymuszony ✓" : "Wymuś w planie"}</button>
      <button type="button" class="btn danger ${excluded ? "on" : ""}" id="card-excl">${excluded ? "Wykluczony ✕" : "Wyklucz"}</button>
    </div>
    <dl class="kv">${rows.map(([a, b]) => `<dt>${esc(a)}</dt><dd>${esc(b)}</dd>`).join("")}</dl>`;
  $("#card-force").addEventListener("click", () => setPick(id, forced ? null : "force"));
  $("#card-excl").addEventListener("click", () => setPick(id, excluded ? null : "exclude"));
  if (opts.fly && map) map.flyTo({ center: [c.lon, c.lat], zoom: Math.max(map.getZoom(), 12.5), duration: 700 });
}

/* ====================================================================== widoki */
function showView(v) {
  S.view = v;
  $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === v));
  $$(".view").forEach((e) => e.classList.toggle("active", e.id === "view-" + v));
  if (v === "map" && map) setTimeout(() => map.resize(), 0);
  refreshView();
}
function refreshView() {
  const v = S.view;
  if (v === "data") return renderData();
  if (!S.dirty.has(v)) return;
  S.dirty.delete(v);
  if (v === "lab") renderLab();
  if (v === "scen") renderScen();
  if (v === "pareto") renderPareto();
  if (v === "export") renderExport();
}
function table(cols, rows, opts = {}) {
  return `<table><thead><tr>${cols.map((c) => `<th class="${c.n ? "n" : ""}">${esc(c.h)}</th>`).join("")}</tr></thead><tbody>${rows.map((r, i) =>
    `<tr class="${opts.rowClass ? opts.rowClass(r, i) : ""}" data-i="${i}">${cols.map((c) => `<td class="${c.n ? "n" : ""} ${c.wrap ? "wrap" : ""}">${c.html ? c.f(r, i) : esc(c.f(r, i))}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}
const mtag = (m) => `<span class="mtag"><i style="background:${METHOD_COL[m] || "#94A3B8"}"></i>${esc(m)}</span>`;
const stTag = (s) => `<span class="${s === "optimal" || s === "feasible" ? "st-ok" : "st-bad"}">${esc(s)}</span>`;

/* ---------------------------------------------------------------- laboratorium */
async function renderLab() {
  const seq = S.seq, q = wire();
  const res = await api("compare_methods", q);
  if (seq !== S.seq) return;
  $("#lab-methods-note").textContent = `Te same dane, ograniczenia, skala nakładu, wymuszenia i wykluczenia.` + (res.enum ? " Enumeracja sprawdza optimum przez przegląd wszystkich planów." : ` Pełna enumeracja pominięta (${res.n_options} opcji, P > 6, wymuszenia lub ε).`);
  $("#lab-methods").innerHTML = `<div class="table-wrap">${table([
    { h: "Metoda", html: true, f: (r) => mtag(r.method) }, { h: "Status", html: true, f: (r) => stTag(r.status) },
    { h: "Nowo objęci", n: true, f: (r) => fmtInt(r.new_covered) }, { h: "Różnica", n: true, f: (r) => (r.gap === 0 ? "0" : fmtInt(r.gap)) },
    { h: "Min. udział", n: true, f: (r) => fmtPct(r.min_share, 2) }, { h: "Nakład", n: true, f: (r) => r.effort + " pkt" },
    { h: "Klasa C", n: true, f: (r) => r.n_unverified }, { h: "Czas", n: true, f: (r) => r.runtime.toLocaleString("pl-PL", { minimumFractionDigits: 3, maximumFractionDigits: 3 }) + " s" },
    { h: "Wspólne z planem", n: true, f: (r) => r.common }, { h: "Lokalizacje", wrap: true, f: (r) => r.names.join("; ") },
  ], res.rows, { rowClass: (r) => (r.method === q.method ? "cur" : "") })}</div>`;
  const g = $("#lab-method-charts");
  g.innerHTML = '<div></div><div></div><div></div>';
  const [a, b, c] = g.children;
  const rows = (k, f) => res.rows.map((r) => ({ label: r.method, value: k(r), color: METHOD_COL[r.method], text: f(k(r)) }));
  Charts.hbars(a, { title: "Nowo objęci mieszkańcy", sub: "↑ więcej = lepiej", rows: rows((r) => r.new_covered, fmtInt) });
  Charts.hbars(b, { title: "Najsłabsza dzielnica", sub: "↑", rows: rows((r) => 100 * r.min_share, (v) => v.toLocaleString("pl-PL", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + "%") });
  Charts.hbars(c, { title: "Nakład", sub: "↓ mniej = lepiej", rows: rows((r) => r.effort, (v) => v + " pkt") });
  renderDominance(res);
  renderSweepControls();
  renderSweep();
  renderHistory();
}
function renderDominance(res) {
  const rk = res.rows.filter((r) => r.dominance);
  $("#lab-dominance").innerHTML = `<div class="table-wrap">${table([
    { h: "Metoda", html: true, f: (r) => mtag(r.method) },
    { h: "Plan: nowo objęci", n: true, f: (r) => fmtInt(r.new_covered) }, { h: "Min. udział", n: true, f: (r) => fmtPct(r.min_share, 2) },
    { h: "Nakład", n: true, f: (r) => r.effort + " pkt" },
    { h: "MILP przy tych samych ograniczeniach", n: true, f: (r) => (r.dominance.tested ? fmtInt(r.dominance.milp_new_covered) : "–") },
    { h: "Wynik testu", html: true, f: (r) => !r.dominance.tested ? `<span class="badge">brak planu</span>`
        : r.dominance.dominated ? `<span class="badge bad">zdominowany · +${fmtInt(r.dominance.gain)} (+${(100 * r.dominance.gain_pct).toLocaleString("pl-PL", { maximumFractionDigits: 0 })}%)</span>`
        : `<span class="badge ok">niezdominowany</span>` },
    { h: "Plan MILP", wrap: true, f: (r) => (r.dominance.dominated ? r.dominance.milp_names.join("; ") : "–") },
  ], rk)}</div>`;
  const g = $("#lab-rankings");
  const rr = res.rows.filter((r) => r.ranking && r.ranking.length);
  g.innerHTML = rr.map(() => "<div></div>").join("");
  rr.forEach((r, i) => {
    const sel = new Set(r.selected);
    const z = r.params.zgodnosc || {}, ex = r.params.eksperci || {};
    const sub = `eksperci (ρ): ${Object.entries(ex).map(([k, v]) => `${k} ${v.toLocaleString("pl-PL")}`).join(" · ")}`
      + ` · zgodność ekspertów τ Kendalla (średnia par): ${z.tau_srednia_par == null ? "–" : z.tau_srednia_par.toLocaleString("pl-PL")}`;
    Charts.hbars(g.children[i], { title: `${(METHOD_SHORT[r.method] || [0, r.method])[1]} – 10 najlepszych parkingów`, sub,
      rows: r.ranking.slice(0, 10).map((x) => ({ label: x.name, value: x.score, color: sel.has(x.id) ? METHOD_COL[r.method] : "#64748B",
        text: x.score.toLocaleString("pl-PL", { minimumFractionDigits: 3, maximumFractionDigits: 3 }) + (sel.has(x.id) ? " · w planie" : "") })) });
  });
}
const SWEEP = [["P", "Liczba P"], ["budget", "Limit nakładu"], ["threshold", "Próg"], ["min_share", "ε"], ["w_eq", "Waga równości"]];
function renderSweepControls() {
  const seg = $("#sweep-param");
  if (!seg.children.length) {
    seg.innerHTML = SWEEP.map(([k, l]) => `<button type="button" data-k="${k}">${l}</button>`).join("");
    $$("button", seg).forEach((b) => b.addEventListener("click", () => { S.sweepParam = b.dataset.k; renderSweepControls(); renderSweep(); }));
  }
  $$("button", seg).forEach((b) => b.classList.toggle("on", b.dataset.k === S.sweepParam));
  let allowed = S.boot.methods.filter((m) => !(S.sweepParam === "min_share" && NO_EPS.includes(m)));
  if (S.sweepParam === "w_eq") allowed = [WEIGHTED];
  if (!S.sweepMethods) S.sweepMethods = [...new Set([S.p.method, GREEDY])];
  const chosen = S.sweepMethods.filter((m) => allowed.includes(m));
  const box = $("#sweep-methods");
  box.innerHTML = allowed.map((m) => `<button type="button" class="chip ${chosen.includes(m) || S.sweepParam === "w_eq" ? "on" : ""}" data-m="${esc(m)}"><span class="sw" style="background:${METHOD_COL[m]}"></span>${esc((METHOD_SHORT[m] || [0, m])[1])}</button>`).join("");
  $$(".chip", box).forEach((c) => c.addEventListener("click", () => {
    const m = c.dataset.m;
    S.sweepMethods = S.sweepMethods.includes(m) ? S.sweepMethods.filter((x) => x !== m) : [...S.sweepMethods, m];
    renderSweepControls(); renderSweep();
  }));
}
async function renderSweep() {
  let methods = S.sweepMethods.filter((m) => S.boot.methods.includes(m));
  if (S.sweepParam === "w_eq") methods = [WEIGHTED];
  if (S.sweepParam === "min_share") methods = methods.filter((m) => !NO_EPS.includes(m));
  const g = $("#sweep-charts");
  if (!methods.length) { g.innerHTML = `<p class="empty">Wybierz co najmniej jedną metodę.</p>`; $("#sweep-note").textContent = ""; return; }
  g.style.opacity = 0.5;
  const seq = S.seq, param = S.sweepParam;
  const res = await api("sweep", wire(), param, methods);
  if (seq !== S.seq || param !== S.sweepParam) return;
  g.style.opacity = 1;
  g.innerHTML = '<div></div><div></div><div></div>';
  const ser = (k) => res.series.map((s, i) => ({ name: s.method, color: METHOD_COL[s.method], dash: METHOD_DASH[s.method], shape: i % 2 ? "square" : "circle", points: s.points.map((p) => ({ x: p.x, y: p.status === "optimal" || p.status === "feasible" ? p[k] : null })) }));
  const xfmt = (v) => v.toLocaleString("pl-PL", { maximumFractionDigits: 2 });
  Charts.lines(g.children[0], { title: "Nowo objęci", xLabel: res.label, series: ser("new_covered"), vline: res.current, xfmt });
  Charts.lines(g.children[1], { title: "Najsłabsza dzielnica [%]", xLabel: res.label, series: ser("min_share"), vline: res.current, xfmt, yfmt: (v) => v.toLocaleString("pl-PL", { maximumFractionDigits: 1 }) });
  Charts.lines(g.children[2], { title: "Nakład [pkt]", xLabel: res.label, series: ser("effort"), vline: res.current, xfmt });
  let note = "";
  if (res.series.length > 1) {
    const ref = JSON.stringify(res.series[0].points.map((p) => p.new_covered));
    const same = res.series.slice(1).filter((s) => JSON.stringify(s.points.map((p) => p.new_covered)) === ref).map((s) => s.method);
    if (same.length) note += `${same.join(", ")} daje to samo pokrycie co ${res.series[0].method} dla wszystkich wartości – linie się pokrywają. `;
  }
  const bad = res.series.flatMap((s) => s.points.filter((p) => !(p.status === "optimal" || p.status === "feasible")).map((p) => xfmt(p.x)));
  if (bad.length) note += `Brak rozwiązania dopuszczalnego dla: ${[...new Set(bad)].join(", ")} (punkty pominięte).`;
  $("#sweep-note").textContent = note;
}
function renderHistory() {
  const h = S.history.filter((x) => x.q.dataset === S.p.dataset);
  const cur = h[h.length - 1];
  Charts.scatter($("#hist-chart"), {
    title: "Przebiegi: nakład × nowo objęci", height: 330, xLabel: "nakład [pkt]", yLabel: "nowo objęci",
    points: h.map((x) => ({ x: x.m.eff, y: x.m.nc, r: 6, label: x.nr, color: METHOD_COL[x.q.method], ring: x === cur,
      tip: `<b>Przebieg ${x.nr}</b> · ${esc(x.q.method)}<br><span class="m">nakład:</span> ${x.m.eff} pkt<br><span class="m">nowo objęci:</span> ${fmtInt(x.m.nc)}<br><span class="m">min. udział:</span> ${fmtPct(x.m.min, 2)}`, onClick: () => restore(x) })),
  });
  const rows = [...h].reverse();
  $("#hist-table").innerHTML = table([
    { h: "Nr", f: (r) => r.nr }, { h: "Metoda", html: true, f: (r) => `<span class="mtag" title="${esc(r.q.method)}"><i style="background:${METHOD_COL[r.q.method]}"></i>${esc((METHOD_SHORT[r.q.method] || [r.q.method])[0])}</span>` },
    { h: "Scen.", f: (r) => r.q.scenario.split("_")[0] }, { h: "R", n: true, f: (r) => fmtKm(r.q.threshold) }, { h: "P", n: true, f: (r) => r.q.P },
    { h: "Nowo objęci", n: true, f: (r) => fmtInt(r.m.nc) }, { h: "Min. udział", n: true, f: (r) => fmtPct(r.m.min, 2) }, { h: "Nakład", n: true, f: (r) => r.m.eff },
    { h: "", html: true, f: (r) => (r === cur ? `<span class="badge acc">bieżący</span>` : `<button type="button" class="btn small" data-nr="${r.nr}">Przywróć</button>`) },
  ], rows, { rowClass: (r) => (r === cur ? "cur" : "") });
  $$("#hist-table [data-nr]").forEach((b) => b.addEventListener("click", () => restore(S.history.find((x) => x.nr === +b.dataset.nr))));
}
function restore(entry) {
  if (!entry) return;
  S.p = JSON.parse(JSON.stringify(entry.q));
  S.ui = JSON.parse(JSON.stringify(entry.ui));
  S.p.effort = { ...Object.fromEntries(S.meta.effort.map((e) => [e.key, e.default])), ...(S.p.effort || {}) };
  changed({ keepFront: true });
  toast(`Przywrócono parametry przebiegu nr ${entry.nr}.`);
}

/* ---------------------------------------------------------------- scenariusze */
async function renderScen() {
  const seq = S.seq, q = wire();
  const res = await api("compare_scenarios", q);
  if (seq !== S.seq) return;
  $("#scen-table").innerHTML = table([
    { h: "Scenariusz", f: (r) => r.label }, { h: "Status", html: true, f: (r) => stTag(r.status) },
    { h: "Nowo objęci", n: true, f: (r) => fmtInt(r.new_covered) }, { h: "Pokrycie", n: true, f: (r) => fmtPct(r.total_share, 2) },
    { h: "Najsłabsza dzielnica", n: true, f: (r) => fmtPct(r.min_share, 2) }, { h: "Nakład", n: true, f: (r) => r.effort + " pkt" },
    { h: "Klasa C", n: true, f: (r) => r.n_unverified }, { h: "vs S0", n: true, f: (r) => r.change }, { h: "Wybrane", wrap: true, f: (r) => r.names.join("; ") },
  ], res.rows, { rowClass: (r) => (r.id === res.scenario ? "cur" : "") });
  const worst = S.sol ? S.sol.worst : null;
  const rows = [...res.districts].sort((a, b) => a.base - b.base).map((d) => ({ ...d, worst: d.name === worst }));
  Charts.districts($("#scen-districts"), rows, { s0: res.scenario !== "S0_ignoruj" });
}

/* ---------------------------------------------------------------- front Pareto */
async function renderPareto() {
  const seq = S.seq, q = wire();
  $("#pareto-chart").innerHTML = `<div class="empty">Wyznaczanie frontu metodą ε-ograniczeń…</div>`;
  const res = await api("front", q);
  if (seq !== S.seq) return;
  const pts = res.points;
  $("#pareto-note").textContent = `Metoda ε-ograniczeń: max nowego pokrycia przy nakładzie ≤ E (E ∈ {${res.budget_levels.join(", ")}}) i udziale każdej dzielnicy ≥ τ (${res.equity_steps} progów). ${res.n_runs} przebiegów → ${pts.length} punktów niezdominowanych. Wynik dotyczy przebadanej siatki progów. Kliknij punkt, aby zobaczyć plan na mapie.`;
  const zs = pts.map((p) => p.min_share), z0 = Math.min(...zs), z1 = Math.max(...zs);
  const col = (z) => {
    if (z1 - z0 < 5e-4) return "#3B82F6";
    const t = (z - z0) / (z1 - z0);
    return `color-mix(in srgb, #D4FF3A ${Math.round(100 * t)}%, #3B82F6)`;
  };
  const show = (i) => { S.p.front_idx = i; syncControls(); scheduleRun(); showView("map"); };
  Charts.scatter($("#pareto-chart"), {
    title: "Nakład × nowo objęci", sub: z1 - z0 < 5e-4 ? `· wszystkie punkty: min. udział ${fmtPct(z0, 2)}` : "· kolor: min. udział dzielnicy (niebieski → limonkowy)",
    height: 400, xLabel: "nakład [pkt] ↓", yLabel: "nowo objęci ↑",
    points: pts.map((p, i) => ({ x: p.effort, y: p.new_covered, r: 8, label: p.nr, color: col(p.min_share), ring: q.front_idx === i,
      tip: `<b>Rozwiązanie ${p.nr}</b><br><span class="m">nakład:</span> ${p.effort} pkt<br><span class="m">nowo objęci:</span> ${fmtInt(p.new_covered)}<br><span class="m">min. udział:</span> ${fmtPct(p.min_share, 2)} (${esc(p.worst)})<br>${esc(p.names.join("; "))}`, onClick: () => show(i) })),
  });
  $("#pareto-table").innerHTML = table([
    { h: "Nr", f: (r) => r.nr }, { h: "Nowo objęci", n: true, f: (r) => fmtInt(r.new_covered) }, { h: "Min. udział", n: true, f: (r) => fmtPct(r.min_share, 2) },
    { h: "Nakład", n: true, f: (r) => r.effort }, { h: "Lokalizacje", wrap: true, f: (r) => r.names.join("; ") },
  ], pts, { rowClass: (r, i) => "click" + (q.front_idx === i ? " cur" : "") });
  $$("#pareto-table tbody tr").forEach((tr) => tr.addEventListener("click", () => show(+tr.dataset.i)));
}

/* ---------------------------------------------------------------- dane */
async function renderData() {
  const ds = S.p.dataset;
  if (S.dataFor === ds) return;
  S.dataFor = ds;
  const page = $("#data-page");
  page.innerHTML = `<div class="empty">Wczytywanie…</div>`;
  const d = await api("data_info", ds);
  const m = S.meta;
  const gaps = m.is_demo ? `<p class="sub">Zbiór DEMO: dane syntetyczne do prezentacji działania aplikacji – nie opisują rzeczywistego Krakowa.</p>` : `<ul class="notes">
    <li><b>Sieć bazowa:</b> brak lokalnego wyciągu EIPA (dostęp po rejestracji). Istniejące stacje zastępczo z OSM i dokumentacji BIP.</li>
    <li><b>Ludność:</b> NSP 2021 (stan 31.03.2021), siatka 250 m. Liczba mieszkańców jest wagą dostępności – nie szacujemy liczby właścicieli EV.</li>
    <li><b>Odległość:</b> po drogach przejezdnych OSM, od centroidu komórki do węzła przy parkingu.</li>
    <li><b>Zasilanie:</b> brak potwierdzonych limitów mocy (klasa A). Klasa B = udokumentowana obecność infrastruktury, nie dostępna moc. GESUT był niedostępny w dniu pozyskania. <b>Brak danych nie jest traktowany jako zerowa moc.</b></li>
    <li><b>Nakład:</b> jawna skala punktowa (nie złotówki) – edytowalna w panelu „Skala nakładu”.</li></ul>`;
  const stage = (e) => `<div class="stage"><div class="stage-h">${esc(e.etap)}. ${esc(e.nazwa)}<span>${esc(e.czas_s)} s</span></div>${Object.entries(e.liczebnosci || {}).slice(0, 6).map(([k, v]) => `<div class="k">${esc(k)}<b>${esc(typeof v === "number" ? fmtInt(v) : JSON.stringify(v))}</b></div>`).join("")}</div>`;
  const regCols = ["id", "zrodlo", "data_pozyskania", "licencja_ograniczenia", "status"];
  const cardCols = ["parking_name", "screening_class", "infrastruktura_typ", "gpz_nazwa", "gpz_wolna_moc_sn_mw", "potwierdzona_dodatkowa_moc_kw", "ocena_oparta_na"];
  page.innerHTML = `
    <div class="card-block"><div class="block-head"><h2>${esc(d.manifest.etykieta)}</h2><p class="sub">Przetworzono: ${esc(d.manifest.utworzono)}</p></div>
      <div class="stats">
        <div class="stat"><span>Mieszkańcy w siatce</span><b>${fmtInt(m.population)}</b></div>
        <div class="stat"><span>Komórki 250 m</span><b>${fmtInt(m.n_cells)}</b></div>
        <div class="stat"><span>Kandydujące parkingi</span><b>${m.candidates.length}</b></div>
        <div class="stat"><span>Istniejące stacje · dzielnice</span><b>${m.stations.length} · ${m.n_districts}</b></div>
      </div></div>
    <div class="card-block"><div class="block-head"><h2>Aktualność i ograniczenia</h2></div>${gaps}</div>
    <div class="card-block"><div class="block-head"><h2>Scenariusze energetyczne</h2></div><div class="table-wrap">${table([{ h: "Id", f: (r) => r.id }, { h: "Nazwa", f: (r) => r.label }, { h: "Opis", wrap: true, f: (r) => r.description }], d.scenarios)}</div></div>
    <div class="card-block"><div class="block-head"><h2>Etapy przetwarzania</h2><p class="sub">Liczebności przed i po etapach (manifest).</p></div><div class="stages">${(d.manifest.etapy || []).map(stage).join("")}</div></div>
    <div class="card-block"><div class="block-head"><h2>Rejestr danych</h2></div><div class="table-wrap" style="max-height:420px">${table(regCols.map((c) => ({ h: c, wrap: c === "licencja_ograniczenia" || c === "status", f: (r) => r[c] })), d.registry)}</div></div>
    <div class="card-block"><div class="block-head"><h2>Karty screeningu elektroenergetycznego</h2></div><div class="table-wrap" style="max-height:420px">${table(cardCols.map((c) => ({ h: c, wrap: c === "ocena_oparta_na", f: (r) => r[c] })), d.cards)}</div></div>`;
}

/* ---------------------------------------------------------------- eksport */
async function renderExport() {
  const seq = S.seq;
  const res = await api("export_preview", wire());
  if (seq !== S.seq) return;
  $("#export-note").textContent = `Zbiór: ${res.label} · źródło rozwiązania: ${res.source}. Pliki zapisujesz przez systemowe okno „Zapisz jako”.`;
  $("#export-table").innerHTML = res.rows.length ? table(res.columns.map((c) => ({ h: c, n: ["lon", "lat", "nakład [pkt]"].includes(c), f: (r) => r[c] })), res.rows) : `<p class="empty">Brak wybranych lokalizacji.</p>`;
}
async function doExport(kind) {
  const r = await api("export", wire(), kind);
  toast(r.ok ? `Zapisano: ${r.path}` : r.message);
}

/* ====================================================================== motyw, zbiór danych, start */
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  localStorage.setItem("theme", t);
  applyTheme();
}
function applyTheme() {
  setMapTheme(theme());
  Object.values(document.querySelectorAll(".chart")).forEach((c) => c._render && c._render());
}
async function switchDataset(ds) {
  if (ds === S.p.dataset) return;
  S.meta = S.metas[ds] || (S.metas[ds] = await api("meta", ds));
  S.p = defaultParams(S.meta);
  S.cardId = null;
  $("#card").innerHTML = `<p class="hint">Kliknij parking na mapie albo pozycję planu.</p>`;
  buildDatasetControls();
  setAttrib();
  if (map && map.getSource("ev-cells")) {
    lastStateCells = [];
    map.getSource("ev-cells").setData(S.meta.cells);
    map.getSource("ev-districts").setData(S.meta.districts);
    map.getSource("ev-stations").setData(stationsFC());
    map.getSource("ev-gpz").setData(gpzFC());
    map.fitBounds(S.meta.bounds, { padding: 30, duration: 600 });
  }
  changed();
}
let toastTimer;
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.hidden = true), 3500);
}

async function start() {
  document.documentElement.dataset.theme = localStorage.getItem("theme") || "dark";
  S.boot = await api("bootstrap");
  if (!S.boot.default) {
    $("#loader").innerHTML = `<div>Brak przetworzonych danych. Uruchom <code>python -m ev_krakow demo</code> lub <code>python -m ev_krakow preprocess</code>.</div>`;
    return;
  }
  S.meta = S.metas[S.boot.default] = await api("meta", S.boot.default);
  S.p = defaultParams(S.meta);
  buildStaticControls();
  buildDatasetControls();
  syncControls();
  initMap();
  await run();
  $("#loader").classList.add("done");
}
window.addEventListener("pywebviewready", start);
