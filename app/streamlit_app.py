"""Aplikacja Streamlit: ``streamlit run app/streamlit_app.py``."""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

st.set_page_config(page_title="Stacje ładowania EV – Kraków", page_icon="⚡", layout="wide",
                   initial_sidebar_state="expanded")

import services as sv  # noqa: E402
from views import compare_view, export_view, map_view, method_view, pareto_view  # noqa: E402
from views.common import header  # noqa: E402

avail = sv.available_datasets()

with st.sidebar:
    st.markdown("### ⚙️ Parametry analizy")
    opts = [k for k in sv.DATASETS if avail[k]]
    if not opts:
        st.error("Brak przetworzonych danych. Uruchom `python -m ev_krakow demo` lub `python -m ev_krakow preprocess`.")
        st.stop()
    dataset = st.radio("Zbiór danych", opts, format_func=lambda k: sv.DATASETS[k][1],
                       help="DEMO = dane syntetyczne do prezentacji. Dane rzeczywiste wymagają wcześniejszego preprocessingu.")
    for k in sv.DATASETS:
        if not avail[k]:
            st.caption(f"Niedostępne: {sv.DATASETS[k][1]} (brak plików w data/processed)")
    s = sv.settings(dataset)
    st.markdown("**Dostępność**")
    threshold = st.segmented_control("Próg dojazdu po drogach", s["coverage"]["thresholds_m"],
                                     default=s["coverage"]["default_threshold_m"],
                                     format_func=lambda v: f"{v / 1000:g} km") or s["coverage"]["default_threshold_m"]
    st.markdown("**Inwestycje**")
    P = st.slider("Liczba nowych inwestycji (maks.)", 1, 8, 3)
    use_budget = st.toggle("Limit nakładu", value=False)
    budget = st.slider("Dopuszczalny nakład [pkt]", 10, 120, 40, step=5, disabled=not use_budget) if use_budget else None
    st.markdown("**Zasilanie**")
    scen_ids = list(s["energy_scenarios"])
    scenario = st.selectbox("Scenariusz energetyczny", scen_ids, index=1,
                            format_func=lambda k: f"{k.split('_')[0]} · {s.scenario(k)['label']}")
    st.caption(s.scenario(scenario)["description"])
    vlabels = {v["id"]: v["label"] for v in s["variants"]}
    if s["experiments"].get("variant_sensitivity"):
        variants = st.multiselect("Warianty stacji", list(vlabels), default=s["base_variants"],
                                  format_func=lambda v: vlabels[v]) or s["base_variants"]
    else:
        variants = s["base_variants"]
        st.caption(f"Wariant stacji: {', '.join(vlabels[v] for v in variants)} (2×22 kW tylko w DEMO – w danych "
                   f"rzeczywistych brak danych odróżniających warianty).")
    method = st.radio("Metoda", ["MILP (leksykograficzny)", "MILP jednocelowy", "zachłanny"],
                      help="Leksykograficznie: max nowe pokrycie → max najsłabsza dzielnica → min nakład.")

params = sv.Params(dataset, int(threshold), scenario, int(P), float(budget) if budget is not None else None,
                   tuple(variants), method)
header(dataset, sv.label(dataset))

sol = sv.solve(params)
active_note, source_note = None, f"{method} (panel boczny)"
fp = st.session_state.get("front_pick")
if fp and fp["key"] == pareto_view.front_key(params):
    f, _ = sv.front(dataset, params.threshold, scenario, params.P, params.variants)
    if fp["idx"] < len(f):
        sol = f[fp["idx"]]
        source_note = f"front ε-ograniczeń, rozwiązanie nr {fp['idx'] + 1}"
        active_note = (f"Pokazywane jest rozwiązanie nr {fp['idx'] + 1} z frontu Pareto (zakładka „Front Pareto”). "
                       f"Panel boczny: limit nakładu nie dotyczy tego rozwiązania.")

with st.sidebar:
    st.markdown("---")
    st.markdown("**Status obliczeń**")
    st.write(f"{'✅' if sol.status == 'optimal' else '⚠️'} {sol.message}")
    st.caption(f"Źródło rozwiązania: {source_note}\n\nZbiór: {sv.label(dataset)}")
    inst = sv.instance(dataset, params.threshold, scenario, params.variants)
    st.caption(f"Instancja: {inst.meta['n_cells_relevant']} komórek do objęcia, {inst.meta['n_options']} opcji.")

tabs = st.tabs(["🗺️ Mapa i rekomendacja", "⚖️ Porównanie planów", "📈 Front Pareto", "📚 Dane i metodologia", "⬇️ Eksport"])
with tabs[0]:
    map_view.show(params, sol, active_note)
with tabs[1]:
    compare_view.show(params, sol)
with tabs[2]:
    pareto_view.show(params)
with tabs[3]:
    method_view.show(params)
with tabs[4]:
    export_view.show(params, sol, source_note)
