"""Nagrywa pokaz aplikacji okienkowej (app_desktop/ui) do klatek JPEG zsynchronizowanych z lektorem.

Interfejs działa w Chrome (Playwright) z mostem HTTP do prawdziwego backendu – identyczny HTML/JS jak w oknie
pywebview. Przebieg: próba generalna (rozgrzanie buforów obliczeń) → właściwe nagranie (CDP screencast).

    .venv/bin/python scripts/demo_video/record.py <katalog_audio> <katalog_wyjścia>
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
import threading
import time
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from desktop_ui_check import BRIDGE, UI, Handler  # noqa: E402

HERE = Path(__file__).resolve().parent
VIEW = {"width": 1600, "height": 900}
DPR = 1.2
LEAD = 0.45      # opóźnienie startu lektora względem początku sceny [s]
TAIL = 0.9       # oddech po końcu wypowiedzi [s]

SCENES = ["01_intro", "02_mapa", "03_karta", "04_parametry", "05_lab", "06_scen", "07_pareto", "08_dane", "09_outro"]
ESTIMATE = {"03_karta": 14.0, "07_pareto": 9.5, "09_outro": 7.5}


def durations(audio: Path) -> dict:
    out = {}
    for s in SCENES:
        f = audio / f"{s}.mp3"
        if f.exists():
            info = subprocess.run(["afinfo", str(f)], capture_output=True, text=True).stdout
            out[s] = float(re.search(r"estimated duration: ([\d.]+)", info).group(1))
        else:
            out[s] = ESTIMATE[s]
    return out


class Rec:
    def __init__(self, page, record: bool, frames: Path | None):
        self.page, self.record, self.frames = page, record, frames
        self.t0 = 0.0
        self.marks = []

    # ------------------------------------------------------------------ pomocnicze
    def J(self, code: str, arg=None):
        return self.page.evaluate(code, arg) if arg is not None else self.page.evaluate(code)

    def at(self, t: float):
        dt = self.t0 + t - time.time()
        if dt > 0:
            self.page.wait_for_timeout(dt * 1000)

    def start(self, name: str, dur: float) -> float:
        self.t0 = time.time()
        self.marks.append({"scene": name, "t": self.t0, "audio_at": self.t0 + LEAD})
        return dur + LEAD

    def click(self, sel: str, move=0.75, **kw):
        self.J(f"D.cursor({json.dumps(sel)}, {json.dumps(kw)})")
        self.page.wait_for_timeout(move * 1000)
        self.J("D.ripple()")
        self.page.locator(sel).first.click()

    def veil_tab(self, view: str, wait_sel: str | None = None):
        self.J("(v) => D.veil(async () => { document.querySelector(`.tab[data-view='${v}']`).click(); })", view)
        if wait_sel:
            self.page.wait_for_selector(wait_sel, timeout=60000)
        self.page.wait_for_timeout(500)

    def scroll_center(self, sel: str):
        self.J(f"document.querySelector({json.dumps(sel)}).scrollIntoView({{behavior: 'smooth', block: 'center'}})")

    # ------------------------------------------------------------------ sceny
    def s_intro(self, d):
        T = self.start("01_intro", d)
        self.J("D.frame(true, 0); D.dim(.84, 0); D.title(true, 'intro')")
        self.at(LEAD + 9.2)
        self.J("D.title(false); D.dim(0, 1400)")
        self.at(LEAD + 10.4)
        self.J("D.frame(false, 1800)")
        self.at(T + TAIL)

    def s_mapa(self, d):
        T = self.start("02_mapa", d)
        self.J("D.chapter('01', 'Mapa i rekomendacja'); D.zoom('.map-wrap', 1.32)")
        self.at(LEAD + 6.6)
        self.J("D.ring('#legend .lg:nth-child(6)', 5); D.callout('#legend .lg:nth-child(6)', 'Zasięg istniejących stacji', 'komórki 250 m w zasięgu dojazdu po drogach', 'right', 110)")
        self.at(LEAD + 9.7)
        kpi = self.J("document.querySelector('.kpi .kpi-value').innerText")
        self.J("D.unring(); D.uncall()")
        self.J("(k) => D.callout(document.querySelectorAll('.marker')[1], 'Nowo objęci mieszkańcy', '+' + k + ' osób w zasięgu dzięki planowi', 'left', 140)", kpi)
        self.at(LEAD + 13.4)
        self.J("D.clear(); D.zoom('#kpis', 1.22, 1100, [0, 120])")
        for t, i in ((16.0, 1), (17.6, 2), (18.85, 3), (20.25, 4), (20.9, 5)):
            self.at(LEAD + t)
            self.J(f"D.ring('.kpi:nth-child({i})', 6)")
        self.at(LEAD + 22.6)
        self.J("D.unring(); D.reset()")
        self.at(T + TAIL)

    def s_karta(self, d):
        T = self.start("03_karta", d)
        self.J("D.chapter('02', 'Karta parkingu')")
        self.click(".plan-item", 0.9)
        self.page.wait_for_selector("#card-excl", timeout=10000)
        self.page.wait_for_timeout(300)
        self.J("D.zoom('#card-section', 1.4, 1200, [0, -40])")
        self.at(LEAD + 2.8)
        self.J("D.ring('#card .gain', 6); D.callout('#card .gain', 'Potencjalny przyrost zasięgu', 'gdyby była to jedyna nowa stacja', 'left', 110)")
        self.at(LEAD + 0.52 * d)
        self.J("D.clear()")
        self.click("#card-excl", 0.8)
        self.page.wait_for_timeout(900)
        self.J("D.hideCursor(); D.reset(1000)")
        self.page.wait_for_timeout(1100)
        delta = self.J("(document.querySelector('.kpi.hero .kpi-delta')||{}).innerText || ''")
        self.J("(t) => { D.ring('.kpi.hero', 6); D.callout('.kpi.hero', 'Plan przeliczony natychmiast', t ? t + ' względem poprzedniego wariantu' : 'wynik względem poprzedniego wariantu', 'below', 70); }", delta)
        self.at(T + TAIL - 0.9)
        self.J("D.clear()")
        self.page.locator("#card-excl").click()      # przywrócenie (poza kadrem zbliżenia, bez komentarza)
        self.at(T + TAIL)

    def s_parametry(self, d):
        T = self.start("04_parametry", d)
        self.J("D.chapter('03', 'Parametry na żywo'); D.zoom('#P', 1.45)")
        self.at(LEAD + 2.3)
        self.J("D.cursor('#P', {fx: 2/9})")
        self.at(LEAD + 2.9)
        self.J("D.ripple()")
        self.page.locator("#P").focus()
        self.page.keyboard.press("ArrowRight")
        self.J("D.cursor('#P', {fx: 3/9})")
        self.at(LEAD + 4.0)
        self.J("D.hideCursor(); D.reset(1000)")
        self.at(LEAD + 5.3)
        delta = self.J("(document.querySelector('.kpi.hero .kpi-delta')||{}).innerText || ''")
        self.J("(t) => { D.ring('.kpi.hero', 6); D.callout('.kpi.hero', 'Zysk: ' + t, 'czwarta inwestycja względem trzech', 'below', 70); }", delta)
        self.at(LEAD + 8.6)
        self.J("D.clear()")
        self.click('#scen-list .opt[data-s="S3_tylko_udokumentowane"]', 0.6)
        self.J("D.ring('#scen-list .opt[data-s=\"S3_tylko_udokumentowane\"]', 4)")
        self.at(LEAD + 10.6)
        self.J("D.unring()")
        self.click('#method-list .opt[data-m="Suma ważona (MILP)"]', 0.6)
        self.J("D.ring('#weights-box', 6)")
        self.at(LEAD + 14.9)
        self.J("D.unring()")
        self.click('#method-list .opt[data-m="zachłanny"]', 0.6)
        self.J("D.ring('#method-list .opt[data-m=\"zachłanny\"]', 4)")
        self.at(T + TAIL - 0.4)
        self.J("D.unring(); D.hideCursor()")
        self.at(T + TAIL)

    def s_lab(self, d):
        T = self.start("05_lab", d)
        self.veil_tab("lab", "#lab-methods table")
        self.J("D.chapter('04', 'Laboratorium')")
        self.page.wait_for_selector("#sweep-charts svg", timeout=60000)
        self.J("D.zoom('#lab-methods', 1.28, 1200, [0, 40])")
        self.at(LEAD + 3.5)
        same = self.J("""(() => { const r = [...document.querySelectorAll('#lab-methods tbody tr')];
            const v = r.map(x => x.children[2].innerText); return r.length && v.every(x => x === v[0]); })()""")
        txt = "ten sam wynik co MILP – optimum potwierdzone" if same else "punkt odniesienia dla wszystkich metod"
        self.J("(t) => { D.ring('#lab-methods tbody tr:last-child', 2); D.callout('#lab-methods tbody tr:last-child', 'Pełna enumeracja', t, 'below', 60); }", txt)
        self.at(LEAD + 6.0)
        self.J("D.clear(); D.reset(900)")
        self.scroll_center("#sweep-charts")
        self.at(LEAD + 7.4)
        self.J("D.ring('#sweep-charts', 8); D.callout('#sweep-charts', 'Analiza wrażliwości', 'wynik dla P = 1…10 – pozostałe parametry bez zmian', 'above', 50)")
        self.at(LEAD + 10.4)
        self.J("D.clear()")
        self.scroll_center("#hist-table")
        self.at(LEAD + 11.4)
        self.J("D.ring('.hist-grid', 8); D.callout('#hist-table', 'Historia przebiegów', 'każdy wariant można przywrócić', 'above', 40)")
        self.J("D.cursor('#hist-table [data-nr=\"1\"]')")
        self.at(T + TAIL - 0.6)
        self.J("D.clear(); D.ripple()")
        self.page.locator('#hist-table [data-nr="1"]').click()
        self.at(T + TAIL)

    def s_scen(self, d):
        T = self.start("06_scen", d)
        self.J("D.hideCursor()")
        self.veil_tab("scen", "#scen-table table")
        self.J("D.chapter('05', 'Scenariusze energetyczne'); D.zoom('#scen-table', 1.2, 1200, [0, 30])")
        self.at(LEAD + 3.8)
        self.J("D.ring('#scen-table tbody tr:nth-child(1)', 2, 'a')")
        self.at(LEAD + 7.8)
        info = self.J("""(() => { const r = document.querySelectorAll('#scen-table tbody tr');
            const c = (i, j) => r[i].children[j].innerText; return [c(0, 2), c(3, 2), c(3, 6)]; })()""")
        self.J("(i) => { D.unring('a'); D.ring('#scen-table tbody tr:nth-child(4)', 2); D.callout('#scen-table tbody tr:nth-child(4)', 'Tylko udokumentowana infrastruktura', i[1] + ' nowo objętych zamiast ' + i[0] + ' · lokalizacje klasy C: ' + i[2], 'below', 70); }", info)
        self.at(T + TAIL - 1.3)
        self.J("D.clear(); D.reset(900)")
        self.scroll_center("#scen-districts")
        self.at(T + TAIL)

    def s_pareto(self, d):
        T = self.start("07_pareto", d)
        self.veil_tab("pareto", "#pareto-table table")
        self.J("D.chapter('06', 'Front Pareto'); D.zoom('#pareto-chart svg', 1.35, 1200, [0, 30])")
        self.at(LEAD + 2.0)
        self.J("D.callout('#pareto-chart svg', 'Każdy punkt to plan niezdominowany', 'zasięg × równość dzielnic × nakład', 'below', 30)")
        self.at(LEAD + 0.62 * d)
        idx = self.J("""(() => { const r = [...document.querySelectorAll('#pareto-table tbody tr')];
            const p = r.map((x, i) => ({ i, cov: +x.children[1].innerText.replace(/\\s/g, ''), z: parseFloat(x.children[2].innerText.replace(',', '.')) }));
            const zmax = Math.max(...p.map(x => x.z)); return p.filter(x => x.z === zmax).sort((a, b) => b.cov - a.cov)[0].i + 1; })()""")
        self.J("D.uncall(); D.reset(800)")
        self.page.wait_for_timeout(850)
        self.click(f"#pareto-table tbody tr:nth-child({idx})", 0.7)
        self.page.wait_for_selector("#front-banner:not([hidden])", timeout=20000)
        self.page.wait_for_timeout(700)
        txt = self.J("document.querySelector('#kpis .kpi:nth-child(3) .kpi-value').innerText + ' w najsłabszej dzielnicy · ' + document.querySelector('#kpis .kpi:nth-child(4) .kpi-value').innerText")
        self.J("(t) => { D.hideCursor(); D.ring('#front-banner', 4); D.callout('#kpis .kpi:nth-child(3)', 'Wybrany kompromis na mapie', t, 'below', 300); }", txt)
        self.at(T + TAIL)
        self.J("D.clear()")

    def s_dane(self, d):
        T = self.start("08_dane", d)
        self.veil_tab("data", "#data-page .stats")
        self.J("D.chapter('07', 'Dane i eksport'); D.zoom('#data-page .stats', 1.3, 1200, [0, 60])")
        self.at(LEAD + 1.6)
        self.J("D.ring('#data-page .stats', 8); D.callout('#data-page .stats', 'Skala danych', 'GUS NSP 2021 · OpenStreetMap · dokumentacja BIP', 'below', 60)")
        self.at(LEAD + 5.0)
        self.J("D.clear(); D.reset(900)")
        self.page.wait_for_timeout(950)
        self.J("D.ring('#data-page .card-block:nth-child(2)', 6); D.callout('#data-page .card-block:nth-child(2) .notes', 'Ograniczenia opisane wprost', 'brak danych nie jest traktowany jako zerowa moc', 'below', 30)")
        self.at(LEAD + 7.2)
        self.J("D.clear()")
        self.veil_tab("export", "#export-table table")
        self.J("D.zoom(document.querySelector('.export-btns').closest('.card-block'), 1.18, 1100, [0, 0])")
        self.page.wait_for_timeout(1200)
        self.J("D.cursor('[data-export=\"sites_csv\"]'); D.ring('.export-btns', 8); D.callout('.export-btns button:last-child', 'CSV · GeoJSON', 'gotowe do użycia w systemach GIS', 'right', 90)")
        self.at(T + TAIL)
        self.J("D.clear(); D.hideCursor()")

    def s_outro(self, d):
        T = self.start("09_outro", d)
        self.J("D.unchapter()")
        self.J("D.reset(0)")
        self.veil_tab("map")
        self.J("document.querySelector('#front-banner-clear')?.click()")
        self.page.wait_for_timeout(700)
        self.J("D.frame(true, 1600)")
        self.at(LEAD + 1.2)
        self.J("D.dim(.84, 1000); D.title(true, 'outro')")
        self.at(T + TAIL + 1.6)


def run(audio: Path, out: Path) -> None:
    from playwright.sync_api import sync_playwright

    durs = durations(audio)
    print("czasy lektora:", {k: round(v, 2) for k, v in durs.items()})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(UI)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/index.html"
    director = (HERE / "director.js").read_text(encoding="utf-8")

    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True, args=["--force-color-profile=srgb"])
        for take in ("próba", "nagranie"):
            ctx = b.new_context(viewport=VIEW, device_scale_factor=DPR)
            page = ctx.new_page()
            page.add_init_script(BRIDGE)
            page.add_init_script("localStorage.setItem('theme', 'dark')")
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.wait_for_selector(".loader.done", timeout=90000)
            page.wait_for_timeout(2500)          # kafelki podkładu
            page.add_script_tag(content=director)
            page.wait_for_timeout(300)
            frames, cdp = [], None
            if take == "nagranie":
                out.mkdir(parents=True, exist_ok=True)
                for f in out.glob("f_*.jpg"):
                    f.unlink()
                cdp = ctx.new_cdp_session(page)

                def on_frame(ev, cdp=cdp):
                    n = len(frames)
                    fn = out / f"f_{n:06d}.jpg"
                    fn.write_bytes(base64.b64decode(ev["data"]))
                    frames.append({"file": fn.name, "t": ev["metadata"]["timestamp"]})
                    cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})

                cdp.on("Page.screencastFrame", on_frame)
                cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})
                page.wait_for_timeout(500)
            r = Rec(page, take == "nagranie", out)
            t_start = time.time()
            for name in SCENES:
                getattr(r, "s_" + name.split("_", 1)[1])(durs[name])
            t_end = time.time()
            if cdp:
                page.wait_for_timeout(300)
                cdp.send("Page.stopScreencast")
                (out / "timeline.json").write_text(json.dumps({"frames": frames, "marks": r.marks, "start": t_start, "end": t_end,
                                                               "durations": durs, "lead": LEAD}, indent=1))
            print(f"{take}: {t_end - t_start:.1f} s, klatek: {len(frames)}, błędy JS: {errors[:3]}")
            ctx.close()
        b.close()
    srv.shutdown()


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
