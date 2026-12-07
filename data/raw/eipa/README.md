# EIPA – pobieranie ręczne

Pliki z Ewidencji Infrastruktury Paliw Alternatywnych (UDT) są udostępniane po rejestracji (https://eipa.udt.gov.pl/reader/docs). Projekt **nie automatyzuje logowania** i nie przechowuje danych dostępowych.

1. Zaloguj się w przeglądarce i pobierz pliki JSON: `pool.json`, `station.json`, `point.json`, a opcjonalnie także `dynamic.json`, `dictionary.json` i `operator.json`.
2. Sprawdź i skopiuj pliki:
   ```bash
   ev-krakow import-eipa ~/Pobrane/eipa --copy
   ```
   Importer sprawdza strukturę `{"data": [...]}`, obecność wymaganych pól oraz typ stacji (do analizy brane są tylko stacje typu E). Wypisuje też raport, w tym punkty bez stacji.
3. Uruchom `ev-krakow preprocess`. Gdy `station.json` jest obecny, sieć bazowa jest budowana z EIPA, a nie z OSM (`baseline.prefer: eipa`).

Na dzień 2026-12-07 ten katalog jest pusty: **dane EIPA nie zostały pozyskane**.
