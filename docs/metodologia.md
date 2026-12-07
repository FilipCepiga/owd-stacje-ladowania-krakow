# Metodologia – założenia, które nie wynikają z danych

Ten plik zbiera wszystkie decyzje modelowe, które są **założeniami**. Pełny opis znajduje się w raporcie (`reports/tex/raport.pdf`).

## Skala nakładu (punkty, nie złotówki)

| składnik | punkty | uzasadnienie |
|---|---|---|
| instalacja 2×11 kW AC | 10 | jednostka odniesienia |
| instalacja 2×22 kW AC | 13 | cięższe okablowanie i zabezpieczenia (≈ +30%); tylko analiza wrażliwości |
| rozbudowa parkingu z urządzeniami | −3 | istniejące przyłącze i trasy kablowe |
| przyłączenie, klasa A | +1 | moc potwierdzona – formalności minimalne |
| przyłączenie, klasa B | +3 | infrastruktura udokumentowana w otoczeniu, warunki nieznane |
| przyłączenie, klasa C | +5 | brak danych – najwyższa niepewność proceduralna |

**Kalibracja.** Proporcje dobrano tak, by:

1. różnica między klasami (B→C: 2 pkt) była wyraźnie mniejsza niż koszt kolejnej inwestycji (10 pkt). Screening ma więc rozstrzygać między podobnymi lokalizacjami, a nie dominować nad pokryciem;
2. rozbudowa była tańsza od nowej instalacji, ale nigdy darmowa.

Wartości są zapisane w `configs/default.yaml` (`variants`, `effort`) i można je zmieniać bez dotykania kodu. Kalibracja z kosztorysów wymagałaby danych przetargowych, których nie zebrano. Wpływ samego składnika przyłączeniowego pokazuje porównanie S0 z S1.

## Screening przyłączeniowy

- **A** – potwierdzona dodatkowa moc w kW, wpisana w karcie ze źródłem (np. warunki przyłączenia). Działa jako twarde ograniczenie wariantu.
- **B** – w promieniu 100 m znajduje się udokumentowana infrastruktura:
  - istniejące przyłącze ładowarek wg BIP;
  - `power=transformer` w OSM;
  - `power=substation` typu `minor_distribution` lub bez typu.

  Podstacje trakcyjne, przemysłowe i GPZ są wykluczone.
- **C** – brak danych.

**Nie wyznaczamy mocy w kW** na podstawie odległości od kabla lub transformatora ani z mocy GPZ (mapa TAURON). Brak danych to nie zero: klasę C obsługują scenariusze.

## Scenariusze energetyczne

| id | wpływ |
|---|---|
| S0_ignoruj | nakład = instalacja; limit klasy A obowiązuje |
| S1_naklad | + składnik przyłączeniowy wg klasy |
| S2_limit_niezweryfikowanych | S1 + co najwyżej 1 lokalizacja klasy C |
| S3_tylko_udokumentowane | S1 + wykluczenie klasy C |

## Inne założenia

- Komórka GUS należy do miasta i dzielnicy według położenia centroidu. Komórki graniczne są raportowane w manifeście.
- Odległość komórki od parkingu to suma trzech odcinków: dojazd komórki do grafu, droga po grafie skierowanym i dojazd od grafu do wjazdu lub poligonu parkingu. Liczona jest tylko w głównej silnie spójnej składowej. Komórki, których nie da się przypiąć w promieniu 400 m, są pomijane i raportowane.
- Parkingi z OSM muszą być publiczne (`access` = `yes`, `public`, `permissive` albo brak tagu) i duże: co najmniej 80 miejsc, a przy braku pojemności co najmniej 2500 m². Brak tagu nie dowodzi, że parking jest publiczny: dotyczy to np. parkingów centrów handlowych, których statusu nie zweryfikowano.
- Do sieci bazowej z OSM zaliczane są stacje ładowania z dostępem `yes`, `public`, `permissive`, `customers`, `destination` albo bez tagu. Pomijane są stacje z `motorcar=no`.
- Kandydat jest rozbudową, jeśli według BIP ma urządzenia albo w promieniu 120 m stoi stacja bazowa.
