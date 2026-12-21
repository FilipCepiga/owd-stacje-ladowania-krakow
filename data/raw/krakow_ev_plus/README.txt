KRAKÓW | Lokalizacje ładowarek EV | stan opracowania 21.12.2026

Otwórz Krakow_EV_mapa.html w przeglądarce. Mapa, warstwy i uproszczone drogi są wbudowane w HTML. Pełny podkład ulic i adresów wymaga internetu. Włączaj warstwy oddzielnie przy nakładających się symbolach. Kliknięcie koła z liczbą przybliża parkingi. Od zbliżenia 16 każdy obiekt jest osobnym punktem. Wybór GPZ z listy ułatwia rozróżnienie sąsiednich sekcji.

Krakow_EV_plus.gpkg zawiera 15 warstw w EPSG:2180. CSV mają kodowanie UTF-8 BOM, przecinek jako separator, kropkę dziesiętną, lat i lon w WGS84. Puste pole oznacza brak danych. Do optymalizacji zacznij od analiza_parkingi.csv. Wstępny zbiór 583 rekordów zapisano w filtr_583.csv. Warunki przykładowe: grupa publiczne, odl_tr_m <= 200, odl_ev_m >= 500. Są to założenia scenariusza, bez potwierdzenia wykonalności. Zmieniaj progi i sprawdź wrażliwość wyników.

1. GUGiK / Geoportal BDOT10k, powiat 1261. Warstwy transformatory, zespoly, linie, tereny i kandydaci zachowano z wcześniejszej bazy. Granica to gmina Kraków z OT_ADJA_A. Klasy OT_BUIT_P, OT_BUIT_A, OT_SULN_L i OT_KUKO_A.
https://opendata.geoportal.gov.pl/bdot10k/schemat2021/GeoParquet/
analiza_bdot wzbogaca 172 dotychczasowe punkty. Parkingów BDOT nie należy sumować z OSM bez dopasowania przestrzennego. Dane topograficzne nie gwarantują kompletności podziemnych kabli i transformatorów.

2. © OpenStreetMap contributors, ODbL 1.0, wyciąg Geofabrik Małopolskie, 20.12.2026 21:21 UTC.
https://download.geofabrik.de/europe/poland/malopolskie.html
https://www.openstreetmap.org/copyright
https://opendatacommons.org/licenses/odbl/1-0/
parkingi_osm: wszystkie odnalezione obiekty amenity=parking przecinające gminę, w tym 12 637 powierzchni i 268 punktów. Unikalnym kluczem jest typ/id OSM w polu osm. Obiekty mogą odnosić się do części jednego parkingu. Nie liczono parkowania opisanego wyłącznie tagami ulic. Warstwa pozostale_osm zawiera osobno zidentyfikowane miejsca, wjazdy, parkingi rowerowe i motocyklowe. Zachowano oryginalne atrybuty w JSON w polu tagi.
analiza_parkingi: punkt wewnętrzny powierzchni lub punkt OSM. Dostęp: yes/permissive → publiczne, customers → klienci, nieokreślony lub unknown → brak danych, reszta → ograniczone. Pojemność i opłaty pochodzą z tagów OSM. Powierzchnia nie określa liczby miejsc.
stacje_osm: geometrie amenity=charging_station. ladowarki: ich reprezentatywne punkty. 164 obiekty nie oznaczają 164 czynnych stacji ani liczby złączy. Do odległości EV przyjęto 105 obiektów, w tym 91 bez podanego dostępu. Wyłączono 22 oznaczone jako specjalne (motorcar=no, bicycle=designated, bus=yes albo operator MPK Kraków lub ZTP Kraków) oraz 37 pozostałych z dostępem private/no/permit. Heurystyka wymaga weryfikacji. Nie sprawdzono działania, aktualnego zajęcia i kompletności względem EIPA.

3. ludnosc: GUS, NSP 2021, siatka 250 m w EPSG:3035. 5531 pełnych komórek przecinających gminę. TOT to ludność komórki, os_km2 = 16 × TOT, udzial to część powierzchni w mieście. Nie sumować pełnych komórek brzegowych jako ludności miasta. Na mapie widać 3289 komórek o TOT > 0. Dane spisowe podlegają ochronie statystycznej.
https://geo.stat.gov.pl/atom-web/atom/GRID

4. ruch: pomiary drogowe do Strategicznej mapy hałasu Krakowa 2022, od 20.09 do 06.12.2021. Pole poj_24h to pojazdy na dobę pomiarową. To punktowe pomiary historyczne, bez interpolacji i bez przeliczenia na średni ruch roczny.
https://www.krakow.pl/zalacznik/436492 — 79 punktów, suma dobowych liczb pojazdów lekkich i ciężkich.
https://www.krakow.pl/zalacznik/436495 — 40 punktów, oszacowanie 16 × średnia godzinowa w dzień + 8 × średnia godzinowa w nocy. Pominięto P96 z brakiem pełnych wyników. Poprawiono zapis sekund współrzędnych P50 i brakujący separator minut P77. Przyjęto szerokość północną i długość wschodnią przy brakujących oznaczeniach.
Wynik z najbliższego punktu może pochodzić z innej drogi. Kontroluj odl_ruch_m, której mediana to 520,9 m. Nie traktuj dużego odczytu na autostradzie jako ruchu na przyległej ulicy.

5. gpz: portal TAURON Dystrybucja, Odbiorcy, woj. małopolskie, próg 0 MW, zapytania osobno na każdy rok 2026–2031. Punkty ograniczono do granicy gminy. Spośród 27 wpisów GPZ i sekcji dwa dla Łęgu nie mają wartości na rok 2026. MW_2026 itd. to dane informacyjne operatora na dany rok. Zero jest odrębne od braku wyniku. Nie sumować sekcji jako niezależnych rezerw. Nie przypisano żadnemu parkingowi dostępnej mocy lokalnej.
https://dostepnemoce.tauron-dystrybucja.pl/

6. Odległości euklidesowe od punktu reprezentatywnego w metrach, zaokrąglone do 0,1 m. odl_tr_m = transformator, odl_zesp_m = zespół, odl_sn_m = linia SN, odl_ev_m = wybrana ładowarka, odl_ruch_m = punkt ruchu, odl_gpz_m = GPZ lub sekcja. gus_os_km2 dotyczy komórki punktu. Klucze gpz_gpz_id, ruch_punkt, ev_osm wskazują odpowiednio gpz_id, punkt i osm w tabelach źródłowych. Najbliższy GPZ jest odniesieniem geograficznym. Topologia sieci, trasa kabla, zgoda właściciela, istniejąca rezerwa i koszt przyłączenia wymagają osobnego sprawdzenia. Przy granicy miasta obiekty poza Krakowem mogą być bliższe.
