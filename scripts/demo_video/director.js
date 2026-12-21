/* Reżyser nagrania: zbliżenia kamery, kursor, podświetlenia, opisy ze strzałkami, plansze rozdziałów.
   Wstrzykiwany do interfejsu app_desktop/ui wyłącznie na czas nagrywania wideo. */
(() => {
  const css = `
  html.rec, html.rec body { background: radial-gradient(1200px 700px at 50% 35%, #13203a 0%, #070B14 70%) !important; }
  html.rec #app { transform-origin: 0 0; transition: transform 1.25s cubic-bezier(.65,0,.25,1), border-radius .8s, box-shadow .8s; will-change: transform; }
  html.rec #app.framed { border-radius: 18px; overflow: hidden; box-shadow: 0 50px 140px rgba(0,0,0,.65), 0 0 0 1px rgba(255,255,255,.08); }
  #rec-layer { position: fixed; inset: 0; pointer-events: none; z-index: 1000; font-family: -apple-system, "SF Pro Display", Inter, sans-serif; }
  .rec-lights { position: absolute; top: 15px; left: 16px; display: flex; gap: 8px; z-index: 5; }
  .rec-lights i { width: 12px; height: 12px; border-radius: 50%; display: block; }
  #rec-cursor { position: absolute; left: 0; top: 0; width: 26px; height: 26px; transition: transform .75s cubic-bezier(.45,0,.2,1), opacity .3s; filter: drop-shadow(0 3px 6px rgba(0,0,0,.5)); opacity: 0; }
  .rec-ripple { position: absolute; width: 18px; height: 18px; margin: -9px 0 0 -9px; border-radius: 50%; border: 2.5px solid #D4FF3A; animation: rec-rip .6s ease-out forwards; }
  @keyframes rec-rip { from { transform: scale(.4); opacity: 1; } to { transform: scale(3.2); opacity: 0; } }
  .rec-ring { position: absolute; border-radius: 14px; border: 3px solid #D4FF3A; box-shadow: 0 0 0 6px rgba(212,255,58,.18), 0 0 40px rgba(212,255,58,.35); transition: all .55s cubic-bezier(.45,0,.2,1); opacity: 0; }
  .rec-ring.on { opacity: 1; }
  .rec-call { position: absolute; max-width: 360px; padding: 14px 18px; border-radius: 14px; background: rgba(10,15,27,.92); border: 1.5px solid rgba(212,255,58,.75); color: #F1F5F9; box-shadow: 0 20px 50px rgba(0,0,0,.55); backdrop-filter: blur(10px); opacity: 0; transform: translateY(10px) scale(.96); transition: opacity .45s, transform .45s cubic-bezier(.2,.9,.3,1.2); }
  .rec-call.on { opacity: 1; transform: none; }
  .rec-call b { display: block; font-size: 19px; font-weight: 700; letter-spacing: -.01em; color: #D4FF3A; margin-bottom: 3px; }
  .rec-call span { font-size: 15px; line-height: 1.4; color: #CBD5E1; }
  .rec-arrow { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  .rec-arrow path { fill: none; stroke: #D4FF3A; stroke-width: 3; stroke-linecap: round; filter: drop-shadow(0 2px 6px rgba(0,0,0,.5)); }
  .rec-arrow .head { fill: #D4FF3A; stroke: none; }
  .rec-chapter { position: absolute; left: 44px; bottom: 40px; display: flex; align-items: center; gap: 14px; padding: 12px 22px 12px 12px; border-radius: 999px; background: rgba(10,15,27,.9); border: 1px solid rgba(255,255,255,.12); box-shadow: 0 16px 40px rgba(0,0,0,.5); transform: translateX(-40px); opacity: 0; transition: all .6s cubic-bezier(.2,.9,.3,1.1); }
  .rec-chapter.on { transform: none; opacity: 1; }
  .rec-chapter .n { width: 38px; height: 38px; border-radius: 50%; background: #D4FF3A; color: #070B14; display: grid; place-items: center; font-weight: 800; font-size: 15px; }
  .rec-chapter .t { color: #F1F5F9; font-size: 20px; font-weight: 650; letter-spacing: -.01em; }
  .rec-veil { position: absolute; inset: 0; background: #070B14; opacity: 0; transition: opacity .28s ease; }
  .rec-title { position: absolute; left: 0; right: 0; top: 0; bottom: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 18px; text-align: center; opacity: 0; transition: opacity .9s; }
  .rec-title.on { opacity: 1; }
  .rec-title .logo { display: flex; align-items: center; gap: 18px; transform: translateY(16px); transition: transform 1.1s cubic-bezier(.2,.9,.3,1); }
  .rec-title.on .logo { transform: none; }
  .rec-title .name { font-size: 76px; font-weight: 800; letter-spacing: -.04em; color: #F1F5F9; }
  .rec-title .name em { font-style: normal; color: #94A3B8; font-weight: 600; }
  .rec-title .tag { font-size: 26px; color: #B6C2D4; letter-spacing: -.01em; }
  .rec-title .tag b { color: #D4FF3A; font-weight: 650; }
  .rec-title .meta { margin-top: 10px; font-size: 17px; color: #8A98AE; letter-spacing: .02em; }
  .rec-title .pills { display: flex; gap: 10px; margin-top: 8px; }
  .rec-title .pills span { border: 1px solid rgba(255,255,255,.16); border-radius: 999px; padding: 8px 16px; font-size: 16px; color: #CBD5E1; background: rgba(13,20,34,.7); }
  `;
  const st = document.createElement("style");
  st.textContent = css;
  document.head.appendChild(st);
  document.documentElement.classList.add("rec", "mac-chrome");
  const app = document.getElementById("app");
  const L = document.createElement("div");
  L.id = "rec-layer";
  L.innerHTML = `<div class="rec-veil"></div>
    <svg id="rec-cursor" viewBox="0 0 24 24"><path d="M4 2.5 19.5 12l-6.8 1.6-3.4 6.4z" fill="#fff" stroke="#070B14" stroke-width="1.4" stroke-linejoin="round"/></svg>`;
  document.body.appendChild(L);
  const lights = document.createElement("div");
  lights.className = "rec-lights";
  lights.innerHTML = '<i style="background:#FF5F57"></i><i style="background:#FEBC2E"></i><i style="background:#28C840"></i>';
  document.querySelector(".sidebar").prepend(lights);
  document.querySelector(".sidebar").style.position = "relative";

  const VW = () => innerWidth, VH = () => innerHeight;
  let cam = { s: 1, tx: 0, ty: 0 };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const el = (q) => (typeof q === "string" ? document.querySelector(q) : q);
  /** prostokąt elementu w układzie #app bez transformacji */
  function base(q) {
    const r = el(q).getBoundingClientRect();
    return { x: (r.left - cam.tx) / cam.s, y: (r.top - cam.ty) / cam.s, w: r.width / cam.s, h: r.height / cam.s };
  }
  function screen(b, c = cam) { return { x: b.x * c.s + c.tx, y: b.y * c.s + c.ty, w: b.w * c.s, h: b.h * c.s }; }
  function apply(c, ms) {
    app.style.transitionDuration = (ms ?? 1250) + "ms";
    app.style.transform = `translate(${c.tx}px, ${c.ty}px) scale(${c.s})`;
    cam = c;
  }
  const D = {
    sleep,
    frame(on, ms) {
      if (on) {
        app.classList.add("framed");
        const s = 0.8;
        apply({ s, tx: (VW() * (1 - s)) / 2, ty: (VH() * (1 - s)) / 2 + 40 }, ms);
      } else {
        app.classList.remove("framed");
        apply({ s: 1, tx: 0, ty: 0 }, ms);
      }
    },
    /** zbliżenie na element (albo prostokąt) – element trafia na środek kadru */
    zoom(q, s = 1.5, ms = 1250, off = [0, 0]) {
      const b = typeof q === "object" && q.x !== undefined ? q : base(q);
      const cx = b.x + b.w / 2 + off[0], cy = b.y + b.h / 2 + off[1];
      let tx = VW() / 2 - cx * s, ty = VH() / 2 - cy * s;
      tx = Math.min(0, Math.max(VW() - VW() * s, tx));
      ty = Math.min(0, Math.max(VH() - VH() * s, ty));
      apply({ s, tx, ty }, ms);
    },
    reset(ms = 1100) { apply({ s: 1, tx: 0, ty: 0 }, ms); },
    cursor(q, opts = {}) {
      const c = document.getElementById("rec-cursor");
      c.style.opacity = 1;
      let x, y;
      if (Array.isArray(q)) [x, y] = q;
      else { const r = el(q).getBoundingClientRect(); x = r.left + r.width * (opts.fx ?? 0.5); y = r.top + r.height * (opts.fy ?? 0.5); }
      c.style.transform = `translate(${x - 4}px, ${y - 3}px)`;
      D._cx = x; D._cy = y;
      return [x, y];
    },
    hideCursor() { document.getElementById("rec-cursor").style.opacity = 0; },
    ripple() {
      const r = document.createElement("div");
      r.className = "rec-ripple";
      r.style.left = D._cx + "px"; r.style.top = D._cy + "px";
      L.appendChild(r);
      setTimeout(() => r.remove(), 700);
    },
    ring(q, pad = 8, id = "main") {
      let r = L.querySelector(`.rec-ring[data-id="${id}"]`);
      if (!r) { r = document.createElement("div"); r.className = "rec-ring"; r.dataset.id = id; L.appendChild(r); }
      const b = el(q).getBoundingClientRect();
      Object.assign(r.style, { left: b.left - pad + "px", top: b.top - pad + "px", width: b.width + 2 * pad + "px", height: b.height + 2 * pad + "px" });
      requestAnimationFrame(() => r.classList.add("on"));
    },
    unring(id) { L.querySelectorAll(id ? `.rec-ring[data-id="${id}"]` : ".rec-ring").forEach((r) => { r.classList.remove("on"); setTimeout(() => r.remove(), 500); }); },
    /** opis ze strzałką: side = kierunek, w którym stoi dymek względem celu */
    callout(q, title, text, side = "right", dist = 120, id = "c") {
      D.uncall(id, true);
      const b = el(q).getBoundingClientRect();
      const box = document.createElement("div");
      box.className = "rec-call";
      box.dataset.id = id;
      box.innerHTML = `<b>${title}</b>${text ? `<span>${text}</span>` : ""}`;
      L.appendChild(box);
      const bw = box.offsetWidth, bh = box.offsetHeight;
      const tx = b.left + b.width / 2, ty = b.top + b.height / 2;
      let x, y, ax, ay, ex, ey;
      if (side === "right") { x = b.right + dist; y = ty - bh / 2; ax = x; ay = y + bh / 2; ex = b.right + 6; ey = ty; }
      if (side === "left") { x = b.left - dist - bw; y = ty - bh / 2; ax = x + bw; ay = y + bh / 2; ex = b.left - 6; ey = ty; }
      if (side === "below") { x = tx - bw / 2; y = b.bottom + dist; ax = x + bw / 2; ay = y; ex = tx; ey = b.bottom + 6; }
      if (side === "above") { x = tx - bw / 2; y = b.top - dist - bh; ax = x + bw / 2; ay = y + bh; ex = tx; ey = b.top - 6; }
      x = Math.max(24, Math.min(VW() - bw - 24, x)); y = Math.max(24, Math.min(VH() - bh - 24, y));
      if (side === "right" || side === "left") ay = y + bh / 2; else ax = Math.max(x + 20, Math.min(x + bw - 20, ax));
      box.style.left = x + "px"; box.style.top = y + "px";
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("class", "rec-arrow"); svg.dataset.id = id;
      const mx = (ax + ex) / 2, my = (ay + ey) / 2;
      const horiz = side === "right" || side === "left";
      const c1 = horiz ? `${mx},${ay}` : `${ax},${my}`, c2 = horiz ? `${mx},${ey}` : `${ex},${my}`;
      const ang = Math.atan2(ey - (horiz ? ey : my), ex - (horiz ? mx : ex));
      const h = 13, a1 = ang + 2.6, a2 = ang - 2.6;
      svg.innerHTML = `<path d="M${ax},${ay} C${c1} ${c2} ${ex},${ey}"/><polygon class="head" points="${ex},${ey} ${ex + h * Math.cos(a1)},${ey + h * Math.sin(a1)} ${ex + h * Math.cos(a2)},${ey + h * Math.sin(a2)}"/>`;
      L.insertBefore(svg, box);
      const p = svg.querySelector("path"), len = p.getTotalLength();
      p.style.strokeDasharray = len; p.style.strokeDashoffset = len;
      p.style.transition = "stroke-dashoffset .6s ease .15s";
      const head = svg.querySelector(".head");
      head.style.opacity = 0; head.style.transition = "opacity .2s .7s";
      requestAnimationFrame(() => { box.classList.add("on"); p.style.strokeDashoffset = 0; head.style.opacity = 1; });
    },
    uncall(id, now = false) {
      L.querySelectorAll(id ? `[data-id="${id}"].rec-call, svg[data-id="${id}"]` : ".rec-call, .rec-arrow").forEach((n) => {
        if (now) return n.remove();
        n.style.transition = "opacity .35s"; n.style.opacity = 0; setTimeout(() => n.remove(), 400);
      });
    },
    clear() { D.uncall(); D.unring(); },
    chapter(n, text) {
      L.querySelectorAll(".rec-chapter").forEach((c) => c.remove());
      const c = document.createElement("div");
      c.className = "rec-chapter";
      c.innerHTML = `<span class="n">${n}</span><span class="t">${text}</span>`;
      L.appendChild(c);
      requestAnimationFrame(() => requestAnimationFrame(() => c.classList.add("on")));
    },
    unchapter() { L.querySelectorAll(".rec-chapter").forEach((c) => { c.classList.remove("on"); setTimeout(() => c.remove(), 700); }); },
    dim(v, ms = 900) { const e = L.querySelector(".rec-veil"); e.style.transition = `opacity ${ms}ms ease`; e.style.opacity = v; },
    async veil(fn) {
      L.querySelector(".rec-veil").style.transition = "opacity .28s ease";
      const v = L.querySelector(".rec-veil");
      v.style.opacity = 0.9;
      await sleep(300);
      if (fn) await fn();
      await sleep(120);
      v.style.opacity = 0;
    },
    title(on, variant) {
      let t = L.querySelector(".rec-title");
      if (!on) { if (t) { t.classList.remove("on"); setTimeout(() => t.remove(), 900); } return; }
      if (t) t.remove();
      t = document.createElement("div");
      t.className = "rec-title";
      t.innerHTML = `<div class="logo"><svg width="74" height="74" viewBox="0 0 44 44"><rect x="1" y="1" width="42" height="42" rx="12" fill="#D4FF3A"/><path d="M24.5 8 13 25h8l-2 11 12-18h-8.5z" fill="#070B14"/></svg><div class="name">EV Siting Lab <em>· Kraków</em></div></div>
        <div class="tag">${variant === "outro" ? "Decyzje inwestycyjne <b>oparte na danych</b>" : "Wielokryterialne rozmieszczenie <b>stacji ładowania EV</b>"}</div>
        ${variant === "outro" ? `<div class="pills"><span>MILP · front Pareto</span><span>Otwarte dane: GUS · OSM · ZTP</span><span>Aplikacja na macOS</span></div><div class="meta">github.com/FilipCepiga/owd-stacje-ladowania-krakow</div>` : ""}`;
      L.appendChild(t);
      requestAnimationFrame(() => requestAnimationFrame(() => t.classList.add("on")));
    },
  };
  window.D = D;
})();
