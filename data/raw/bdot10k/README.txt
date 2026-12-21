Kraków | Wstępna analiza lokalizacji ładowarek EV | 21.12.2026
Źródło: GUGiK, Geoportal, BDOT10k, schemat 2021, GeoParquet
https://opendata.geoportal.gov.pl/bdot10k/schemat2021/GeoParquet/
Klasy: OT_BUIT_P, OT_BUIT_A, OT_SULN_L, OT_KUKO_A (.parquet).
Wybrano rekordy TERYT 1261. WERSJA dotyczy rekordu, dzień pobrania nie oznacza daty inwentaryzacji.
Odtworzenie: pip install geopandas pyarrow folium
python przygotuj.py
Uruchom w pustym katalogu ze skryptem. Pliki źródłowe są buforowane w katalogu roboczym. Nowe pobranie może dać inne wyniki.

Krakow_EV.gpkg (QGIS / GeoPandas, EPSG:2180, metry)
transformatory – 1066 punktów, bez informacji o przekładni, mocy i obciążeniu
zespoly – 25 obszarów zespołów transformatorów, nie sumować z punktami jako liczby stacji
linie – 607 odcinków. SN = średnie, WN = wysokie, NN = najwyższe napięcie. dl_m = długość geometrii w metrach.
tereny – 47 parkingów i 125 stacji paliw, pow_m2 = pole powierzchni geometrii
kandydaci – punkt wewnątrz każdego terenu (representative_point), powiązanie przez LOKALNYID.
CSV – UTF-8 BOM, przecinek, kropka dziesiętna, lat/lon w WGS84. Mapa_EV.html wymaga internetu do załadowania bibliotek i podkładu OSM. Najedź na obiekt, aby zobaczyć szczegóły.

d_trafo_m, d_zespol_m, d_SN_m – odległości euklidesowe od punktu kandydata odpowiednio do najbliższego punktu transformatora, obszaru zespołu i linii SN. Pola id_* zawierają LOKALNYID najbliższego obiektu. Dokładność zapisu 0,1 m nie określa dokładności danych.
W pobliżu granic miasta odległość może być zawyżona przez pominięcie obiektów sąsiednich gmin. BDOT10k nie jest kompletną ewidencją sieci kablowej ani parkingów. Brak obiektu nie przesądza o braku infrastruktury.
Zastosowanie: porównać warianty optymalizacji z kryterium odległości i bez niego. Odległość nie wyznacza trasy kabla, kosztu ani rezerwy mocy. Należy sprawdzić dostępność terenu, istniejące ładowarki oraz warunki przyłączenia u operatora.
Weryfikacja wizualna GESUT: https://msip.krakow.pl/dataset/221
