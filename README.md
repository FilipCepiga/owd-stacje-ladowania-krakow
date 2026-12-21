# Stacje ładowania EV w Krakowie – wielokryterialne wspomaganie decyzji

Projekt na laboratorium „Optymalizacja Wielokryterialna” (AGH).

Narzędzie wskazuje parkingi w Krakowie na nowe publiczne **szybkie stacje ładowania DC**: bazowo 100 kW, alternatywnie 50 kW. Ładowarek AC 11–22 kW nie rozważamy, bo montuje się je dziś przy nowych osiedlach i w garażach. Narzędzie bierze pod uwagę trzy kryteria:

- liczbę **nowo objętych mieszkańców**, czyli tych, którzy zyskają stację DC w zasięgu po drogach (domyślnie 3 km, w aplikacji suwak; eksperymenty 1,5 / 3 / 5 km). Liczymy ich ponad istniejące stacje DC;
- **udział mieszkańców w zasięgu w najsłabszej dzielnicy**;
- **nakład** w jawnej skali punktowej.

Każda lokalizacja przechodzi kwalifikacyjny **screening przyłączeniowy** (klasy A/B/C). Korzysta on z publicznej **mapy dostępnych mocy TAURON Dystrybucja**: parking przy GPZ bez wolnej mocy trafia do klasy C.

Model to MCLP zapisany jako MILP (PuLP + HiGHS). Front niezdominowany powstaje metodą ε-ograniczeń. Dla porównania liczone są też:

- MILP jednocelowy, heurystyka zachłanna i pełna enumeracja;
- **grupowe** metody rankingowe: **ELECTRE III** i **RSM** (metoda zbiorów odniesienia z ćw. 4). Łączą oceny czterech grup eksperckich (miasto, operator sieci, rady dzielnic, operator ładowarek) ze współczynnikami wiarygodności. Każdy plan rankingowy przechodzi **test dominacji**, który sprawdza, czy MILP znajduje plan lepszy w pokryciu i nie gorszy w pozostałych kryteriach.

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
| **Krakow_EV_plus** (zestawienie: BDOT10k, OSM, GUS, TAURON, ruch) | użyto: prognozy GPZ 2026–2031, pomiarów ruchu oraz 12 dużych parkingów z `filtr_583.csv` (≥ 80 miejsc lub ≥ 2500 m², `candidates.extra_osm_ids`) – razem 52 kandydatów |
| OSM Geofabrik `malopolskie-261206.osm.pbf` | pobrane; MD5 zweryfikowane |
| ZTP – warstwa P+R | pobrane (10 parkingów) |
| BIP Kraków zid=592987 (OPZ) | pobrane; urządzenia przepisane do CSV |
| MSIP – dzielnice (zbiór 1483) | pobrane |
| **EIPA** | **nie pozyskano** – wymaga konta; importer gotowy (`import-eipa`) |
| **TAURON – mapa dostępnych mocy** | pobrane 2026-12-14 (publiczne API mapy, 3 zapytania, bez logowania): 113 GPZ Małopolski z wolną mocą SN; filtr screeningu, mocy w kW na parkingu nie wyznaczamy |
| **GESUT** (Geoportal: KIUT GUGiK → MSIP Kraków) | pobrane 2026-12-21 (`collect-energy`, GetFeatureInfo z `RADIUS=bbox`, 1 zapytanie na parking): 83 685 obiektów sieci elektroenergetycznej w oknie ±250 m wokół 52 parkingów; przewód SN ≤ 100 m → klasa B, odległość od SN → kryterium g4 |
| **TAURON – prognoza 2026–2031** | `data/raw/krakow_ev_plus/gpz.csv`: wolna moc SN w 27 GPZ/sekcjach Krakowa na każdy rok (2026 zgodne z mapą 25/25); klasy screeningu na każdy rok → parametr „rok przyłączenia” w GUI |
| **Pomiary ruchu** (SMH Krakowa 2022) | `data/raw/krakow_ev_plus/ruch.csv`: 119 punktów, poj./dobę; tylko informacja na karcie (punkty za rzadkie na kryterium) |
| **BDOT10k** (Geoportal, GUGiK) | `data/raw/bdot10k/Krakow_EV.gpkg` (+ `przygotuj.py`, GeoParquet, TERYT 1261): 1 066 transformatorów, 478 odcinków napowietrznych linii SN; transformator / linia SN ≤ 100 m → klasa B, odległość → g4. Brak kabli podziemnych – rejestr niekompletny |
| **OSM – Overpass API** | pobrane 2026-12-21 (`collect-energy`): 6 646 obiektów `power=*` (stacje SN/nN, transformatory, linie) |

## Uruchomienie

```bash
# dane rzeczywiste
ev-krakow preprocess                       # potok GIS -> data/processed/real (+ manifest.json)
ev-krakow info                             # stan przetworzonych danych
ev-krakow solve --threshold 3000 --scenario S3_tylko_udokumentowane --P 3          # jedna rekomendacja
ev-krakow solve --threshold 3000 --scenario S1_naklad --P 5 --budget 100 --variants dc50,dc100
ev-krakow solve --threshold 3000 --scenario S3_tylko_udokumentowane --P 3 --method greedy
ev-krakow collect-energy                   # sieć energetyczna: Overpass (OSM) + GESUT (Geoportal); potem znowu preprocess
ev-krakow experiments                      # siatka + front ε + ELECTRE III/RSM (grupa) + CSV/JSON + wykresy (ok. 40 s)

# dane DEMO (syntetyczne)
ev-krakow demo
ev-krakow experiments --config demo

# EIPA, po ręcznym pobraniu plików JSON
ev-krakow import-eipa ~/Pobrane/eipa --copy && ev-krakow preprocess

# karty parkingów (screening)
ev-krakow cards-template --out data/raw/manual/karty_parkingow_szablon.csv

# GUI – każda zmiana parametru od razu przelicza model; pasek wyników pokazuje zmianę vs poprzedni przebieg.
#   Panel boczny: próg R (0,5–5 km co 100 m), P, limit nakładu, scenariusz (także własny), metoda
#   (MILP leksykograficzny / jednocelowy / suma ważona / zachłanny / ELECTRE III / RSM – grupa ekspertów,
#   suwaki wiarygodności grup), ε – minimalny udział dzielnicy,
#   skala nakładu, wymuszenie i wykluczenie lokalizacji (również przyciskami w karcie parkingu).
#   Zakładka „Laboratorium”: porównanie metod, wrażliwość na żywo, historia przebiegów z przywracaniem.
streamlit run app/streamlit_app.py

# Aplikacja okienkowa (macOS/Windows/Linux, pywebview) – te same obliczenia i funkcje we własnym oknie systemowym,
#   nowoczesny interfejs (ciemny/jasny motyw, mapa wektorowa z warstwą GPZ TAURON, karta parkingu z wolną mocą GPZ,
#   laboratorium z porównaniem ELECTRE III/RSM i testem dominacji). Szczegóły: app_desktop/README.md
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
  - `porownanie_mcda.csv` (ELECTRE III/RSM a MILP, test dominacji), `eksperci_wrazliwosc.csv` (skład grupy ekspertów), `podsumowanie.json`;
  - `wrazliwosc_wariant_mocy.csv` (tylko DEMO).
- `reports/figures/{real,demo}/`: wykresy PNG.
- `reports/tex/raport.pdf`: raport.
- `reports/konspekt/konspekt.pdf`: konspekt projektu (stan aktualny, ze źródłami).
- `reports/scenariusz_nagrania.md`: scenariusz nagrania.
- `reports/screenshots/`: zrzuty z testu e2e i nagranie `video/nagranie_aplikacji_e2e.webm`.

## Struktura

```
app/                 GUI Streamlit (widoki w app/views, logika wywołań w app/services.py)
src/ev_krakow/       potok danych, sieć drogowa, screening (io_tauron.py, io_energy.py), model, ELECTRE III/RSM (mcda.py), eksperymenty, CLI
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
  - bez kryterium energetycznego: +49 220 osób, ale plan zawiera dwa parkingi przy GPZ z 0 MW (Ruczaj, Rybitwy);
  - tylko lokalizacje udokumentowane (S3): +28 751 osób (−42%): najlepszy parking (Dębniki, OSM w29359028, z bazy Krakow_EV_plus) leży przy GPZ Ruczaj z 0 MW.
- Front: parking na Wzgórzach Krzesławickich podnosi udział najsłabszej dzielnicy z 1,1% do 17,3%. Dzięki GESUT (przewód SN 87 m) ma klasę B, więc także w S3: przy tym samym nakładzie 28 260 zamiast 28 751 os. (−1,7%).
- Rok przyłączenia: wg prognozy TAURON GPZ Ruczaj ma wolną moc od 2028, Rybitwy od 2030. Strata S3 przy P = 5 maleje z 20 469 do 2 228 os. (2028) i do zera (2030) – konflikt pokrycie–przyłączenie to kwestia terminu, nie lokalizacji.
- ELECTRE III/RSM (grupa ekspertów): 88 ze 144 planów rankingowych jest zdominowanych przez MILP (mediana przewagi w nich 49,3%). Przyczyny: ranking nie uwzględnia nakładania się zasięgów, a grupa z operatorem sieci przedkłada bliskość SN nad pokrycie. Plan zależy od składu grupy (23 z 36 konfiguracji jak dla całej grupy).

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
- **Profile grup eksperckich** (wiarygodność, wagi, veta, punkty odniesienia) są przykładowe i trzeba je zastąpić ocenami rzeczywistych ekspertów (`configs/default.yaml`, `mcda.experts`).
- **GESUT** daje geometrię jako prostokąt otaczający i nie podaje obciążenia sieci: przewód SN w pobliżu = krótsze przyłącze, nie dostępna moc.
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
- GESUT / KIUT (GUGiK) → usługa MSIP Kraków: https://integracja.gugik.gov.pl/cgi-bin/KrajowaIntegracjaUzbrojeniaTerenu, https://geodezja.eco.um.krakow.pl/cgi-bin/krakow-gesut
- OpenStreetMap – Overpass API: https://overpass-api.de (© współtwórcy OpenStreetMap, ODbL)
- BDOT10k (GUGiK, Geoportal), GeoParquet: https://opendata.geoportal.gov.pl/bdot10k/schemat2021/GeoParquet/

Literatura (pełne opisy w [docs/metodologia.md](docs/metodologia.md#literatura) i `reports/tex/bibliografia.bib`):

- Church i ReVelle (1974) – problem maksymalnego pokrycia (MCLP);
- Mavrotas (2009) – metoda ε-ograniczeń;
- Roy (1978), Figueira i in. (2005) – ELECTRE III; Leyva-López i Fernández-González (2003) – grupowy ELECTRE III;
- Skulimowski (1996, 1997) – metoda zbiorów odniesienia (RSM);
- Soczówka i in. (2024), Kłos i Sierpiński (2023), Janjić i in. (2021), Battapothula i in. (2019) – lokalizacja stacji ładowania;
- Huangfu i Hall (2018) – HiGHS;
- Boeing (2017) – OSMnx.
