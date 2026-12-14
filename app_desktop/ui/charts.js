/* Lekkie wykresy SVG (bez zewnętrznych bibliotek): słupki, linie, punkty, paski dzielnic. */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const tipEl = () => document.getElementById("tooltip");

  function tip(ev, html) {
    const t = tipEl();
    t.innerHTML = html;
    t.hidden = false;
    const pad = 14, w = t.offsetWidth, h = t.offsetHeight;
    let x = ev.clientX + pad, y = ev.clientY + pad;
    if (x + w > innerWidth - 8) x = ev.clientX - w - pad;
    if (y + h > innerHeight - 8) y = ev.clientY - h - pad;
    t.style.left = x + "px";
    t.style.top = y + "px";
  }
  function hideTip() { tipEl().hidden = true; }

  function el(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs || {}) if (attrs[k] !== undefined && attrs[k] !== null) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function text(parent, x, y, s, attrs) {
    const t = el("text", Object.assign({ x, y }, attrs || {}), parent);
    t.textContent = s;
    return t;
  }
  function niceTicks(lo, hi, n) {
    if (hi === lo) { hi = lo + 1; }
    const span = hi - lo, step0 = span / Math.max(1, n);
    const mag = Math.pow(10, Math.floor(Math.log10(step0)));
    const err = step0 / mag;
    const step = (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1) * mag;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(+v.toFixed(10));
    if (out.length && out[out.length - 1] < hi - step * 1e-9) out.push(+(out[out.length - 1] + step).toFixed(10));
    return out;
  }
  const fmtN = (v) => (v == null ? "–" : Math.abs(v) >= 1000 ? Math.round(v).toLocaleString("pl-PL") : (+v).toLocaleString("pl-PL", { maximumFractionDigits: 2 }));
  const p2 = (v) => (+v).toLocaleString("pl-PL", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const fmtK = (v) => (Math.abs(v) >= 1000 ? (v / 1000).toLocaleString("pl-PL", { maximumFractionDigits: 1 }) + " tys." : fmtN(v));

  // rejestr wykresów – przerysowanie przy zmianie rozmiaru
  const ro = new ResizeObserver((entries) => {
    for (const e of entries) if (e.target._render && e.target.offsetParent) e.target._render();
  });
  function mount(host, fn) {
    host._render = () => { host.innerHTML = ""; fn(host, host.clientWidth || 420); };
    if (!host._observed) { ro.observe(host); host._observed = true; }
    host._render();
  }

  function frame(host, title, sub) {
    host.classList.add("chart");
    if (title) {
      const h = document.createElement("div");
      h.className = "chart-title";
      h.innerHTML = title + (sub ? ` <span>${sub}</span>` : "");
      host.appendChild(h);
    }
  }

  /* -------------------------------------------------------- słupki poziome */
  function hbars(host, o) {
    mount(host, (h, W) => {
      frame(h, o.title, o.sub);
      const w = W - 24, rowH = 26, labW = o.labelWidth ?? 0, valW = 64;
      const H = o.rows.length * rowH + 6;
      const svg = el("svg", { viewBox: `0 0 ${w} ${H}`, height: H }, h);
      const max = Math.max(1e-9, ...o.rows.map((r) => (r.value == null ? 0 : r.value)));
      o.rows.forEach((r, i) => {
        const y = i * rowH + 4, bw = Math.max(0, ((w - labW - valW) * (r.value || 0)) / max);
        if (labW) text(svg, 0, y + 13, r.label, {});
        const rect = el("rect", { x: labW, y, width: Math.max(bw, r.value ? 3 : 0), height: rowH - 10, rx: 4, fill: r.color }, svg);
        text(svg, labW + bw + 6, y + 12, r.text ?? fmtN(r.value), { style: "fill: var(--text); font-weight: 600" });
        rect.addEventListener("mousemove", (ev) => tip(ev, `<b>${r.label}</b><br>${r.text ?? fmtN(r.value)}`));
        rect.addEventListener("mouseleave", hideTip);
      });
    });
  }

  /* -------------------------------------------------------- linie (wrażliwość) */
  function lines(host, o) {
    mount(host, (h, W) => {
      frame(h, o.title, o.sub);
      const w = W - 24, H = o.height || 210, m = { l: 46, r: 10, t: 8, b: 30 };
      const svg = el("svg", { viewBox: `0 0 ${w} ${H}`, height: H }, h);
      const pts = o.series.flatMap((s) => s.points.filter((p) => p.y != null));
      if (!pts.length) { text(svg, w / 2, H / 2, "brak rozwiązań dopuszczalnych", { "text-anchor": "middle" }); return; }
      const xs = o.series.flatMap((s) => s.points.map((p) => p.x));
      const x0 = Math.min(...xs), x1 = Math.max(...xs);
      let y0 = o.zero === false ? Math.min(...pts.map((p) => p.y)) : 0, y1 = Math.max(...pts.map((p) => p.y));
      if (y1 === y0) y1 = y0 + 1;
      const yt = niceTicks(y0, y1, 4);
      y1 = Math.max(y1, yt[yt.length - 1]);
      const X = (v) => m.l + ((v - x0) / (x1 - x0 || 1)) * (w - m.l - m.r);
      const Y = (v) => H - m.b - ((v - y0) / (y1 - y0)) * (H - m.t - m.b);
      yt.forEach((t) => { el("line", { x1: m.l, x2: w - m.r, y1: Y(t), y2: Y(t), class: "grid" }, svg); text(svg, m.l - 6, Y(t) + 3, (o.yfmt || fmtK)(t), { "text-anchor": "end" }); });
      niceTicks(x0, x1, 5).forEach((t) => text(svg, X(t), H - m.b + 15, (o.xfmt || fmtN)(t), { "text-anchor": "middle" }));
      if (o.xLabel) text(svg, w - m.r, H - 2, o.xLabel, { "text-anchor": "end" });
      if (o.vline != null) el("line", { x1: X(o.vline), x2: X(o.vline), y1: m.t, y2: H - m.b, class: "vline" }, svg);
      o.series.forEach((s, si) => {
        const ok = s.points.filter((p) => p.y != null);
        if (ok.length > 1) el("path", { d: ok.map((p, i) => `${i ? "L" : "M"}${X(p.x)},${Y(p.y)}`).join(""), fill: "none", stroke: s.color, "stroke-width": 2, "stroke-dasharray": s.dash || null, "stroke-linejoin": "round" }, svg);
        ok.forEach((p) => {
          const c = el(s.shape === "square" ? "rect" : "circle", s.shape === "square"
            ? { x: X(p.x) - 4, y: Y(p.y) - 4, width: 8, height: 8, rx: 1.5, fill: s.color, stroke: "var(--card)", "stroke-width": 1.5 }
            : { cx: X(p.x), cy: Y(p.y), r: si === 0 ? 4.5 : 3.6, fill: s.color, stroke: "var(--card)", "stroke-width": 1.5 }, svg);
          const hit = el("circle", { cx: X(p.x), cy: Y(p.y), r: 10, fill: "transparent" }, svg);
          hit.addEventListener("mousemove", (ev) => tip(ev, `<b>${s.name}</b><br><span class="m">${o.xLabel}:</span> ${(o.xfmt || fmtN)(p.x)}<br><span class="m">${o.title}:</span> ${fmtN(p.y)}`));
          hit.addEventListener("mouseleave", hideTip);
          void c;
        });
      });
    });
  }

  /* -------------------------------------------------------- punkty (front, historia) */
  function scatter(host, o) {
    mount(host, (h, W) => {
      frame(h, o.title, o.sub);
      const w = W - 24, H = o.height || 340, m = { l: 56, r: 16, t: 26, b: 36 };
      const svg = el("svg", { viewBox: `0 0 ${w} ${H}`, height: H }, h);
      if (!o.points.length) { text(svg, w / 2, H / 2, "brak punktów", { "text-anchor": "middle" }); return; }
      let x0 = Math.min(...o.points.map((p) => p.x)), x1 = Math.max(...o.points.map((p) => p.x));
      let y0 = 0, y1 = Math.max(...o.points.map((p) => p.y));
      const padx = (x1 - x0 || 10) * 0.08; x0 -= padx; x1 += padx;
      const yt = niceTicks(y0, y1 * 1.08, 5); y1 = yt[yt.length - 1];
      const X = (v) => m.l + ((v - x0) / (x1 - x0)) * (w - m.l - m.r);
      const Y = (v) => H - m.b - ((v - y0) / (y1 - y0 || 1)) * (H - m.t - m.b);
      yt.forEach((t) => { el("line", { x1: m.l, x2: w - m.r, y1: Y(t), y2: Y(t), class: "grid" }, svg); text(svg, m.l - 6, Y(t) + 3, fmtK(t), { "text-anchor": "end" }); });
      niceTicks(x0, x1, 6).forEach((t) => text(svg, X(t), H - m.b + 16, fmtN(t), { "text-anchor": "middle" }));
      if (o.xLabel) text(svg, w - m.r, H - 3, o.xLabel, { "text-anchor": "end" });
      if (o.yLabel) text(svg, 8, 10, o.yLabel, {});
      if (o.connect) {
        const s = [...o.points].sort((a, b) => a.x - b.x);
        el("path", { d: s.map((p, i) => `${i ? "L" : "M"}${X(p.x)},${Y(p.y)}`).join(""), fill: "none", stroke: "var(--line-hi)", "stroke-width": 1.5, "stroke-dasharray": "4 4" }, svg);
      }
      o.points.forEach((p) => {
        if (p.ring) el("circle", { cx: X(p.x), cy: Y(p.y), r: (p.r || 7) + 5, fill: "none", stroke: "var(--accent)", "stroke-width": 2.5 }, svg);
        const c = el("circle", { cx: X(p.x), cy: Y(p.y), r: p.r || 7, fill: p.color || "var(--accent)", stroke: "var(--card)", "stroke-width": 2, style: p.onClick ? "cursor:pointer" : null }, svg);
        if (p.label != null) text(svg, X(p.x), Y(p.y) - (p.r || 7) - 6, p.label, { "text-anchor": "middle", style: "fill: var(--text); font-weight: 600" });
        c.addEventListener("mousemove", (ev) => tip(ev, p.tip));
        c.addEventListener("mouseleave", hideTip);
        if (p.onClick) c.addEventListener("click", () => { hideTip(); p.onClick(); });
      });
    });
  }

  /* -------------------------------------------------------- dzielnice: baza + przyrost (+ znacznik S0) */
  function districts(host, rows, opts) {
    host.classList.add("chart");
    mount(host, (h, W) => {
      const w = W - 24, rowH = 24, labW = 185, H = rows.length * rowH + 30;
      const svg = el("svg", { viewBox: `0 0 ${w} ${H}`, height: H }, h);
      const X = (v) => labW + (v / 100) * (w - labW - 48);
      [0, 25, 50, 75, 100].forEach((t) => { el("line", { x1: X(t), x2: X(t), y1: 0, y2: H - 22, class: "grid" }, svg); text(svg, X(t), H - 8, t + "%", { "text-anchor": "middle" }); });
      rows.forEach((r, i) => {
        const y = i * rowH + 4;
        text(svg, labW - 10, y + 12, r.name, { "text-anchor": "end", style: r.worst ? "fill: var(--text); font-weight: 650" : null });
        el("rect", { x: X(0), y, width: Math.max(0, X(r.base) - X(0)), height: 14, rx: 3, fill: "var(--base-cell)", opacity: 0.75 }, svg);
        const g = Math.max(0, r.after - r.base);
        if (g > 0) el("rect", { x: X(r.base), y, width: Math.max(2, X(r.after) - X(r.base)), height: 14, fill: "var(--accent)" }, svg);
        if (opts && opts.s0 && r.s0 != null && Math.abs(r.s0 - r.after) > 0.005) el("circle", { cx: X(r.s0), cy: y + 7, r: 5, fill: "var(--card)", stroke: "#60A5FA", "stroke-width": 2 }, svg);
        text(svg, X(r.after) + 6, y + 11, r.after.toLocaleString("pl-PL", { maximumFractionDigits: 1 }) + "%", { style: "fill: var(--text)" });
        const hit = el("rect", { x: 0, y: y - 4, width: w, height: rowH, fill: "transparent" }, svg);
        hit.addEventListener("mousemove", (ev) => tip(ev, `<b>${r.name}</b><br><span class="m">sieć bazowa:</span> ${p2(r.base)}%<br><span class="m">po planie:</span> ${p2(r.after)}% (+${p2(g)} pp)` + (r.s0 != null ? `<br><span class="m">plan S0:</span> ${p2(r.s0)}%` : "") + `<br><span class="m">ludność:</span> ${fmtN(r.pop)}`));
        hit.addEventListener("mouseleave", hideTip);
      });
    });
  }

  window.Charts = { hbars, lines, scatter, districts, tip, hideTip, fmtN, fmtK };
})();
