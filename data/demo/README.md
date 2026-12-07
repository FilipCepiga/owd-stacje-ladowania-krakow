# DEMO – dane syntetyczne

**Te dane nie przedstawiają rzeczywistości.** Generuje je `ev-krakow demo` (`src/ev_krakow/demo.py`) wyłącznie po to, by pokazać działanie narzędzia i przetestować potok. Zawartość:

- siatka 20×20 komórek po 250 m z 4 dzielnicami „DEMO …”;
- jedna komórka z wartością ukrytą (traktowaną jako brak danych) i dwie komórki zerowe;
- sieć ulic z odcinkiem jednokierunkowym i barierą;
- 3 stacje bazowe i 12 kandydatów DEMO_P01…P12:
  - P01 to rozbudowa z zerowym przyrostem;
  - P02 i P03 mają potwierdzoną moc (klasa A), przy czym P03 ma 22 kW, co blokuje wariant 2×22 kW.

Każdy eksport i wykres z tego zbioru ma etykietę „DEMO – dane syntetyczne”.
