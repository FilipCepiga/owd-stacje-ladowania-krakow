"""Widok: Eksport wyników (CSV, GeoJSON)."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import services as sv


def show(p: sv.Params, sol, source_note: str) -> None:
    lab = sv.label(p.dataset)
    meta = {"zbior_danych": lab, "wygenerowano": dt.datetime.now().isoformat(timespec="seconds"),
            "prog_m": p.threshold, "scenariusz": p.scenario, "P": p.P,
            "budzet_pkt": p.budget if p.budget is not None else "brak", "warianty": list(p.variants),
            "metoda": sol.method, "status": sol.status,
            "eps_min_udzial": p.min_share if p.min_share is not None else "brak",
            "wagi_suma_wazona": list(p.weights) if p.method == "Suma ważona (MILP)" else "nie dotyczy",
            "skala_nakladu": dict(p.effort_pts) if p.effort_pts else "konfiguracja",
            "scenariusz_wlasny": list(p.custom_scenario) if p.custom_scenario else "nie dotyczy",
            "wymuszone": list(p.force), "wykluczone": list(p.exclude), "zrodlo_rozwiazania": source_note,
            "nowo_objeci": round(sol.new_covered), "pokrycie_calkowite": round(sol.total_covered_share, 5),
            "min_udzial_dzielnicy": round(sol.min_share, 5), "najslabsza_dzielnica": sol.worst_district,
            "naklad_pkt": sol.effort, "niezweryfikowane_C": sol.n_unverified}
    st.markdown("#### Eksport bieżącego rozwiązania")
    st.caption(f"Zbiór: **{lab}** · źródło rozwiązania: {source_note}")
    t = sv.selection_table(p.dataset, sol)
    t.insert(0, "zbior_danych", lab)
    st.dataframe(t, hide_index=True, use_container_width=True)
    m = pd.DataFrame([meta])
    d = sv.district_table(p, sol)
    d.insert(0, "zbior_danych", lab)
    stamp = f"{p.dataset}_{p.scenario}_R{p.threshold}_P{p.P}"
    c1, c2, c3, c4 = st.columns(4)
    c1.download_button("⬇ Lokalizacje (CSV)", t.to_csv(index=False).encode("utf-8"),
                       f"lokalizacje_{stamp}.csv", "text/csv", use_container_width=True)
    c2.download_button("⬇ Metryki (CSV)", m.to_csv(index=False).encode("utf-8"),
                       f"metryki_{stamp}.csv", "text/csv", use_container_width=True)
    c3.download_button("⬇ Dzielnice (CSV)", d.to_csv(index=False).encode("utf-8"),
                       f"dzielnice_{stamp}.csv", "text/csv", use_container_width=True)
    c4.download_button("⬇ Lokalizacje (GeoJSON)", sv.geojson_selection(p.dataset, sol, meta).encode("utf-8"),
                       f"lokalizacje_{stamp}.geojson", "application/geo+json", use_container_width=True)
    st.markdown("##### Metryki")
    st.json(meta)
