"""Widok: Laboratorium – porównanie metod, wrażliwość na żywo i historia przebiegów."""
from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import services as sv
from views.common import fmt_int

# stała kolejność kolorów – kolor należy do metody, nie do pozycji w tabeli
METHOD_COL = {"MILP (leksykograficzny)": "#257de0", "MILP jednocelowy": "#f47230", "Suma ważona (MILP)": "#00b894",
              "zachłanny": "#f2a600", "ELECTRE III (grupa)": "#c026d3", "RSM (grupa)": "#e11d48", "enumeracja": "#7a7a7a"}
METHOD_STYLE = {"MILP (leksykograficzny)": ("solid", "circle"), "MILP jednocelowy": ("dash", "square"),
                "Suma ważona (MILP)": ("dot", "diamond"), "zachłanny": ("dashdot", "triangle-up"),
                "ELECTRE III (grupa)": ("longdash", "star"), "RSM (grupa)": ("longdashdot", "hexagon"),
                "enumeracja": ("solid", "x")}
ENUM_MAX_OPTIONS = 22
NO_BAR = {"displayModeBar": False}


def _names(p: sv.Params) -> dict:
    return sv.candidates_table(p.dataset).set_index("cand_id")["name"].to_dict()


# --------------------------------------------------------------------------- porównanie metod
def _methods_block(p: sv.Params, sol) -> None:
    st.markdown("#### Porównanie metod dla bieżących parametrów")
    inst = sv.instance(p)
    methods = list(sv.METHODS)
    enum_ok = len(inst.options) <= ENUM_MAX_OPTIONS and p.P <= 6 and not p.force and p.min_share is None
    if enum_ok:
        methods.append("enumeracja")
    names = _names(p)
    ref = {o.cand_id for o in sol.selected}
    rows = []
    for m in methods:
        r = sv.solve(dataclasses.replace(p, method=m))
        ids = {o.cand_id for o in r.selected}
        rows.append({"metoda": m, "status": r.status, "nowo objęci": round(r.new_covered),
                     "min. udział [%]": round(100 * r.min_share, 2), "nakład [pkt]": r.effort,
                     "klasa C": r.n_unverified, "czas [s]": round(r.runtime_s, 3),
                     "wspólne z bieżącym planem": f"{len(ids & ref)}/{max(len(ids), len(ref))}",
                     "lokalizacje": "; ".join(names[o.cand_id] for o in r.selected)})
    df = pd.DataFrame(rows)
    best = df.loc[df["status"].isin(["optimal", "feasible"]), "nowo objęci"].max()
    df.insert(3, "różnica do najlepszej", (df["nowo objęci"] - (best if pd.notna(best) else 0)).astype(int))
    note = ("" if enum_ok else f" Pełna enumeracja jest pomijana przy > {ENUM_MAX_OPTIONS} opcjach, P > 6, "
            f"wymuszeniach lub ε (tu: {len(inst.options)} opcji).")
    st.caption(f"Te same dane, ograniczenia, skala nakładu, wymuszenia i wykluczenia. ε dotyczy metod MILP, wagi – "
               f"sumy ważonej (bieżące: {', '.join(f'{w:g}' for w in p.weights)}).{note}")
    st.dataframe(df, hide_index=True, use_container_width=True)

    fig = make_subplots(rows=1, cols=3, subplot_titles=("nowo objęci mieszkańcy ↑", "najsłabsza dzielnica [%] ↑",
                                                        "nakład [pkt] ↓"), horizontal_spacing=0.09)
    for col, key in enumerate(["nowo objęci", "min. udział [%]", "nakład [pkt]"], start=1):
        fig.add_bar(y=df["metoda"], x=df[key], orientation="h", row=1, col=col, showlegend=False,
                    marker=dict(color=[METHOD_COL[m] for m in df["metoda"]], line=dict(color="white", width=2)),
                    text=[fmt_int(v) if key == "nowo objęci" else f"{v:g}" for v in df[key]], textposition="outside",
                    cliponaxis=False, hovertemplate="%{y}: %{x}<extra></extra>")
    fig.update_yaxes(autorange="reversed", showticklabels=False, row=1, col=2)
    fig.update_yaxes(autorange="reversed", showticklabels=False, row=1, col=3)
    fig.update_yaxes(autorange="reversed", row=1, col=1)
    fig.update_xaxes(gridcolor="#e6e6e6", rangemode="tozero")
    fig.update_layout(height=60 + 46 * len(df), plot_bgcolor="white", margin=dict(l=10, r=40, t=30, b=10),
                      font=dict(size=12), bargap=0.35)
    st.plotly_chart(fig, use_container_width=True, key="lab_methods", config=NO_BAR)


# --------------------------------------------------------------------------- wrażliwość
def _sweep_block(p: sv.Params) -> None:
    st.markdown("#### Wrażliwość na żywo")
    s = sv.settings(p.dataset)
    rmax = int(max(s["coverage"]["thresholds_m"]))
    inst = sv.instance(p)
    zb = inst.base_min_share()
    specs = {
        "P": ("liczba inwestycji P", tuple(range(1, 11)), p.P),
        "budget": ("limit nakładu [pkt]", tuple(float(v) for v in range(10, 151, 10)), p.budget),
        "threshold": ("próg dojazdu [m]", tuple(range(500, rmax + 1, 100)), p.threshold),
        "min_share": ("ε: minimalny udział dzielnicy [%]",
                      tuple(float(round(v, 5)) for v in np.linspace(zb, min(zb + 0.4, 1.0), 13)), p.min_share),
        "w_eq": ("waga równości w sumie ważonej", tuple(round(v, 2) for v in np.linspace(0, 1, 11)), p.weights[1]),
    }
    c1, c2 = st.columns([1, 2])
    param = c1.selectbox("Zmieniany parametr", list(specs), format_func=lambda k: specs[k][0], key="lab_param")
    allowed = [m for m in sv.METHODS if not (param == "min_share" and m in sv.NO_EPS)]
    if param == "w_eq":
        allowed = ["Suma ważona (MILP)"]
    default = [m for m in dict.fromkeys([p.method, "zachłanny"]) if m in allowed] or allowed[:1]
    methods = c2.multiselect("Metody", allowed, default=default, key=f"lab_methods_{param}")
    if not methods:
        st.info("Wybierz co najmniej jedną metodę.")
        return
    label, values, current = specs[param]
    df = sv.sweep(p, param, values, tuple(methods))
    xs = df["wartość"] * (100 if param == "min_share" else 1)
    df = df.assign(x=xs)
    fig = make_subplots(rows=1, cols=3, subplot_titles=("nowo objęci mieszkańcy", "najsłabsza dzielnica [%]",
                                                        "nakład [pkt]"), horizontal_spacing=0.08)
    for i, m in enumerate(methods):
        d = df[df["metoda"] == m]
        for col, key in enumerate(["nowo objęci", "min. udział [%]", "nakład [pkt]"], start=1):
            fig.add_scatter(x=d["x"], y=d[key], mode="lines+markers", name=m, legendgroup=m, showlegend=col == 1,
                            line=dict(color=METHOD_COL[m], width=2, dash=METHOD_STYLE[m][0]),
                            marker=dict(size=9 if i == 0 else 7, color=METHOD_COL[m], symbol=METHOD_STYLE[m][1],
                                        line=dict(color="white", width=1.5)),
                            row=1, col=col, hovertemplate=f"{label}: %{{x}}<br>{key}: %{{y}}<extra>{m}</extra>")
    if current is not None:
        cx = current * (100 if param == "min_share" else 1)
        for col in (1, 2, 3):
            fig.add_vline(x=cx, line=dict(color="#9a9a9a", dash="dot", width=1), row=1, col=col)
    fig.update_xaxes(title_text=label, gridcolor="#e6e6e6")
    fig.update_yaxes(gridcolor="#e6e6e6", rangemode="tozero")
    fig.update_layout(height=380, plot_bgcolor="white", margin=dict(l=10, r=10, t=30, b=10), font=dict(size=12),
                      legend=dict(orientation="h", y=-0.25))
    st.plotly_chart(fig, use_container_width=True, key="lab_sweep", config=NO_BAR)
    infeas = df[~df["status"].isin(["optimal", "feasible"])]
    cap = "Pionowa linia kropkowana = bieżąca wartość z panelu bocznego. Pozostałe parametry jak w panelu."
    if len(methods) > 1:
        piv = df.pivot_table(index="wartość", columns="metoda", values="nowo objęci")
        same = [m for m in methods[1:] if m in piv and piv[m].equals(piv[methods[0]])]
        if same:
            cap += (f" **{', '.join(same)}** daje to samo pokrycie co {methods[0]} dla wszystkich wartości – "
                    f"linie się pokrywają.")
    if not infeas.empty:
        cap += (f" Brak rozwiązania dopuszczalnego dla: "
                f"{', '.join(sorted({f'{v:g}' for v in infeas['x']}))} (punkty pominięte).")
    st.caption(cap)
    with st.expander("Tabela wrażliwości"):
        st.dataframe(df.drop(columns="x"), hide_index=True, use_container_width=True)


# --------------------------------------------------------------------------- historia
def restore(entry: dict) -> None:
    """Callback: ustawia widżety panelu bocznego na parametry zapisanego przebiegu."""
    q: sv.Params = entry["params"]
    ss = st.session_state
    ss.update({"ds": q.dataset, "thr": q.threshold, "P": q.P, "use_budget": q.budget is not None,
               "scen": q.scenario, "method": q.method, "eps_on": q.min_share is not None,
               "force_ids": list(q.force), "excl_ids": list(q.exclude), "tl": int(q.time_limit)})
    if q.budget is not None:
        ss["budget"] = int(q.budget)
    if q.min_share is not None:
        ss["eps"] = round(100 * q.min_share, 1)
    if q.custom_scenario:
        conn, excl, lim = q.custom_scenario
        ss.update({"c_conn": conn, "c_excl": excl, "c_lim_on": lim is not None})
        if lim is not None:
            ss["c_lim"] = int(lim)
    ss.update({"w_cov": q.weights[0], "w_eq": q.weights[1], "w_eff": q.weights[2]})
    eff = dict(q.effort_pts) if q.effort_pts else sv.default_effort(q.dataset)
    ss.update({f"e_{k}": v for k, v in eff.items()})
    if "variants" in ss:
        ss["variants"] = list(q.variants)
    ss.pop("front_pick", None)


def _history_block(p: sv.Params) -> None:
    st.markdown("#### Historia przebiegów")
    hist = [h for h in st.session_state.get("history", []) if h["params"].dataset == p.dataset]
    if len(hist) < 2:
        st.caption("Zmieniaj parametry w panelu bocznym – każdy przebieg trafia tutaj (maks. 60 ostatnich).")
    if not hist:
        return
    names = _names(p)
    default_e = sv.default_effort(p.dataset)
    rows = []
    for h in hist:
        q, m = h["params"], h["metrics"]
        rows.append({"nr": h["nr"], "czas": h["czas"], "metoda": q.method,
                     "scenariusz": sv.scenario_label(q.dataset, q.scenario), "R [km]": q.threshold / 1000, "P": q.P,
                     "limit": "brak" if q.budget is None else int(q.budget),
                     "ε [%]": "–" if q.min_share is None else round(100 * q.min_share, 1),
                     "wagi": "–" if q.method != "Suma ważona (MILP)" else "/".join(f"{w:g}" for w in q.weights),
                     "skala nakładu": "zmieniona" if q.effort_pts and dict(q.effort_pts) != default_e else "konfig.",
                     "wymusz./wyklucz.": f"{len(q.force)}/{len(q.exclude)}",
                     "status": h["status"], "nowo objęci": round(m["nowo objęci"]),
                     "min. udział [%]": round(100 * m["min. udział"], 2), "nakład [pkt]": m["nakład"],
                     "klasa C": m["klasa C"], "lokalizacje": "; ".join(names.get(i, i) for i in h["selected"]),
                     "źródło": h["source"]})
    df = pd.DataFrame(rows)
    left, right = st.columns([1.15, 1])
    with left:
        fig = go.Figure()
        fig.add_scatter(x=df["nakład [pkt]"], y=df["nowo objęci"], mode="markers+text", text=df["nr"],
                        textposition="top center", textfont=dict(size=10, color="#555"),
                        marker=dict(size=11, color="#257de0", line=dict(color="white", width=2)), name="przebiegi",
                        customdata=df[["nr", "metoda", "min. udział [%]"]],
                        hovertemplate="Przebieg %{customdata[0]} (%{customdata[1]})<br>nakład %{x} pkt<br>"
                                      "nowo objęci %{y:,}<br>min. udział %{customdata[2]}%<extra></extra>")
        last = df.iloc[-1]
        fig.add_scatter(x=[last["nakład [pkt]"]], y=[last["nowo objęci"]], mode="markers", name="bieżący",
                        marker=dict(size=18, color="rgba(0,0,0,0)", line=dict(color="#f47230", width=3)),
                        hoverinfo="skip")
        fig.update_layout(height=330, plot_bgcolor="white", margin=dict(l=10, r=10, t=10, b=10), font=dict(size=12),
                          xaxis_title="nakład [pkt]", yaxis_title="nowo objęci mieszkańcy",
                          legend=dict(orientation="h", y=-0.25))
        fig.update_xaxes(gridcolor="#e6e6e6", rangemode="tozero")
        fig.update_yaxes(gridcolor="#e6e6e6", rangemode="tozero", tickformat=",d")
        fig.update_layout(separators=", ")
        st.plotly_chart(fig, use_container_width=True, key="lab_hist", config=NO_BAR)
    with right:
        pick = st.selectbox("Przebieg", df["nr"].tolist()[::-1], key="hist_pick",
                            format_func=lambda n: f"nr {n}: " + (lambda r: f"{r['metoda']}, {r['scenariusz']}, "
                                                                           f"P={r['P']}, {fmt_int(r['nowo objęci'])} os.")(
                                df.set_index("nr").loc[n]))
        entry = next(h for h in hist if h["nr"] == pick)
        st.button("↺ Przywróć ustawienia tego przebiegu", on_click=restore, args=(entry,), type="primary",
                  use_container_width=True)
        b1, b2 = st.columns(2)
        b1.download_button("⬇ Historia (CSV)", df.assign(zbior_danych=sv.label(p.dataset)).to_csv(index=False)
                           .encode("utf-8"), f"historia_przebiegow_{p.dataset}.csv", "text/csv",
                           use_container_width=True)
        if b2.button("Wyczyść historię", use_container_width=True):
            st.session_state["history"] = []
            st.rerun()
    st.dataframe(df.iloc[::-1], hide_index=True, use_container_width=True, height=260)


def show(p: sv.Params, sol) -> None:
    st.caption("Wszystkie obliczenia w tej zakładce wykonują się na żywo dla parametrów z panelu bocznego.")
    _methods_block(p, sol)
    st.divider()
    _sweep_block(p)
    st.divider()
    _history_block(p)
