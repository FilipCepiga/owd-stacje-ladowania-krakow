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
  - w promieniu 100 m jest udokumentowana infrastruktura: istniejące przyłącze ładowarek wg BIP lub OSM, `power=transformer` w OSM albo `power=substation` typu `minor_distribution` lub bez typu (podstacje trakcyjne i przemysłowe są wykluczone);
  - najbliższy GPZ ma wolną moc SN > 0 MW (próg `screening.gpz_min_mw`).
- **C** – brak danych o infrastrukturze lokalnej **albo** GPZ z 0 MW. Lokalizacja z istniejącym przyłączem przy GPZ bez wolnej mocy też trafia do klasy C.

Wynik na danych rzeczywistych: A = 0, B = 20, C = 20. Przy GPZ z 0 MW leży 5 kandydatów (Ruczaj ×2, Rybitwy ×2, Korabniki).

**Czego nie robimy:**

- Nie wyznaczamy mocy w kW na parkingu z mocy GPZ ani z odległości od kabla lub transformatora. MW w GPZ to zasób wspólny dla wszystkich odbiorców. Służy tylko jako warunek kwalifikacyjny „GPZ ma jakikolwiek zapas”.
- Brak danych to nie zero: klasę C obsługują scenariusze.
- Sieci lokalnej nN/SN (GESUT, Geoportal/KIUT) nie inwentaryzujemy automatycznie: wymagałoby to ponad 150 zapytań WMS na parking. Trzeba ją sprawdzić ręcznie razem z warunkami przyłączenia.

## Scenariusze energetyczne

| id | wpływ |
|---|---|
| S0_ignoruj | nakład = instalacja; limit klasy A obowiązuje |
| S1_naklad | + składnik przyłączeniowy wg klasy |
| S2_limit_niezweryfikowanych | S1 + co najwyżej 1 lokalizacja klasy C |
| S3_tylko_udokumentowane | S1 + wykluczenie klasy C (także GPZ bez wolnej mocy); domyślny w aplikacji |

## Metody rankingowe (TOPSIS, UTA) i test dominacji

Dla porównania z modelem pokrycia każdą lokalizację ocenia się **osobno** według trzech kryteriów:

- g1 – mieszkańcy objęci przez sam parking (max);
- g2 – udział najsłabszej dzielnicy z samym parkingiem (max);
- g3 – nakład (min).

Plan rankingowy to P najwyżej ocenionych lokalizacji spełniających te same ograniczenia co MILP (limit nakładu, scenariusz, limit klasy C).

- **TOPSIS**: normalizacja wektorowa, wagi 0,5 / 0,3 / 0,2 (`mcda.topsis_weights`). W aplikacji można je zmieniać.
- **UTA\***: program liniowy (HiGHS) z przedziałowo liniowymi użytecznościami cząstkowymi, 3 przedziały na kryterium (`mcda.uta_segments`). Odtwarza ranking referencyjny 6 lokalizacji (`mcda.uta_reference`).
  - **Ranking referencyjny jest ilustracyjny.** Ułożył go zespół, nie rzeczywisty decydent. Przed użyciem w decyzji trzeba go zastąpić.
  - Błąd dopasowania: 0 przy 3 km, najwyżej 0,118 przy 5 km.
- **Test dominacji**:
  1. Dla planu rankingowego o nakładzie e i minimalnym udziale dzielnicy z rozwiązujemy MILP: max f1 przy tym samym P, f3 ≤ e i f2 ≥ z.
  2. Jeśli MILP obejmuje więcej mieszkańców, plan rankingowy jest zdominowany w sensie Pareto.

  Wynik: 91 ze 144 planów jest zdominowanych (`reports/exports/real/porownanie_mcda.csv`).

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
| GESUT (KIUT, GUGiK) – nieużyty w modelu | https://integracja.gugik.gov.pl/cgi-bin/KrajowaIntegracjaUzbrojeniaTerenu | 2026-12-14 |

Pełny rejestr (licencje, format, pola, sposób importu): [data/data_registry.csv](../data/data_registry.csv).

### Literatura

- Church R., ReVelle C. (1974). The maximal covering location problem. *Papers of the Regional Science Association* 32(1), 101–118. doi:10.1007/BF01942293
- Mavrotas G. (2009). Effective implementation of the ε-constraint method in multi-objective mathematical programming problems. *Applied Mathematics and Computation* 213(2), 455–465. doi:10.1016/j.amc.2009.03.037
- Hwang C.-L., Yoon K. (1981). *Multiple Attribute Decision Making: Methods and Applications*. Springer. (TOPSIS)
- Siskos Y., Yannacopoulos D. (1985). UTASTAR: An ordinal regression method for building additive value functions. *Investigação Operacional* 5(1), 39–53.
- Soczówka P., Lasota M., Franke P., Żochowska R. (2024). Method of determining new locations for electric vehicle charging stations using GIS tools. *Energies* 17(18), 4546. doi:10.3390/en17184546
- Kłos M. J., Sierpiński G. (2023). Siting of electric vehicle charging stations method addressing area potential and increasing their accessibility. *Journal of Transport Geography* 109, 103601. doi:10.1016/j.jtrangeo.2023.103601
- Janjić A., Velimirović L., Velimirović J., Vranić P. (2021). Estimating the optimal number and locations of electric vehicle charging stations: the application of multi-criteria p-median methodology. *Transportation Planning and Technology* 44(8), 827–842. doi:10.1080/03081060.2021.1992177
- Battapothula G., Yammani C., Maheswarapu S. (2019). Multi-objective simultaneous optimal planning of electrical vehicle fast charging stations and DGs in distribution system. *Journal of Modern Power Systems and Clean Energy* 7(4), 923–934. doi:10.1007/s40565-018-0493-2
- Huangfu Q., Hall J. A. J. (2018). Parallelizing the dual revised simplex method. *Mathematical Programming Computation* 10(1), 119–142. doi:10.1007/s12532-017-0130-5 (solver HiGHS)
- Boeing G. (2017). OSMnx: New methods for acquiring, constructing, analyzing, and visualizing complex street networks. *Computers, Environment and Urban Systems* 65, 126–139. doi:10.1016/j.compenvurbsys.2017.05.004
