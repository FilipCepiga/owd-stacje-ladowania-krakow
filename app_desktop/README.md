# EV Siting Lab · Kraków – aplikacja okienkowa

Lokalna aplikacja na macOS (działa też na Windows/Linux), otwierana we własnym oknie systemowym, bez przeglądarki
i bez serwera. Interfejs: HTML/CSS/JS w systemowym silniku WebKit (pywebview). Obliczenia: ten sam kod
co w wersji Streamlit (`src/ev_krakow` przez `app/services.py`).

## Uruchomienie

```bash
.venv/bin/pip install pywebview          # jednorazowo (na macOS instaluje też pyobjc)
.venv/bin/python app_desktop/main.py     # --debug otwiera inspektor WebKit
```

Wymagane są przetworzone dane w `data/processed/` (`python -m ev_krakow demo` albo `python -m ev_krakow preprocess`),
tak jak dla wersji Streamlit.

## Co jest w oknie

| Element | Zawartość |
|---|---|
| Panel boczny | zbiór danych, próg dojazdu, liczba inwestycji, limit nakładu, scenariusz energetyczny (S0–S3, własny), metoda (MILP leksykograficzny, jednocelowy, suma ważona z wagami, zachłanna), ε, skala nakładu, wymuś/wyklucz, limit czasu solvera |
| Pasek KPI | nowo objęci, pokrycie, najsłabsza dzielnica, nakład, klasa C – ze zmianą względem poprzedniego przebiegu |
| Mapa | siatka GUS 250 m (ludność, zasięg bazowy, nowo objęte), dzielnice, stacje, kandydaci, numerowane rekomendacje; karta parkingu z przyciskami Wymuś/Wyklucz; udział w zasięgu per dzielnica |
| Laboratorium | porównanie metod (+ enumeracja), wrażliwość na żywo (P, limit, próg, ε, waga równości), historia przebiegów z przywracaniem |
| Scenariusze | wpływ screeningu energetycznego, udział w zasięgu w dzielnicach (baza / przyrost / plan S0) |
| Front Pareto | front ε-ograniczeń; klik w punkt pokazuje plan na mapie |
| Dane | etapy przetwarzania, ograniczenia danych, rejestr źródeł, karty screeningu |
| Eksport | CSV/GeoJSON przez systemowe okno „Zapisz jako” |

Motyw ciemny/jasny – przycisk w prawym górnym rogu (zapamiętywany).

## Podkład mapowy

Wektorowe style CARTO (Dark Matter / Positron, dane © OpenStreetMap) pobierane z sieci. Bez internetu mapa pokazuje
same warstwy danych na jednolitym tle – obliczenia działają w pełni offline. Biblioteka MapLibre GL JS (BSD-3)
jest dołączona lokalnie w `ui/vendor/`.

## Pliki

* `main.py` – okno pywebview (na macOS przezroczysty pasek tytułu),
* `backend.py` – API wywoływane z interfejsu; tłumaczy parametry na `services.Params`,
* `ui/index.html`, `ui/app.css`, `ui/app.js`, `ui/charts.js` – interfejs i wykresy SVG.

## Testy

```bash
.venv/bin/python -m pytest tests/test_desktop_backend.py      # backend (bez okna)
.venv/bin/python scripts/desktop_ui_check.py [katalog]         # interfejs w Chrome (Playwright) + zrzuty ekranu
```
