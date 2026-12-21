"""Test interfejsu aplikacji okienkowej (app_desktop) w Chrome przez Playwright.

Interfejs HTML z ``app_desktop/ui`` jest serwowany lokalnie, a ``window.pywebview.api`` zastępuje most HTTP
do prawdziwego ``app_desktop/backend.Api`` – te same obliczenia co w oknie pywebview, bez otwierania okna.

    .venv/bin/python scripts/desktop_ui_check.py [katalog_zrzutów]
"""
from __future__ import annotations

import json
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "app_desktop" / "ui"
sys.path.insert(0, str(ROOT / "app_desktop"))

from backend import Api  # noqa: E402

API = Api()
BRIDGE = """
window.pywebview = { api: new Proxy({}, { get: (_, name) => (...args) =>
  fetch('/api/' + name, { method: 'POST', body: JSON.stringify(args) }).then(r => r.json()) }) };
window.addEventListener('DOMContentLoaded', () => setTimeout(() => window.dispatchEvent(new Event('pywebviewready')), 50));
"""


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):  # cisza w konsoli
        pass

    def do_POST(self):
        name = self.path.rsplit("/", 1)[-1]
        args = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"[]")
        if name.startswith("_") or name == "export":
            res = {"ok": False, "message": "pominięte w teście"}
        else:
            res = getattr(API, name)(*args)
        body = json.dumps(res, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main(out: Path) -> int:
    from playwright.sync_api import sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(UI)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/index.html"
    errors, log = [], []

    def kpi(page) -> str:
        return page.locator(".kpi").first.locator(".kpi-value").inner_text()

    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page(viewport={"width": 1480, "height": 940}, device_scale_factor=2)
        page.add_init_script(BRIDGE)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: m.type == "error" and "tile" not in m.text.lower() and errors.append(f"console: {m.text}"))

        def step(name, fn):
            try:
                fn()
                log.append((name, "OK"))
            except Exception as e:  # noqa: BLE001
                log.append((name, f"BŁĄD: {e}"))

        page.goto(url)
        step("start i pierwsze rozwiązanie", lambda: page.wait_for_selector(".loader.done", timeout=60000))
        page.wait_for_timeout(2500)
        log.append(("KPI nowo objęci", kpi(page)))
        page.screenshot(path=str(out / "d01_mapa.png"))

        def plan_card():
            page.locator(".plan-item").first.click()
            page.wait_for_selector("#card-force", timeout=10000)
            page.wait_for_timeout(900)
        step("karta parkingu z planu", plan_card)
        page.screenshot(path=str(out / "d02_karta.png"))

        def slider_p():
            before = kpi(page)
            page.locator("#P").focus()
            page.keyboard.press("ArrowRight")
            page.wait_for_function(f"document.querySelector('.kpi .kpi-value').innerText !== {json.dumps(before)}", timeout=15000)
        step("suwak P przelicza wynik", slider_p)
        log.append(("KPI po P+1", kpi(page)))

        def method_weighted():
            page.locator('#method-list .opt[data-m="Suma ważona (MILP)"]').click()
            page.wait_for_selector("#weights-box:not([hidden])", timeout=5000)
            page.wait_for_timeout(800)
        step("metoda: suma ważona", method_weighted)

        def scen_s3():
            page.locator('#scen-list .opt[data-s="S3_tylko_udokumentowane"]').click()
            page.wait_for_timeout(1200)
        step("scenariusz S3", scen_s3)
        page.screenshot(path=str(out / "d03_s3_suma_wazona.png"))

        def lab():
            page.locator('.tab[data-view="lab"]').click()
            page.wait_for_selector("#lab-methods table", timeout=30000)
            page.wait_for_selector("#sweep-charts svg", timeout=60000)
            page.wait_for_timeout(600)
        step("Laboratorium", lab)
        page.screenshot(path=str(out / "d04_laboratorium.png"))

        def hist_restore():
            page.locator("#hist-table [data-nr]").last.click()
            page.wait_for_timeout(1500)
        step("historia: przywróć przebieg", hist_restore)
        page.locator("#view-lab").evaluate("e => e.scrollTo(0, e.scrollHeight)")
        page.wait_for_timeout(500)
        page.screenshot(path=str(out / "d05_historia.png"))

        def scen():
            page.locator('.tab[data-view="scen"]').click()
            page.wait_for_selector("#scen-table table", timeout=30000)
            page.wait_for_timeout(600)
        step("Scenariusze", scen)
        page.screenshot(path=str(out / "d06_scenariusze.png"))

        def pareto():
            page.locator('.tab[data-view="pareto"]').click()
            page.wait_for_selector("#pareto-table table", timeout=120000)
            page.wait_for_timeout(600)
        step("Front Pareto", pareto)
        page.screenshot(path=str(out / "d07_pareto.png"))

        def pareto_pick():
            page.locator("#pareto-table tbody tr").last.click()
            page.wait_for_selector("#front-banner:not([hidden])", timeout=20000)
            page.wait_for_timeout(1500)
        step("punkt frontu na mapie", pareto_pick)
        page.screenshot(path=str(out / "d08_mapa_z_frontu.png"))

        def data():
            page.locator('.tab[data-view="data"]').click()
            page.wait_for_selector("#data-page .stats", timeout=30000)
            page.wait_for_timeout(400)
        step("Dane", data)
        page.screenshot(path=str(out / "d09_dane.png"))

        def export():
            page.locator('.tab[data-view="export"]').click()
            page.wait_for_selector("#export-table table", timeout=30000)
        step("Eksport (podgląd)", export)
        page.screenshot(path=str(out / "d10_eksport.png"))

        def force_light():
            page.locator('.tab[data-view="map"]').click()
            page.locator("#front-banner-clear").click()
            page.wait_for_timeout(800)
            page.locator("#theme-btn").click()
            page.wait_for_timeout(800)
            page.locator(".plan-item").first.click()
            page.wait_for_selector("#card-excl", timeout=10000)
            page.locator("#card-excl").click()
            page.wait_for_timeout(2500)
        step("jasny motyw + wykluczenie z karty", force_light)
        page.screenshot(path=str(out / "d11_jasny_wykluczenie.png"))

        def demo():
            page.locator('#ds-seg button[data-ds="demo"]').click()
            page.wait_for_timeout(3000)
        step("zbiór DEMO", demo)
        page.screenshot(path=str(out / "d12_demo.png"))
        b.close()
    srv.shutdown()

    for name, res in log:
        print(f"{name:40s} {res}")
    for e in errors:
        print(e)
    bad = errors or any(str(r).startswith("BŁĄD") for _, r in log)
    print("WYNIK:", "BŁĘDY" if bad else "wszystko OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "reports" / "screenshots" / "desktop"))
