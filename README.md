# Stacje ładowania EV w Krakowie – wielokryterialne wspomaganie decyzji

Projekt na laboratorium „Optymalizacja Wielokryterialna” (AGH).

Narzędzie wskazuje lokalizacje nowych publicznych stacji AC (bazowo 2×11 kW) na parkingach w Krakowie. Bierze pod uwagę trzy kryteria:

- liczbę **nowo objętych mieszkańców**, liczoną po sieci drogowej (zasięg 1 / 1,5 / 2 km);
- **udział mieszkańców w zasięgu w najsłabszej dzielnicy**;
- **nakład** w jawnej skali punktowej.

Dodatkowo każda lokalizacja przechodzi kwalifikacyjny **screening przyłączeniowy** (klasy A/B/C).

Model to MCLP zapisany jako MILP (PuLP + HiGHS). Front niezdominowany powstaje metodą ε-ograniczeń. Dla porównania liczone są też: MILP jednocelowy, heurystyka zachłanna i pełna enumeracja. Interfejs graficzny działa w Streamlit, a mapa w pydeck.

> Repozytorium zawiera dwa zbiory: **REAL** (dane rzeczywiste) i **DEMO** (dane syntetyczne do pokazu działania). Pliki wynikowe, wykresy i GUI zawsze podają, z którego zbioru pochodzą. Wyniki DEMO nie opisują Krakowa.

## Instalacja

Wymagany jest Python ≥ 3.10 (testowano na 3.11.5, macOS).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"            # albo: pip install -r requirements.txt && pip install -e . --no-deps
playwright install chromium        # tylko dla testu e2e GUI (opcjonalnie)
```

Solver HiGHS instaluje się razem z pakietem `highspy`. Jeśli go zabraknie, PuLP użyje CBC.

## Dane

Pełny opis źródeł jest w [data/data_registry.csv](data/data_registry.csv), a instrukcje pobierania w [data/raw/README.md](data/raw/README.md). Dane surowe leżą w `data/raw`, przetworzone w `data/processed/<zbiór>`. Duże pliki (PBF, archiwum GUS) nie trafiają do repozytorium.

| źródło | stan w tym repozytorium |
|---|---|
| GUS NSP 2021, siatka 250 m | pobrane; wycinek dla Krakowa |
| OSM Geofabrik `malopolskie-261206.osm.pbf` | pobrane; MD5 zweryfikowane |
| ZTP – warstwa P+R | pobrane (10 parkingów) |
| BIP Kraków zid=592987 (OPZ) | pobrane; urządzenia przepisane do CSV |
| MSIP – dzielnice (zbiór 1483) | pobrane |
| **EIPA** | **nie pozyskano** – wymaga konta; importer gotowy (`import-eipa`) |
| **GESUT** | **niedostępny** (HTTP 522 przy próbie 2026-12-07) |
| TAURON Dystrybucja | wyłącznie kontekst; mocy w kW nie wyznaczamy |

## Uruchomienie

```bash
# dane rzeczywiste
ev-krakow preprocess                       # potok GIS -> data/processed/real (+ manifest.json)
ev-krakow info                             # stan przetworzonych danych
ev-krakow solve --threshold 1500 --scenario S1_naklad --P 5          # jedna rekomendacja
ev-krakow solve --threshold 1500 --scenario S3_tylko_udokumentowane --P 3 --budget 40 --method greedy
ev-krakow experiments                      # siatka + front ε + CSV/JSON + wykresy (ok. 10 s)

# dane DEMO (syntetyczne)
ev-krakow demo
ev-krakow experiments --config demo

# EIPA, po ręcznym pobraniu plików JSON
ev-krakow import-eipa ~/Pobrane/eipa --copy && ev-krakow preprocess

# karty parkingów (screening)
ev-krakow cards-template --out data/raw/manual/karty_parkingow_szablon.csv

# GUI – każda zmiana parametru od razu przelicza model; pasek wyników pokazuje zmianę vs poprzedni przebieg.
#   Panel boczny: próg R (0,5–2 km co 100 m), P, limit nakładu, scenariusz (także własny), metoda
#   (MILP leksykograficzny / jednocelowy / suma ważona z wagami / zachłanny), ε – minimalny udział dzielnicy,
#   skala nakładu, wymuszenie i wykluczenie lokalizacji (również przyciskami w karcie parkingu).
#   Zakładka „Laboratorium”: porównanie metod, wrażliwość na żywo, historia przebiegów z przywracaniem.
streamlit run app/streamlit_app.py

# testy
pytest                                     # testy jednostkowe i integracyjne
python scripts/e2e_check.py --url http://localhost:8501 [--video]   # e2e GUI (wymaga działającej aplikacji)

# raport i prezentacja
python reports/make_tables.py              # tabele LaTeX z eksportów
tectonic reports/tex/raport.tex
tectonic reports/slides/prezentacja.tex
```

Zamiast `ev-krakow` można użyć `python -m ev_krakow`.

## Wyniki

- `reports/exports/{real,demo}/`:
  - `wyniki_siatka.csv`, `pokrycie_dzielnic.csv`, `porownanie_energetyczne.csv`, `czestotliwosc_wyboru.csv`;
  - `front_pareto.csv`, `front_wszystkie_przebiegi.csv`, `weryfikacja_enumeracja.csv`, `przypadki_brzegowe.csv`;
  - `podsumowanie.json`;
  - `wrazliwosc_wariant_mocy.csv` (tylko DEMO).
- `reports/figures/{real,demo}/`: wykresy PNG.
- `reports/tex/raport.pdf`: raport.
- `reports/slides/prezentacja.pdf`: prezentacja.
- `reports/scenariusz_nagrania.md`: scenariusz nagrania.
- `reports/screenshots/`: zrzuty z testu e2e i nagranie `video/nagranie_aplikacji_e2e.webm`.

## Struktura

```
app/                 GUI Streamlit (widoki w app/views, logika wywołań w app/services.py)
src/ev_krakow/       potok danych, sieć drogowa, screening, model, eksperymenty, CLI
configs/             default.yaml (REAL), demo.yaml
data/raw|processed|demo, data/data_registry.csv
tests/               pytest
scripts/e2e_check.py test e2e GUI (Playwright)
reports/             raport LaTeX, prezentacja, wykresy, eksporty, zrzuty
docs/metodologia.md  założenia, skala nakładu, scenariusze
```

## Najważniejsze założenia i ograniczenia

- **Skala nakładu** jest umowna i podana w punktach, nie w złotówkach:
  - 2×11 kW = 10, 2×22 kW = 13;
  - rozbudowa: −3;
  - składnik przyłączeniowy w S1–S3: A = 1, B = 3, C = 5.

  Opis kalibracji jest w [docs/metodologia.md](docs/metodologia.md).
- **Klasy screeningu**:
  - A – potwierdzona moc (działa jako twarde ograniczenie);
  - B – udokumentowana infrastruktura w promieniu 100 m;
  - C – brak danych.

  Brak danych nie oznacza zerowej mocy. Moc w kW nigdy nie jest szacowana z odległości do sieci ani z mocy GPZ.
- **Sieć bazowa** pochodzi z OSM i BIP, bo EIPA nie została pozyskana. Jeśli OSM jest niekompletne, przyrosty pokrycia są zawyżone.
- **Rozbudowa** w miejscu, które już należy do sieci bazowej, zwiększa liczbę punktów, ale nie zmienia pokrycia. Aplikacja pokazuje to w karcie parkingu.
- **Front** dotyczy przebadanej siatki progów (E, τ). Nie jest gwarantowanym pełnym frontem Pareto.
- **Wariant 2×22 kW** analizowano tylko na zbiorze DEMO. W danych rzeczywistych nie ma potwierdzonych limitów mocy, które odróżniałyby go od 2×11 kW.
