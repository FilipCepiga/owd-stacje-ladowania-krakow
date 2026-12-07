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
| `manual/` | `karty_parkingow.csv` | karty screeningu wypełniane ręcznie ze wskazaniem źródła; szablon: `ev-krakow cards-template` |

GESUT (MSIP, zbiór 221) jest usługą WMS, czyli obrazem bez możliwości pobrania wektorów. Można go przeglądać w QGIS, a obserwacje wpisywać do kart parkingów z podaniem źródła i daty. 7.12.2026 usługa zwracała HTTP 522.
