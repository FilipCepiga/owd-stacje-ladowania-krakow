# Metodologia – założenia, które nie wynikają z danych

Ten plik zbiera decyzje modelowe, które są **założeniami**, a nie wynikiem danych. Pełny opis znajduje się w raporcie (`reports/tex/raport.pdf`), a skrót w konspekcie (`reports/konspekt/konspekt.pdf`).

## Zakres decyzji: szybkie ładowanie DC

Model wybiera parkingi publiczne na **szybkie stacje DC**: wariant bazowy 100 kW, alternatywnie 50 kW. Stacji AC 11–22 kW nie rozważamy, bo montuje się je dziś przy nowych osiedlach i w garażach. W mieście brakuje natomiast szybkiego ładowania.

- **Sieć bazowa** (pokrycie, które już istnieje) to tylko stacje DC:
  - w OSM: gniazdo `socket:type2_combo` (CCS), `socket:chademo` albo `socket:tesla_supercharger`;
  - w EIPA, jeśli zostanie zaimportowana: moc punktu powyżej 22 kW.

  Na danych rzeczywistych daje to 44 z 136 lokalizacji ładowania w obszarze.
- **Stacje AC** nie tworzą pokrycia bazowego. Wskazują natomiast parkingi z istniejącym przyłączem, więc kandydat przy takiej stacji jest „rozbudową”.
- **Próg dostępności** to odległość po drogach z komórki 250 m do parkingu:
  - domyślnie 3 km, bo do szybkiej ładowarki dojeżdża się samochodem;
  - w aplikacji desktopowej suwak 1–5 km, w Streamlit 0,5–5 km;
  - eksperymenty: 1,5 / 3 / 5 km.

## Skala nakładu (punkty, nie złotówki)

| składnik | punkty | uzasadnienie |
|---|---|---|
| instalacja DC 50 kW | 20 | tańsze urządzenie, mniejszy przydział mocy |
| instalacja DC 100 kW | 28 | wariant bazowy; droższe urządzenie i większa moc przyłączeniowa (≈ +40%) |
| rozbudowa parkingu z urządzeniami | −2 | istniejące przyłącze i trasy kablowe |
| przyłączenie, klasa A | +2 | moc potwierdzona, formalności minimalne |
| przyłączenie, klasa B | +5 | infrastruktura udokumentowana, GPZ z wolną mocą, warunki nieznane |
| przyłączenie, klasa C | +10 | brak danych albo GPZ bez wolnej mocy; najwyższa niepewność |

**Kalibracja.** Proporcje dobrano tak, by:

1. różnica między klasami (B→C: 5 pkt) była wyraźnie mniejsza niż koszt kolejnej inwestycji (28 pkt). Screening ma rozstrzygać między podobnymi lokalizacjami, a nie dominować nad pokryciem;
2. składnik przyłączeniowy był większy niż dla AC, bo 50–100 kW zwykle wymaga przyłącza SN lub nowej stacji transformatorowej;
3. rozbudowa była tańsza od nowej instalacji, ale nigdy darmowa.

Wartości są zapisane w `configs/default.yaml` (`variants`, `effort`) i można je zmieniać bez dotykania kodu. Kalibracja z kosztorysów wymagałaby danych przetargowych, których nie zebrano. Wpływ samego składnika przyłączeniowego pokazuje porównanie S0 z S1.

## Screening przyłączeniowy (z mapą mocy TAURON)

**Dane TAURON.** Publiczna mapa dostępnych mocy TAURON Dystrybucja (warstwa „odbiorcy”, rok 2026) podaje dla każdego GPZ (stacji 110 kV/SN) orientacyjną wolną moc przyłączeniową SN w MW.

- Pobranie: trzy zapytania do publicznego API mapy (`gpz/search`, województwo małopolskie), bez logowania.
- Wynik: 113 GPZ, z czego 31 ma 0 MW.
- Plik: `data/raw/tauron/`, razem z metadanymi.

**Przypisanie GPZ.** Kandydatowi przypisujemy najbliższy GPZ w linii prostej. Dla 11 parkingów porównano to z odpowiedzią mapy (`gpz/resolve`): wszystkie przypisania były zgodne.

**Klasy:**

- **A** – potwierdzona dodatkowa moc w kW, wpisana w karcie ze źródłem (np. warunki przyłączenia). Działa jako twarde ograniczenie wariantu: DC 100 kW jest niedopuszczalny, jeśli potwierdzono mniej niż 100 kW.
- **B** – oba warunki naraz:
  - w promieniu 100 m jest udokumentowana infrastruktura: istniejące przyłącze ładowarek wg BIP lub OSM, `power=transformer` w OSM, `power=substation` typu `minor_distribution` lub bez typu (podstacje trakcyjne i przemysłowe są wykluczone) albo **przewód SN w GESUT**;
  - najbliższy GPZ ma wolną moc SN > 0 MW (próg `screening.gpz_min_mw`).
- **C** – brak danych o infrastrukturze lokalnej **albo** GPZ z 0 MW. Lokalizacja z istniejącym przyłączem przy GPZ bez wolnej mocy też trafia do klasy C.

**Rok przyłączenia.** `data/raw/krakow_ev_plus/gpz.csv` zawiera wolną moc SN dla odbiorców w 27 GPZ i sekcjach Krakowa na każdy rok 2026–2031 (portal TAURON, osobne zapytania na rok; dla 2026 zgodne z naszą mapą w 25/25 GPZ). Potok liczy klasy screeningu osobno na każdy rok (`klasa_<rok>` w kartach, `screening.gpz_years`). GPZ spoza prognozy (poza granicą miasta, np. Korabniki) zachowują wartość z 2026. Klasa C: 11 (2026) → 8 (2028, Ruczaj 2 MW) → 4 (2030, Rybitwy 13 MW, Piaski Wielkie 3 MW). Wynik w `wrazliwosc_rok_gpz.csv`.

**Ruch drogowy** (`krakow_ev_plus/ruch.csv`, SMH Krakowa 2022, pomiary 2021, 119 punktów) jest na karcie parkingu tylko informacyjnie (najbliższy punkt, odległość). Nie jest kryterium: mediana odległości kandydata od punktu to 534 m, a punkt może leżeć na innej drodze.

Wynik na danych rzeczywistych (52 kandydatów): A = 0, B = 41, C = 11. Dla pierwotnych 40 kandydatów przed inwentaryzacją GESUT było B = 20, C = 20. Przy GPZ z 0 MW leży 8 kandydatów (Ruczaj ×3, Rybitwy ×2, Piaski Wielkie ×2, Korabniki).

**Dane o sieci lokalnej (`ev-krakow collect-energy`, moduł `io_energy.py`).** Polecenie pobiera dwa publiczne źródła bez logowania do `data/raw/energy/` (z `manifest.json`):

- **OpenStreetMap – Overpass API**: jedno zapytanie o `power=substation|transformer|plant|switchgear` i linie `power=line|minor_line|cable` w prostokącie Krakowa z buforem 5 km (6 646 obiektów, 2026-12-21). Zastępuje obiekty energetyczne z ekstraktu PBF.
- **GESUT z Geoportalu**: usługa KIUT (GUGiK) przekierowuje Kraków do usługi MSIP `krakow-gesut`. Usługa nie renderuje obrazów (GetMap zwraca puste kafle), ale odpowiada na `GetFeatureInfo`. Parametr MapServera `RADIUS=bbox` zwraca wszystkie obiekty w oknie zapytania, więc **jedno zapytanie na parking** (< 1 s, okno ±250 m) daje inwentarz: przewody z etykietą napięcia (`eN` – nN, `eS` – SN, `eW` – WN), szafy i stacje ładowania. Bierzemy tylko obiekty o statusie „istniejący”. Geometria to prostokąt otaczający, więc odległości są oszacowaniem z dołu.

- **BDOT10k z Geoportalu** (`data/raw/bdot10k/Krakow_EV.gpkg`, odtwarzalne skryptem `przygotuj.py` z GeoParquet GUGiK, TERYT 1261): 1 066 transformatorów (OT_BUIT_P) i 478 odcinków linii SN (OT_SULN_L). BDOT10k ma tylko linie **napowietrzne** i nie jest kompletną ewidencją transformatorów – brak obiektu nie oznacza braku sieci. Zespoły transformatorów (w praktyce GPZ) pomijamy. Transformator lub linia SN ≤ 100 m → infrastruktura udokumentowana; jedyny taki przypadek bez innych danych (Dębniki) zostaje w C przez GPZ Korabniki z 0 MW.

Wynik: `energia_kandydaci.csv` (wskaźniki na parking), `gesut_kandydaci.csv.gz` (pełny inwentarz), `osm_power_overpass.json`. Kolejność: `preprocess` (lista parkingów) → `collect-energy` → `preprocess`.

Kryterium **g4 – odległość od infrastruktury SN** (najmniejsza z: przewód SN w GESUT, stacja SN/nN w OSM, transformator lub linia SN w BDOT10k; obcięta do okna 250 m) służy metodom grupowym. Mediana: 11 m. Skala g4 jest stała, 0–250 m (`mcda.g4_range_m`), a nie z zakresu w zbiorze: jedna skrajna wartość przeskalowywała wcześniej g4 wszystkich lokalizacji.

**Czego nie robimy:**

- Nie wyznaczamy mocy w kW na parkingu z mocy GPZ ani z odległości od kabla lub transformatora. MW w GPZ to zasób wspólny dla wszystkich odbiorców. Służy tylko jako warunek kwalifikacyjny „GPZ ma jakikolwiek zapas”.
- Brak danych to nie zero: klasę C obsługują scenariusze.
- Bliskość przewodu SN nie oznacza dostępnej mocy, tylko krótsze przyłącze. GESUT nie podaje obciążenia sieci; o mocy rozstrzygają warunki przyłączenia.

## Scenariusze energetyczne

| id | wpływ |
|---|---|
| S0_ignoruj | nakład = instalacja; limit klasy A obowiązuje |
| S1_naklad | + składnik przyłączeniowy wg klasy |
| S2_limit_niezweryfikowanych | S1 + co najwyżej 1 lokalizacja klasy C |
| S3_tylko_udokumentowane | S1 + wykluczenie klasy C (także GPZ bez wolnej mocy); domyślny w aplikacji |

## Grupowe metody rankingowe (ELECTRE III, RSM) i test dominacji

O lokalizacji decyduje kilka stron, więc metody rankingowe są **grupowe**. Każdą lokalizację ocenia się **osobno** według czterech kryteriów:

- g1 – mieszkańcy objęci przez sam parking (max);
- g2 – udział najsłabszej dzielnicy z samym parkingiem (max);
- g3 – nakład (min);
- g4 – odległość od infrastruktury SN [m] (min; GESUT/OSM; pomijane, gdy brak danych).

Oceny przeliczamy na skalę względną ℓ ∈ [0, 1] (1 = najlepsza w zbiorze). W tej skali eksperci podają progi i punkty odniesienia, więc ich preferencje nie zależą od progu dojazdu.

**Grupy eksperckie** (`configs/default.yaml`, `mcda.experts`): Miasto/ZTP (ρ = 0,35), Operator sieci TAURON (0,25), Rady dzielnic (0,20), Operator ładowarek (0,20). ρ to współczynnik wiarygodności eksperta (instrukcja ćw. 4, rozdz. 6.1). Każdy profil ma wagi kryteriów i progi veta (ELECTRE III) oraz klasy punktów odniesienia: aspiracja, status quo, niepożądane (RSM). **Profile są przykładowe** i przed decyzją trzeba je zastąpić ocenami rzeczywistych ekspertów. W GUI ρ zmienia się suwakami (ρ = 0 usuwa grupę).

- **ELECTRE III (grupowy)**: dla eksperta e macierz wiarygodności przewyższania σ_e (progi q = 0,05, p = 0,2 – ułamki zakresu; veto eksperta). Macierz grupowa σ_G = Σ ρ_e σ_e / Σ ρ_e (uproszczenie podejścia Leyvy-Lópeza i Fernándeza-Gonzáleza 2003). Ranking: destylacja zstępująca i wstępująca, s(λ) = 0,3 − 0,15λ; pozycja = średnia z obu destylacji, remisy rozstrzyga przepływ netto.
- **RSM (grupowy)** – metoda zbiorów odniesienia z ćw. 4, wariant rozszerzony: w warstwie i między klasami A_i, A_{i+1} f_i(u) = d(u, A_{i+1}) / (d(u, A_i) + d(u, A_{i+1})), wynik S_e = (L − 1 − i) + f_i; poza obszarem porównywalnym – rozciągnięcie prostopadłościanu wzdłuż przekątnej (rozdz. 5.1.2 instrukcji). Niesprzeczność klas sprawdzana dla każdego eksperta. Wynik grupy S_G = Σ ρ_e S_e / Σ ρ_e.
- **Zgodność ekspertów**: τ Kendalla między rankingami ekspertów i względem rankingu grupy.

Plan rankingowy to P najwyżej ocenionych lokalizacji spełniających te same ograniczenia co MILP (limit nakładu, scenariusz, limit klasy C).

- **Test dominacji**:
  1. Dla planu rankingowego o nakładzie e i minimalnym udziale dzielnicy z rozwiązujemy MILP: max f1 przy tym samym P, f3 ≤ e i f2 ≥ z.
  2. Jeśli MILP obejmuje więcej mieszkańców, plan rankingowy jest zdominowany w sensie Pareto.

  Wynik: 88 ze 144 planów jest zdominowanych (`reports/exports/real/porownanie_mcda.csv`).
- **Wrażliwość na skład grupy** (3 km, P = 3, S1 i S3): każda grupa osobno i grupa bez jednej z nich. Plan jak dla całej grupy w 23 z 36 konfiguracji; samo miasto wybrałoby duży parking w Dębnikach (klasa C), operator sieci przesuwa plan ku lokalizacjom przy sieci SN (`eksperci_wrazliwosc.csv`).

## Inne założenia

- Komórka GUS należy do miasta i dzielnicy według położenia centroidu. Komórki graniczne są raportowane w manifeście.
- Odległość komórki od parkingu to suma trzech odcinków: dojazd komórki do grafu, droga po grafie skierowanym i dojazd od grafu do wjazdu lub poligonu parkingu.
  - Liczona jest tylko w głównej silnie spójnej składowej.
  - Graf i stacje bazowe obejmują bufor 5 km wokół miasta.
  - Komórki, których nie da się przypiąć w promieniu 400 m, są pomijane i raportowane.
- Parkingi z OSM muszą być publiczne (`access` = `yes`, `public`, `permissive` albo brak tagu) i duże: co najmniej 80 miejsc, a przy braku pojemności co najmniej 2500 m². Brak tagu nie dowodzi, że parking jest publiczny: dotyczy to np. parkingów centrów handlowych, których statusu nie zweryfikowano.
- Do sieci stacji z OSM zaliczane są stacje ładowania z dostępem `yes`, `public`, `permissive`, `customers`, `destination` albo bez tagu. Pomijane są stacje z `motorcar=no`. Typ gniazd bywa w OSM nieopisany, więc część stacji DC mogła zostać uznana za AC.
- Kandydat jest rozbudową, jeśli według BIP ma urządzenia albo w promieniu 120 m stoi dowolna stacja (AC lub DC).

## Źródła

### Dane

| źródło | adres | pozyskano |
|---|---|---|
| GUS – NSP 2021, siatka 250 m | https://geo.stat.gov.pl/atom-web/atom/GRID | 2026-12-07 |
| OpenStreetMap (Geofabrik, małopolskie) | https://download.geofabrik.de/europe/poland/malopolskie/ | 2026-12-07 |
| ZTP Kraków – parkingi P+R (ArcGIS) | https://services-eu1.arcgis.com/svTzSt3AvH7sK6q9/arcgis/rest/services/Park_and_Ride/FeatureServer/0 | 2026-12-07 |
| BIP Kraków – opis przedmiotu zamówienia (zid=592987) | https://www.bip.krakow.pl/plik.php?mode=shw&new=t&wer=0&zid=592987 | 2026-12-07 |
| MSIP Kraków – granice dzielnic (zbiór 1483) | https://msip.krakow.pl/dataset/1483 | 2026-12-07 |
| TAURON Dystrybucja – mapa dostępnych mocy | https://dostepnemoce.tauron-dystrybucja.pl/#mapa | 2026-12-14 |
| TAURON Dystrybucja – procedura przyłączenia | https://www.tauron-dystrybucja.pl/przylaczenie-do-sieci/wniosek-online | 2026-12-07 |
| EIPA (UDT) – nie pozyskano, importer gotowy | https://eipa.udt.gov.pl/reader/docs | – |
| GESUT (Geoportal: KIUT GUGiK → MSIP Kraków), GetFeatureInfo | https://integracja.gugik.gov.pl/cgi-bin/KrajowaIntegracjaUzbrojeniaTerenu → https://geodezja.eco.um.krakow.pl/cgi-bin/krakow-gesut | 2026-12-21 |
| BDOT10k (GUGiK, Geoportal), GeoParquet: OT_BUIT_P, OT_SULN_L | https://opendata.geoportal.gov.pl/bdot10k/schemat2021/GeoParquet/ | 2026-12-21 |
| OpenStreetMap – Overpass API (obiekty `power=*`) | https://overpass-api.de/api/interpreter | 2026-12-21 |

Pełny rejestr (licencje, format, pola, sposób importu): [data/data_registry.csv](../data/data_registry.csv).

### Literatura

- Church R., ReVelle C. (1974). The maximal covering location problem. *Papers of the Regional Science Association* 32(1), 101–118. doi:10.1007/BF01942293
- Mavrotas G. (2009). Effective implementation of the ε-constraint method in multi-objective mathematical programming problems. *Applied Mathematics and Computation* 213(2), 455–465. doi:10.1016/j.amc.2009.03.037
- Roy B. (1978). ELECTRE III: Un algorithme de classements fondé sur une représentation floue des préférences en présence de critères multiples. *Cahiers du CERO* 20(1), 3–24.
- Figueira J., Mousseau V., Roy B. (2005). ELECTRE Methods. W: *Multiple Criteria Decision Analysis: State of the Art Surveys*, Springer, 133–153.
- Leyva-López J. C., Fernández-González E. (2003). A new method for group decision support based on ELECTRE III methodology. *European Journal of Operational Research* 148(1), 14–27.
- Skulimowski A. M. J. (1996). Decision Support Systems Based on Reference Sets. *Monografie AGH* t. 40, Kraków.
- Skulimowski A. M. J. (1997). Methods of Multicriteria Decision Support Based on Reference Sets. W: *Advances in Multiple Objective and Goal Programming*, LNEMS 455, Springer, 282–290.
- Soczówka P., Lasota M., Franke P., Żochowska R. (2024). Method of determining new locations for electric vehicle charging stations using GIS tools. *Energies* 17(18), 4546. doi:10.3390/en17184546
- Kłos M. J., Sierpiński G. (2023). Siting of electric vehicle charging stations method addressing area potential and increasing their accessibility. *Journal of Transport Geography* 109, 103601. doi:10.1016/j.jtrangeo.2023.103601
- Janjić A., Velimirović L., Velimirović J., Vranić P. (2021). Estimating the optimal number and locations of electric vehicle charging stations: the application of multi-criteria p-median methodology. *Transportation Planning and Technology* 44(8), 827–842. doi:10.1080/03081060.2021.1992177
- Battapothula G., Yammani C., Maheswarapu S. (2019). Multi-objective simultaneous optimal planning of electrical vehicle fast charging stations and DGs in distribution system. *Journal of Modern Power Systems and Clean Energy* 7(4), 923–934. doi:10.1007/s40565-018-0493-2
- Huangfu Q., Hall J. A. J. (2018). Parallelizing the dual revised simplex method. *Mathematical Programming Computation* 10(1), 119–142. doi:10.1007/s12532-017-0130-5 (solver HiGHS)
- Boeing G. (2017). OSMnx: New methods for acquiring, constructing, analyzing, and visualizing complex street networks. *Computers, Environment and Urban Systems* 65, 126–139. doi:10.1016/j.compenvurbsys.2017.05.004
