"""Widok: Dane i metodologia."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import services as sv


def show(p: sv.Params) -> None:
    P = sv.processed(p.dataset)
    m = P.manifest
    st.markdown(f"#### Wersja danych: {m['etykieta']}")
    st.caption(f"Przetworzono: {m['utworzono']} · konfiguracja: configs/{'demo' if p.dataset == 'demo' else 'default'}.yaml")
    if p.dataset == "real":
        st.markdown("""
**Status aktualności i ograniczenia (stan na dzień pozyskania 2026-12-07)**

* **Sieć bazowa:** brak lokalnego wyciągu EIPA (dostęp po rejestracji). Istniejące stacje pochodzą zastępczo z OSM
  (`amenity=charging_station`, ODbL) i z dokumentacji BIP (P+R, dokument zamówienia z 2025-07 – źródło historyczne).
  Po umieszczeniu plików EIPA w `data/raw/eipa/` pipeline użyje EIPA automatycznie.
* **Ludność:** NSP 2021 (stan 31.03.2021). Liczba mieszkańców jest wagą dostępności – nie szacujemy liczby
  właścicieli EV ani sesji ładowania.
* **Odległość:** po drogach przejezdnych OSM (graf skierowany, bufor 3 km wokół granicy), od centroidu komórki
  do węzła przy parkingu; bez czasu przejazdu, natężenia ruchu i ograniczeń skrętów.
* **Zasilanie:** brak potwierdzonych limitów mocy (klasa A) dla parkingów w danych rzeczywistych; klasa B oznacza
  udokumentowaną obecność infrastruktury (istniejące przyłącze ładowarek wg BIP lub stacja SN/nN w OSM), nie dostępną moc.
  GESUT WMS był niedostępny w dniu pozyskania. Brak danych nie jest traktowany jako zerowa moc.
* **Nakład:** jawna skala punktowa (nie złotówki): instalacja 2×11 kW = 10 pkt, 2×22 kW = 13 pkt, rozbudowa −3,
  składnik przyłączeniowy A/B/C = 1/3/5 pkt (tylko w scenariuszach S1–S3). Kalibracja: patrz README i raport.
""")
    st.markdown("##### Scenariusze energetyczne")
    sc = pd.DataFrame([{"id": k, "nazwa": v["label"], "opis": v["description"]}
                       for k, v in sv.settings(p.dataset)["energy_scenarios"].items()])
    st.dataframe(sc, hide_index=True, use_container_width=True)
    st.markdown("##### Manifest przetwarzania (liczebności przed i po etapach)")
    for e in m["etapy"]:
        with st.expander(f"Etap {e['etap']}: {e['nazwa']}  ·  {e['czas_s']} s"):
            st.json(e["liczebnosci"])
            if e.get("uwagi"):
                st.caption(e["uwagi"])
    st.markdown("##### Rejestr danych")
    st.dataframe(sv.registry(), hide_index=True, use_container_width=True)
    st.markdown("##### Karty screeningu elektroenergetycznego")
    st.dataframe(P.cards, hide_index=True, use_container_width=True)
    summ = sv.experiments_summary(p.dataset)
    if summ:
        st.markdown("##### Ostatni przebieg eksperymentów")
        st.json(summ)
