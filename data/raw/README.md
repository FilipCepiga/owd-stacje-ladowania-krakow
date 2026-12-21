# Dane surowe – jak je pozyskać

Pobieraj wyłącznie legalnie. Nie automatyzuj dostępu do serwisów wymagających logowania i nie zapisuj danych logowania w repozytorium. Szczegóły każdego źródła (daty, licencje, pola) są w `../data_registry.csv`.

| katalog | plik(i) oczekiwane przez potok | skąd |
|---|---|---|
| `osm/` | `*.osm.pbf` (najnowszy wg nazwy) | https://download.geofabrik.de/europe/poland/malopolskie/ – pobierz `malopolskie-YYMMDD.osm.pbf` i sprawdź `.md5` |
| `gus/` | `NSP2021_TOT_GRID250m_GPKG.zip` lub gotowy `NSP2021_TOT_GRID250m_krakow_subset.gpkg` | GUS, usługa ATOM (siatka 250 m NSP 2021). Wycinek dla Krakowa potok tworzy sam, a pełny GPKG (~1,6 GB) można potem usunąć |
| `ztp/` | `ztp_park_and_ride_arcgis.geojson` | ArcGIS ZTP: `.../Park_and_Ride/FeatureServer/0/query?where=1%3D1&outFields=*&f=geojson` |
| `msip/dzielnice_shp/` | `Dzielnice.shp` (+ .dbf/.shx/.prj) | https://msip.krakow.pl/dataset/1483 → `Dzielnice_SHP.zip`, rozpakować |
| `bip/` | `bip_urzadzenia_pr.csv` | przepisane ręcznie z PDF (BIP Kraków, zid=592987); PDF obok |
| `eipa/` | `pool.json`, `station.json`, `point.json` (+ opcjonalnie `dynamic.json`, `dictionary.json`, `operator.json`) | patrz `eipa/README.md` |
| `bdot10k/` | `Krakow_EV.gpkg` (warstwy: transformatory, linie, zespoly, tereny, kandydaci) | BDOT10k, Geoportal GUGiK (GeoParquet, schemat 2021): `python przygotuj.py` w pustym katalogu (filtr TERYT 1261), wynik z `wynik/` skopiować tutaj |
| `manual/` | `karty_parkingow.csv` | karty screeningu wypełniane ręcznie ze wskazaniem źródła; szablon: `ev-krakow cards-template` |

`energy/` – pobierane automatycznie poleceniem `ev-krakow collect-energy` (po pierwszym `preprocess`): `osm_power_overpass.json` (Overpass API), `gesut_kandydaci.csv.gz` i `energia_kandydaci.csv` (GESUT przez GetFeatureInfo z `RADIUS=bbox`), `manifest.json`.

Uwaga historyczna: GESUT (MSIP, zbiór 221) jest usługą WMS bez warstwy do pobrania i nie renderuje obrazów dla zapytań zewnętrznych, ale `GetFeatureInfo` zwraca atrybuty i prostokąty otaczające obiektów – z tego korzysta `collect-energy`. Można go przeglądać w QGIS, a obserwacje wpisywać do kart parkingów z podaniem źródła i daty. 7.12.2026 usługa zwracała HTTP 522.
