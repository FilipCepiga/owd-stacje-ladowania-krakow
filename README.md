# Stacje ładowania EV w Krakowie – wielokryterialne wspomaganie decyzji

Projekt na laboratorium „Optymalizacja Wielokryterialna” (AGH).

Narzędzie wskazuje parkingi w Krakowie na nowe publiczne **szybkie stacje ładowania DC**: bazowo 100 kW, alternatywnie 50 kW. Ładowarek AC 11–22 kW nie rozważamy, bo montuje się je dziś przy nowych osiedlach i w garażach. Narzędzie bierze pod uwagę trzy kryteria:

- liczbę **nowo objętych mieszkańców**, czyli tych, którzy zyskają stację DC w zasięgu po drogach (domyślnie 3 km, w aplikacji suwak; eksperymenty 1,5 / 3 / 5 km). Liczymy ich ponad istniejące stacje DC;
- **udział mieszkańców w zasięgu w najsłabszej dzielnicy**;
- **nakład** w jawnej skali punktowej.

Każda lokalizacja przechodzi kwalifikacyjny **screening przyłączeniowy** (klasy A/B/C). Korzysta on z publicznej **mapy dostępnych mocy TAURON Dystrybucja**: parking przy GPZ bez wolnej mocy trafia do klasy C.

Model to MCLP zapisany jako MILP (PuLP + HiGHS). Front niezdominowany powstaje metodą ε-ograniczeń. Dla porównania liczone są też:

- MILP jednocelowy, heurystyka zachłanna i pełna enumeracja;
- metody rankingowe z zajęć: **TOPSIS** i **UTA\*** z **testem dominacji**, który sprawdza, czy MILP znajduje plan lepszy w pokryciu i nie gorszy w pozostałych kryteriach.

Interfejsy: aplikacja desktopowa (pywebview) i Streamlit.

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
| **TAURON – mapa dostępnych mocy** | pobrane 2026-12-14 (publiczne API mapy, 3 zapytania, bez logowania): 113 GPZ Małopolski z wolną mocą SN; filtr screeningu, mocy w kW na parkingu nie wyznaczamy |
| GESUT (KIUT, GUGiK) | dostępny w Geoportalu, ale nieużyty w modelu (automatyczna inwentaryzacja zbyt wolna); do ręcznej weryfikacji |

## Uruchomienie

```bash
# dane rzeczywiste
ev-krakow preprocess                       # potok GIS -> data/processed/real (+ manifest.json)
ev-krakow info                             # stan przetworzonych danych
ev-krakow solve --threshold 3000 --scenario S3_tylko_udokumentowane --P 3          # jedna rekomendacja
ev-krakow solve --threshold 3000 --scenario S1_naklad --P 5 --budget 100 --variants dc50,dc100
ev-krakow solve --threshold 3000 --scenario S3_tylko_udokumentowane --P 3 --method greedy
ev-krakow experiments                      # siatka + front ε + TOPSIS/UTA + CSV/JSON + wykresy (ok. 35 s)

# dane DEMO (syntetyczne)
ev-krakow demo
ev-krakow experiments --config demo

# EIPA, po ręcznym pobraniu plików JSON
ev-krakow import-eipa ~/Pobrane/eipa --copy && ev-krakow preprocess

# karty parkingów (screening)
ev-krakow cards-template --out data/raw/manual/karty_parkingow_szablon.csv

# GUI – każda zmiana parametru od razu przelicza model; pasek wyników pokazuje zmianę vs poprzedni przebieg.
#   Panel boczny: próg R (0,5–5 km co 100 m), P, limit nakładu, scenariusz (także własny), metoda
#   (MILP leksykograficzny / jednocelowy / suma ważona / zachłanny / TOPSIS / UTA), ε – minimalny udział dzielnicy,
#   skala nakładu, wymuszenie i wykluczenie lokalizacji (również przyciskami w karcie parkingu).
#   Zakładka „Laboratorium”: porównanie metod, wrażliwość na żywo, historia przebiegów z przywracaniem.
streamlit run app/streamlit_app.py

# Aplikacja okienkowa (macOS/Windows/Linux, pywebview) – te same obliczenia i funkcje we własnym oknie systemowym,
#   nowoczesny interfejs (ciemny/jasny motyw, mapa wektorowa z warstwą GPZ TAURON, karta parkingu z wolną mocą GPZ,
#   laboratorium z porównaniem TOPSIS/UTA i testem dominacji). Szczegóły: app_desktop/README.md
pip install pywebview
python app_desktop/main.py

# testy
pytest                                     # testy jednostkowe i integracyjne
python scripts/e2e_check.py --url http://localhost:8501 [--video]   # e2e GUI (wymaga działającej aplikacji)

# raport i konspekt
python reports/make_tables.py              # tabele LaTeX z eksportów
tectonic reports/tex/raport.tex
tectonic reports/konspekt/konspekt.tex
```

Zamiast `ev-krakow` można użyć `python -m ev_krakow`.

## Wyniki

- `reports/exports/{real,demo}/`:
  - `wyniki_siatka.csv`, `pokrycie_dzielnic.csv`, `porownanie_energetyczne.csv`, `czestotliwosc_wyboru.csv`;
  - `front_pareto.csv`, `front_wszystkie_przebiegi.csv`, `weryfikacja_enumeracja.csv`, `przypadki_brzegowe.csv`;
  - `porownanie_mcda.csv` (TOPSIS/UTA a MILP, test dominacji), `podsumowanie.json`;
  - `wrazliwosc_wariant_mocy.csv` (tylko DEMO).
- `reports/figures/{real,demo}/`: wykresy PNG.
- `reports/tex/raport.pdf`: raport.
- `reports/konspekt/konspekt.pdf`: konspekt projektu (stan aktualny, ze źródłami).
- `reports/scenariusz_nagrania.md`: scenariusz nagrania.
- `reports/screenshots/`: zrzuty z testu e2e i nagranie `video/nagranie_aplikacji_e2e.webm`.

## Struktura

```
app/                 GUI Streamlit (widoki w app/views, logika wywołań w app/services.py)
src/ev_krakow/       potok danych, sieć drogowa, screening (io_tauron.py), model, TOPSIS/UTA (mcda.py), eksperymenty, CLI
app_desktop/         aplikacja desktopowa (pywebview)
configs/             default.yaml (REAL), demo.yaml
data/raw|processed|demo, data/data_registry.csv
tests/               pytest
scripts/e2e_check.py test e2e GUI (Playwright)
reports/             raport i konspekt LaTeX, wykresy, eksporty, zrzuty
docs/metodologia.md  założenia, skala nakładu, scenariusze
```

## Najważniejsze wyniki (dane rzeczywiste)

- 44 istniejące lokalizacje DC obejmują 85,5% mieszkańców w promieniu 3 km po drogach.
- Przy 3 km i P = 5 stacjach DC 100 kW:
  - bez kryterium energetycznego: +32 843 osoby, ale plan zawiera dwa parkingi przy GPZ z 0 MW (Ruczaj, Rybitwy);
  - tylko lokalizacje udokumentowane (S3): +23 020 osób (−30%).
- Front: parking na Wzgórzach Krzesławickich podnosi udział najsłabszej dzielnicy z 1,1% do 17,3% kosztem 5% pokrycia. Ta lokalizacja ma klasę C i wymaga weryfikacji przyłącza.
- TOPSIS/UTA: 91 ze 144 planów rankingowych jest zdominowanych przez MILP (mediana przewagi w nich 23,7%, maksimum 85,3%). Przyczyna: ranking nie uwzględnia nakładania się zasięgów.

## Najważniejsze założenia i ograniczenia

- **Skala nakładu** jest umowna i podana w punktach, nie w złotówkach:
  - DC 50 kW = 20, DC 100 kW = 28;
  - rozbudowa: −2;
  - składnik przyłączeniowy w S1–S3: A = 2, B = 5, C = 10.

  Opis kalibracji jest w [docs/metodologia.md](docs/metodologia.md).
- **Klasy screeningu**:
  - A – potwierdzona moc w kW (działa jako twarde ograniczenie);
  - B – udokumentowana infrastruktura w promieniu 100 m **i** najbliższy GPZ TAURON z wolną mocą > 0;
  - C – brak danych albo GPZ bez wolnej mocy.

  Brak danych nie oznacza zerowej mocy. Moc w kW nigdy nie jest szacowana z odległości do sieci ani z mocy GPZ: MW w GPZ to zasób wspólny dla wszystkich odbiorców, a mapa podaje dane orientacyjne.
- **Sieć bazowa** to tylko stacje DC (OSM: gniazda CCS, CHAdeMO lub Tesla). EIPA nie została pozyskana. Typ gniazd w OSM bywa nieopisany, więc przyrosty pokrycia mogą być zawyżone.
- **Rozbudowa** w miejscu, które już ma DC, nie zmienia pokrycia. Aplikacja pokazuje to w karcie parkingu.
- **Front** dotyczy przebadanej siatki progów (E, τ). Nie jest gwarantowanym pełnym frontem Pareto.
- **Ranking referencyjny UTA** jest ilustracyjny i trzeba go zastąpić rankingiem decydenta (`configs/default.yaml`, `mcda.uta_reference`).
- **Wariant DC 50 kW vs 100 kW** analizowano tylko na zbiorze DEMO. W danych rzeczywistych nie ma potwierdzonych limitów kW, które by te warianty odróżniały.

## Źródła

Dane (szczegóły, licencje i daty: [data/data_registry.csv](data/data_registry.csv)):

- GUS – NSP 2021, siatka 250 m: https://geo.stat.gov.pl/atom-web/atom/GRID
- OpenStreetMap, wyciąg Geofabrik dla małopolskiego: https://download.geofabrik.de/europe/poland/malopolskie/ (© współtwórcy OpenStreetMap, ODbL)
- ZTP Kraków – parkingi P+R: https://services-eu1.arcgis.com/svTzSt3AvH7sK6q9/arcgis/rest/services/Park_and_Ride/FeatureServer/0
- BIP Kraków – opis przedmiotu zamówienia stacji ładowania na P+R: https://www.bip.krakow.pl/plik.php?mode=shw&new=t&wer=0&zid=592987
- MSIP Kraków – granice dzielnic: https://msip.krakow.pl/dataset/1483
- TAURON Dystrybucja – mapa dostępnych mocy przyłączeniowych: https://dostepnemoce.tauron-dystrybucja.pl/#mapa
- TAURON Dystrybucja – przyłączenie do sieci: https://www.tauron-dystrybucja.pl/przylaczenie-do-sieci/wniosek-online
- EIPA (UDT), nie pozyskano: https://eipa.udt.gov.pl/reader/docs
- GESUT / KIUT (GUGiK), nieużyty: https://integracja.gugik.gov.pl/cgi-bin/KrajowaIntegracjaUzbrojeniaTerenu

Literatura (pełne opisy w [docs/metodologia.md](docs/metodologia.md#literatura) i `reports/tex/bibliografia.bib`):

- Church i ReVelle (1974) – problem maksymalnego pokrycia (MCLP);
- Mavrotas (2009) – metoda ε-ograniczeń;
- Hwang i Yoon (1981) – TOPSIS;
- Siskos i Yannacopoulos (1985) – UTA*;
- Soczówka i in. (2024), Kłos i Sierpiński (2023), Janjić i in. (2021), Battapothula i in. (2019) – lokalizacja stacji ładowania;
- Huangfu i Hall (2018) – HiGHS;
- Boeing (2017) – OSMnx.
