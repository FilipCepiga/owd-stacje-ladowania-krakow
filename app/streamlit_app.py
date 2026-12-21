"""Aplikacja Streamlit: ``streamlit run app/streamlit_app.py``.

Każda zmiana w panelu bocznym przelicza model (MILP rozwiązuje się w ułamku sekundy); pasek wyników nad
zakładkami pokazuje zmianę względem poprzedniego przebiegu, a zakładka „Laboratorium” – porównanie metod,
wrażliwość na żywo i historię przebiegów.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

st.set_page_config(page_title="Stacje ładowania EV – Kraków", page_icon="⚡", layout="wide",
                   initial_sidebar_state="expanded")

import services as sv  # noqa: E402
from views import compare_view, export_view, lab_view, map_view, method_view, pareto_view  # noqa: E402
from views.common import fmt_int, fmt_pct, header, kpi, status_box  # noqa: E402

ss = st.session_state
avail = sv.available_datasets()


def init(key: str, value) -> None:
    """Wartość domyślna widżetu przez session_state (pozwala przywracać przebiegi z historii)."""
    if key not in ss:
        ss[key] = value


def reset_effort(dataset: str) -> None:
    for k, v in sv.default_effort(dataset).items():
        ss[f"e_{k}"] = v


with st.sidebar:
    st.markdown("### ⚙️ Parametry analizy")
    st.caption("Każda zmiana od razu przelicza rekomendację.")
    opts = [k for k in sv.DATASETS if avail[k]]
    if not opts:
        st.error("Brak przetworzonych danych. Uruchom `python -m ev_krakow demo` lub `python -m ev_krakow preprocess`.")
        st.stop()
    init("ds", opts[0])
    if ss["ds"] not in opts:
        ss["ds"] = opts[0]
    dataset = st.radio("Zbiór danych", opts, key="ds", format_func=lambda k: sv.DATASETS[k][1],
                       help="DEMO = dane syntetyczne do prezentacji. Dane rzeczywiste wymagają wcześniejszego preprocessingu.")
    for k in sv.DATASETS:
        if not avail[k]:
            st.caption(f"Niedostępne: {sv.DATASETS[k][1]} (brak plików w data/processed)")
    s = sv.settings(dataset)
    ids = sv.candidates_table(dataset)["cand_id"].tolist()
    names = sv.candidates_table(dataset).set_index("cand_id")["name"].to_dict()

    # ---------------------------------------------------------------- dostępność
    st.markdown("**Dostępność**")
    rmax = int(max(s["coverage"]["thresholds_m"]))
    init("thr", int(s["coverage"]["default_threshold_m"]))
    threshold = st.select_slider("Próg dojazdu po drogach", options=list(range(500, rmax + 1, 100)), key="thr",
                                 format_func=lambda v: f"{v / 1000:g} km",
                                 help=f"Macierz odległości policzono do {rmax / 1000:g} km, więc każdy próg do tej "
                                      f"wartości liczy się bez ponownego preprocessingu.")

    # ---------------------------------------------------------------- inwestycje
    st.markdown("**Inwestycje**")
    init("P", 3)
    P = st.slider("Liczba nowych inwestycji (maks.)", 1, 10, key="P")
    init("use_budget", False)
    init("budget", 40)
    use_budget = st.toggle("Limit nakładu", key="use_budget")
    budget = st.slider("Dopuszczalny nakład [pkt]", 5, 150, step=1, key="budget") if use_budget else None

    # ---------------------------------------------------------------- zasilanie
    st.markdown("**Zasilanie**")
    scen_ids = list(s["energy_scenarios"]) + [sv.CUSTOM]
    init("scen", "S1_naklad")
    scenario = st.selectbox("Scenariusz energetyczny", scen_ids, key="scen",
                            format_func=lambda k: "Własny – ustaw poniżej" if k == sv.CUSTOM else
                            f"{k.split('_')[0]} · {s.scenario(k)['label']}")
    custom = ()
    if scenario == sv.CUSTOM:
        init("c_conn", True)
        init("c_excl", False)
        init("c_lim_on", False)
        init("c_lim", 1)
        conn = st.toggle("Składnik przyłączeniowy w nakładzie (A/B/C)", key="c_conn")
        excl = st.toggle("Wyklucz lokalizacje klasy C (brak danych)", key="c_excl")
        lim = None
        if not excl:
            if st.toggle("Limit lokalizacji klasy C", key="c_lim_on"):
                lim = st.slider("Maks. lokalizacji klasy C", 0, 10, key="c_lim")
        custom = (conn, excl, lim)
    else:
        st.caption(s.scenario(scenario)["description"])
    vlabels = {v["id"]: v["label"] for v in s["variants"]}
    if s["experiments"].get("variant_sensitivity"):
        init("variants", list(s["base_variants"]))
        ss["variants"] = [v for v in ss["variants"] if v in vlabels]
        variants = st.multiselect("Warianty stacji", list(vlabels), key="variants",
                                  format_func=lambda v: vlabels[v]) or s["base_variants"]
    else:
        variants = s["base_variants"]
        st.caption(f"Wariant stacji: {', '.join(vlabels[v] for v in variants)} (2×22 kW tylko w DEMO – w danych "
                   f"rzeczywistych brak danych odróżniających warianty).")

    years = sv.processed(dataset).gpz_years()
    gpz_year = None
    if years:
        init("gpz_year", years[0])
        if ss["gpz_year"] not in years:
            ss["gpz_year"] = years[0]
        gpz_year = st.select_slider("Rok przyłączenia (prognoza wolnej mocy GPZ, TAURON)", years, key="gpz_year",
                                    help="Klasy screeningu liczone z wolnej mocy GPZ prognozowanej przez operatora "
                                         "na wybrany rok (np. Ruczaj 2 MW od 2028, Rybitwy 13 MW od 2030).")
        gpz_year = None if gpz_year == years[0] else int(gpz_year)

    # ---------------------------------------------------------------- metoda
    st.markdown("**Metoda**")
    init("method", sv.METHODS[0])
    method = st.radio("Metoda rozwiązania", sv.METHODS, key="method",
                      help="Leksykograficznie: max nowe pokrycie → max najsłabsza dzielnica → min nakład. "
                           "Suma ważona: jedna funkcja celu z wagami kryteriów (znormalizowanymi do wartości idealnych).")
    weights = (1.0, 0.0, 0.0)
    if method == "Suma ważona (MILP)":
        init("w_cov", 1.0)
        init("w_eq", 0.5)
        init("w_eff", 0.2)
        wc = st.slider("Waga: nowe pokrycie", 0.0, 1.0, step=0.05, key="w_cov")
        we = st.slider("Waga: najsłabsza dzielnica", 0.0, 1.0, step=0.05, key="w_eq")
        wf = st.slider("Waga: nakład (kara)", 0.0, 1.0, step=0.05, key="w_eff")
        weights = (wc, we, wf)
        st.caption("Kryteria dzielone przez wartości idealne (osobne MILP). Suma ważona znajduje tylko rozwiązania "
                   "wspierane – pełniejszy obraz daje front ε-ograniczeń.")
    experts = ()
    if method in sv.RANKING:
        st.caption("Grupa ekspertów – współczynniki wiarygodności ρ (normowane do sumy 1; 0 = ekspert pominięty). "
                   "Wagi, progi veta i punkty odniesienia ekspertów: configs/default.yaml → mcda.experts.")
        cfg_ex = s["mcda"]["experts"]
        for e in cfg_ex:
            init(f"rho_{e['id']}", float(e["reliability"]))
            st.slider(e["name"], 0.0, 1.0, step=0.05, key=f"rho_{e['id']}")
        now = {e["id"]: float(ss[f"rho_{e['id']}"]) for e in cfg_ex}
        if now != {e["id"]: float(e["reliability"]) for e in cfg_ex}:
            experts = tuple(sorted(now.items()))
    init("eps_on", False)
    init("eps", 5.0)
    eps_on = st.toggle("ε: wymagany udział każdej dzielnicy", key="eps_on", disabled=method in sv.NO_EPS,
                       help="Ograniczenie: w każdej dzielnicy co najmniej τ mieszkańców w zasięgu (metody MILP).")
    min_share = None
    if eps_on and method not in sv.NO_EPS:
        min_share = st.slider("τ – minimalny udział [%]", 0.0, 60.0, step=0.1, key="eps") / 100

    # ---------------------------------------------------------------- skala nakładu
    with st.expander("Skala nakładu [pkt]"):
        de = sv.default_effort(dataset)
        for k, v in de.items():
            init(f"e_{k}", v)
        lab = {**{v["id"]: f"instalacja {v['label']}" for v in s["variants"]}, "rozbudowa": "rozbudowa (korekta)",
               "A": "przyłączenie – klasa A", "B": "przyłączenie – klasa B", "C": "przyłączenie – klasa C"}
        for k in de:
            lo, hi = (-10, 0) if k == "rozbudowa" else (0, 30)
            st.slider(lab.get(k, k), lo, hi, key=f"e_{k}")
        st.button("Przywróć skalę z konfiguracji", on_click=reset_effort, args=(dataset,), use_container_width=True)
        st.caption("Składnik przyłączeniowy działa tylko w scenariuszach, które go uwzględniają (S1–S3 lub własny).")
        eff_now = {k: int(ss[f"e_{k}"]) for k in de}
        effort_pts = () if eff_now == de else tuple(sorted(eff_now.items()))

    # ---------------------------------------------------------------- wymuszenia / wykluczenia
    with st.expander("Lokalizacje: wymuś / wyklucz"):
        for key in ("force_ids", "excl_ids"):
            init(key, [])
            ss[key] = [c for c in ss[key] if c in ids]
        st.multiselect("Wymuszone w planie", ids, key="force_ids", format_func=lambda i: names[i])
        st.multiselect("Wykluczone", [i for i in ids if i not in ss["force_ids"]], key="excl_ids",
                       format_func=lambda i: names[i])
        st.caption("Można też użyć przycisków w karcie parkingu (zakładka mapy).")
    force = tuple(ss["force_ids"])
    exclude = tuple(c for c in ss["excl_ids"] if c not in force)

    with st.expander("Solver"):
        init("tl", 60)
        tl = st.slider("Limit czasu MILP [s]", 1, 120, key="tl")
        st.caption(f"Solver: {s['optimization']['solver']} (PuLP), przerwa optymalności {s['optimization']['mip_gap']}.")

params = sv.Params(dataset, int(threshold), scenario, int(P), float(budget) if budget is not None else None,
                   tuple(variants), method, custom, effort_pts, exclude, force,
                   min_share, tuple(float(w) for w in weights), float(tl), experts, gpz_year)
header(dataset, sv.label(dataset))

sol = sv.solve(params)
active_note, source_note = None, f"{method} (panel boczny)"
fp = ss.get("front_pick")
if fp and fp["key"] == sv.front_key(params):
    f, _ = sv.front(params)
    if fp["idx"] < len(f):
        sol = f[fp["idx"]]
        source_note = f"front ε-ograniczeń, rozwiązanie nr {fp['idx'] + 1}"
        active_note = (f"Pokazywane jest rozwiązanie nr {fp['idx'] + 1} z frontu Pareto (zakładka „Front Pareto”). "
                       f"Panel boczny: limit nakładu nie dotyczy tego rozwiązania.")

# ---------------------------------------------------------------- historia przebiegów (zmiana vs poprzedni)
hist = ss.setdefault("history", [])
cur = sv.metrics(sol)
if not hist or hist[-1]["params"] != params or hist[-1]["source"] != source_note:
    hist.append({"nr": (hist[-1]["nr"] + 1) if hist else 1, "czas": dt.datetime.now().strftime("%H:%M:%S"),
                 "params": params, "source": source_note, "metrics": cur, "status": sol.status,
                 "selected": [o.cand_id for o in sol.selected], "runtime": sol.runtime_s})
    del hist[:-60]
prev = hist[-2]["metrics"] if len(hist) >= 2 and hist[-2]["params"].dataset == dataset else None

inst = sv.instance(params)
status_box(sol)
c = st.columns(5)


def ch(key: str, fmt, higher_better: bool = True) -> tuple[str, bool | None]:
    if prev is None:
        return "", None
    d = cur[key] - prev[key]
    if abs(d) < 1e-9:
        return "bez zmian", None
    return f"{'▲' if d > 0 else '▼'} {fmt(d)} vs poprzedni", (d > 0) == higher_better


kpi(c[0], "Nowo objęci mieszkańcy", fmt_int(sol.new_covered), f"próg {params.threshold / 1000:g} km po drogach",
    *ch("nowo objęci", lambda d: f"{'+' if d > 0 else '−'}{fmt_int(abs(d))}"))
kpi(c[1], "Mieszkańcy w zasięgu", fmt_pct(sol.total_covered_share),
    f"sieć bazowa {fmt_pct(inst.base_covered / inst.total_pop)}",
    *ch("pokrycie", lambda d: f"{'+' if d > 0 else '−'}{abs(100 * d):.2f} pp".replace(".", ",")))
kpi(c[2], "Najsłabsza dzielnica", fmt_pct(sol.min_share), sol.worst_district,
    *ch("min. udział", lambda d: f"{'+' if d > 0 else '−'}{abs(100 * d):.2f} pp".replace(".", ",")))
kpi(c[3], "Nakład", f"{sol.effort} pkt", f"{len(sol.selected)} z {params.P} inwestycji",
    *ch("nakład", lambda d: f"{'+' if d > 0 else '−'}{abs(d):.0f} pkt", higher_better=False))
kpi(c[4], "Bez danych o zasilaniu", str(sol.n_unverified), "wybrane lokalizacje klasy C",
    *ch("klasa C", lambda d: f"{'+' if d > 0 else '−'}{abs(d):.0f}", higher_better=False))

with st.sidebar:
    st.markdown("---")
    st.markdown("**Status obliczeń**")
    st.write(f"{'✅' if sol.status == 'optimal' else '⚠️'} {sol.message}")
    st.caption(f"Źródło rozwiązania: {source_note}\n\nZbiór: {sv.label(dataset)}")
    st.caption(f"Instancja: {inst.meta['n_cells_relevant']} komórek do objęcia, {inst.meta['n_options']} opcji · "
               f"czas {sol.runtime_s:.3f} s.")

tabs = st.tabs(["🗺️ Mapa i rekomendacja", "🧪 Laboratorium", "⚖️ Porównanie planów", "📈 Front Pareto",
                "📚 Dane i metodologia", "⬇️ Eksport"])
with tabs[0]:
    map_view.show(params, sol, active_note)
with tabs[1]:
    lab_view.show(params, sol)
with tabs[2]:
    compare_view.show(params, sol)
with tabs[3]:
    pareto_view.show(params)
with tabs[4]:
    method_view.show(params)
with tabs[5]:
    export_view.show(params, sol, source_note)
