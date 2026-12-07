# Scenariusz nagrania (ok. 4 min)

**Przygotowanie**

- Uruchom `streamlit run app/streamlit_app.py` i ustaw okno na 1600×1000.
- Wybierz zbiór „Dane rzeczywiste”, próg 1,5 km, P = 3, bez limitu nakładu, scenariusz S1.
- Nagrywaj ekranem systemowym (np. QuickTime). Automatyczny przebieg bez głosu zapisano jako `reports/screenshots/video/nagranie_aplikacji_e2e.webm`; tworzy go `python scripts/e2e_check.py --video`.

| czas | ekran | akcja | komentarz lektora |
|---|---|---|---|
| 0:00 | nagłówek, plakietka „Dane rzeczywiste” | – | „Narzędzie wspiera wybór lokalizacji nowych stacji AC na parkingach w Krakowie. Sieć istniejąca to stan bazowy.” |
| 0:15 | panel boczny | pokaż próg, P, limit, scenariusz | „Decydent ustawia promień dojazdu, liczbę inwestycji, limit nakładu i sposób traktowania niepewności przyłączeniowej.” |
| 0:35 | **Mapa i rekomendacja** | najechać na zieloną komórkę i pomarańczowy punkt | „Zielone komórki to mieszkańcy nowo objęci zasięgiem; niebieskie punkty to stacje istniejące.” |
| 0:55 | mapa → klik w kandydata | otwiera się karta parkingu | „Karta pokazuje źródła, klasę screeningu i przyrost. Przy rozbudowie bez przyrostu widać komunikat, że zmienia się liczba punktów, a nie pokrycie.” |
| 1:20 | panel boczny: scenariusz **S1 → S3** | zmiana scenariusza | „Gdy dopuszczamy tylko lokalizacje z udokumentowaną infrastrukturą, liczba nowo objętych spada z 18 868 do 11 350.” |
| 1:45 | **Porównanie planów** | tabela scenariuszy, wykres dzielnic | „Tu widać, które ograniczenia są wspólne, a które wynikają ze scenariusza, oraz zmiany w dzielnicach.” |
| 2:15 | **Front Pareto** (S1, P = 5) | klik w punkt z wyższym min. udziałem | „Front ε-ograniczeń pokazuje kompromis: parking na Wzgórzach Krzesławickich poprawia najsłabszą dzielnicę kosztem około 1,2 tys. objętych.” |
| 2:45 | przycisk „Pokaż wybrane rozwiązanie na mapie” → Mapa | mapa z rozwiązaniem z frontu | „Wybrane rozwiązanie z frontu trafia na mapę i do eksportu.” |
| 3:05 | **Dane i metodologia** | rozwiń manifest i rejestr | „Każdy etap potoku ma liczebności, a rejestr opisuje źródła. EIPA nie została pozyskana, GESUT był niedostępny.” |
| 3:30 | **Eksport** | pobierz CSV i GeoJSON | „Eksport zawiera metryki i etykietę zbioru danych.” |
| 3:45 | przełącznik „Podkład mapowy” off; zbiór DEMO | – | „Bez podkładu dane pozostają widoczne. Tryb DEMO jest wyraźnie oznaczony jako syntetyczny.” |
