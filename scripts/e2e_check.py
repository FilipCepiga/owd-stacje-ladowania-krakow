"""Test end-to-end działającej aplikacji (Playwright + Chrome): zrzuty ekranu, wybór parkingu,
zmiana scenariusza, front Pareto i eksport. Uruchom najpierw: streamlit run app/streamlit_app.py --server.port 8517
Użycie: python scripts/e2e_check.py [--video] [--url http://localhost:8517]
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/screenshots"


def wait_idle(pg, extra=1.5):
    time.sleep(0.8)
    for _ in range(120):
        if pg.locator("[data-testid='stStatusWidget']").count() == 0:
            break
        time.sleep(0.5)
    time.sleep(extra)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8517")
    ap.add_argument("--video", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    log = {"kroki": [], "wyjatki": []}
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        ctx_kw = dict(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        if a.video:
            ctx_kw["record_video_dir"] = str(OUT / "video")
            ctx_kw["record_video_size"] = {"width": 1440, "height": 900}
        ctx = b.new_context(**ctx_kw)
        pg = ctx.new_page()
        pg.goto(a.url)
        pg.wait_for_selector("text=Mapa i rekomendacja", timeout=120000)
        wait_idle(pg, 6)
        pg.screenshot(path=OUT / "01_mapa_rekomendacja.png")
        log["kroki"].append("mapa: OK")

        # kliknięcie punktu na mapie (kanwa deck.gl) – próba trafienia w rekomendowaną lokalizację
        card_before = pg.locator(".card h4").first.inner_text()
        canvas = pg.locator("[data-testid='stDeckGlJsonChart'] canvas").first
        box = canvas.bounding_box()
        hit = None
        if box:
            for fx in [i / 24 for i in range(2, 23)]:
                for fy in [j / 16 for j in range(2, 15)]:
                    x, y = box["x"] + box["width"] * fx, box["y"] + min(box["height"], 400) * fy
                    pg.mouse.move(x, y)
                    time.sleep(0.05)
                    tip = pg.locator(".deck-tooltip")
                    if tip.count() and tip.first.is_visible() and "Kandydat" in tip.first.inner_text():
                        hit = (x, y)
                        break
                if hit:
                    break
        if hit:
            pg.mouse.click(*hit)
            wait_idle(pg, 4)
            card_after = pg.locator(".card h4").first.inner_text()
            log["kroki"].append(f"klik na mapie: karta '{card_before}' -> '{card_after}'")
        else:
            log["kroki"].append("klik na mapie: nie znaleziono kandydata pod kursorem w przeszukanej siatce")

        # wybór parkingu w karcie (selectbox) -> karta P+R Czerwone Maki
        pg.locator("[data-testid='stSelectbox']").filter(has_text="Karta parkingu").locator("input").click()
        pg.keyboard.type("Czerwone Maki")
        pg.keyboard.press("Enter")
        wait_idle(pg, 3)
        main_area = pg.locator("section.main, [data-testid='stMain']").first
        pg.mouse.wheel(0, 500)
        time.sleep(1)
        pg.screenshot(path=OUT / "02_karta_parkingu.png")
        assert pg.locator("text=Klasa screeningu").count() > 0
        log["kroki"].append("karta parkingu: OK")
        pg.mouse.wheel(0, -2000)

        # zmiana scenariusza energetycznego S1 -> S3
        before = pg.locator(".kpi .v").first.inner_text()
        sb = pg.locator("[data-testid='stSidebar'] [data-testid='stSelectbox']").filter(has_text="Scenariusz energetyczny")
        sb.locator("input").click()
        pg.keyboard.type("S3")
        pg.keyboard.press("Enter")
        wait_idle(pg, 5)
        after = pg.locator(".kpi .v").first.inner_text()
        pg.screenshot(path=OUT / "03_scenariusz_S3.png")
        log["kroki"].append(f"zmiana scenariusza S1->S3: nowo objęci {before} -> {after}")

        # porównanie planów
        pg.get_by_role("tab", name="Porównanie planów").click()
        wait_idle(pg, 4)
        pg.screenshot(path=OUT / "04_porownanie.png")
        log["kroki"].append("porównanie: OK")

        # front Pareto + wybór rozwiązania
        pg.get_by_role("tab", name="Front Pareto").click()
        wait_idle(pg, 6)
        pg.screenshot(path=OUT / "05_front_pareto.png")
        pg.locator("[data-testid='stSelectbox']").filter(has_text="Rozwiązanie do pokazania").locator("input").click()
        pg.keyboard.type("nr 3:")
        pg.keyboard.press("Enter")
        wait_idle(pg, 2)
        pg.get_by_role("button", name="Pokaż wybrane rozwiązanie na mapie").click()
        wait_idle(pg, 5)
        pg.get_by_role("tab", name="Mapa i rekomendacja").click()
        wait_idle(pg, 4)
        assert pg.locator("text=Pokazywane jest rozwiązanie nr 3").count() > 0
        pg.screenshot(path=OUT / "06_mapa_z_frontu.png")
        log["kroki"].append("front -> mapa: OK (rozwiązanie nr 3)")

        # metodologia
        pg.get_by_role("tab", name="Dane i metodologia").click()
        wait_idle(pg, 3)
        pg.screenshot(path=OUT / "07_metodologia.png")

        # eksport
        pg.get_by_role("tab", name="Eksport").click()
        wait_idle(pg, 3)
        pg.screenshot(path=OUT / "08_eksport.png")
        for name in ("Lokalizacje (CSV)", "Lokalizacje (GeoJSON)"):
            with pg.expect_download() as d:
                pg.get_by_role("button", name=name).click()
            dl = d.value
            target = OUT / dl.suggested_filename
            dl.save_as(target)
            log["kroki"].append(f"eksport {name}: {target.name} ({target.stat().st_size} B)")
        gj = json.loads(next(OUT.glob("lokalizacje_*.geojson")).read_text(encoding="utf-8"))
        assert gj["type"] == "FeatureCollection" and gj["metadata"]["zbior_danych"]
        log["kroki"].append(f"GeoJSON: {len(gj['features'])} obiektów, zbiór: {gj['metadata']['zbior_danych']}")

        # podkład wyłączony (widok danych bez podkładu)
        pg.get_by_role("tab", name="Mapa i rekomendacja").click()
        wait_idle(pg, 2)
        pg.get_by_role("switch", name="Podkład mapowy").click(force=True)
        wait_idle(pg, 3)
        pg.screenshot(path=OUT / "09_bez_podkladu.png")
        log["kroki"].append("mapa bez podkładu: OK")

        # laboratorium: porównanie metod, wrażliwość, historia
        pg.get_by_role("tab", name="Laboratorium").click()
        wait_idle(pg, 6)
        assert pg.locator("text=Porównanie metod dla bieżących parametrów").count() > 0
        assert pg.locator("text=Wrażliwość na żywo").count() > 0
        pg.screenshot(path=OUT / "11_laboratorium.png", full_page=True)
        log["kroki"].append("laboratorium: porównanie metod + wrażliwość: OK")

        # metoda sumy ważonej i zmiana P suwakiem – wskaźnik zmiany względem poprzedniego przebiegu
        pg.locator("[data-testid='stSidebar']").get_by_text("Suma ważona (MILP)").click()
        wait_idle(pg, 5)
        assert pg.locator("text=Waga: nowe pokrycie").count() > 0
        v0 = pg.locator(".kpi .v").first.inner_text()
        thumb = pg.locator("[data-testid='stSidebar'] [data-testid='stSlider']").filter(
            has_text="Liczba nowych inwestycji").locator("input")
        thumb.focus()
        pg.keyboard.press("ArrowRight")
        pg.keyboard.press("ArrowRight")
        wait_idle(pg, 6)
        v1 = pg.locator(".kpi .v").first.inner_text()
        change = pg.locator(".kpi .c").first.inner_text()
        assert "vs poprzedni" in change or "bez zmian" in change
        log["kroki"].append(f"suma ważona, P 3->5: nowo objęci {v0} -> {v1} ({change})")

        # przywrócenie pierwszego przebiegu z historii
        hp = pg.locator("[data-testid='stSelectbox']").filter(has_text="Przebieg")
        hp.locator("input").click()
        pg.keyboard.type("nr 1:")
        pg.keyboard.press("Enter")
        wait_idle(pg, 2)
        pg.get_by_role("button", name="Przywróć ustawienia tego przebiegu").click()
        wait_idle(pg, 6)
        restored = pg.locator(".kpi .v").first.inner_text()
        pg.screenshot(path=OUT / "12_historia_przywrocona.png", full_page=True)
        log["kroki"].append(f"historia: przywrócono przebieg nr 1, nowo objęci {restored}")

        # wymuszenie lokalizacji z karty parkingu
        pg.get_by_role("tab", name="Mapa i rekomendacja").click()
        wait_idle(pg, 3)
        pg.get_by_role("button", name="Wymuś").first.click()
        wait_idle(pg, 5)
        assert pg.get_by_role("button", name="Cofnij wymuszenie").count() > 0
        forced = pg.locator(".kpi .v").first.inner_text()
        pg.screenshot(path=OUT / "13_wymuszenie.png")
        log["kroki"].append(f"wymuszenie z karty parkingu: nowo objęci {restored} -> {forced}")
        pg.get_by_role("button", name="Cofnij wymuszenie").first.click()
        wait_idle(pg, 4)

        # tryb DEMO
        pg.get_by_text("DEMO – dane syntetyczne").first.click()
        wait_idle(pg, 6)
        pg.screenshot(path=OUT / "10_demo.png")
        assert pg.locator("text=Tryb DEMO").count() > 0
        log["kroki"].append("DEMO: baner widoczny")
        log["wyjatki"] = pg.locator("[data-testid='stException']").all_inner_texts()
        ctx.close()
        b.close()
    (OUT / "e2e_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(log, ensure_ascii=False, indent=2))
    if log["wyjatki"]:
        raise SystemExit("Wyjątki w aplikacji")


if __name__ == "__main__":
    main()
