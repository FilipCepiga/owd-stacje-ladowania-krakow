"""Widok: Porównanie planów (przed/po, wpływ zasilania, dzielnice)."""
from __future__ import annotations

import dataclasses

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import services as sv
from views.common import fmt_int, fmt_pct, kpi

SCEN_COL = {"S0_ignoruj": "#257de0", "S1_naklad": "#f47230", "S2_limit_niezweryfikowanych": "#00b894",
            "S3_tylko_udokumentowane": "#f2a600"}


def show(p: sv.Params, sol) -> None:
    inst = sv.instance(p)
    s = sv.settings(p.dataset)
    st.markdown("#### Sieć bazowa → plan rozbudowy")
    c = st.columns(4)
    kpi(c[0], "Pokrycie: sieć bazowa", fmt_pct(inst.base_covered / inst.total_pop), "")
    kpi(c[1], "Pokrycie: po planie", fmt_pct(sol.total_covered_share), f"+{fmt_int(sol.new_covered)} mieszkańców")
    kpi(c[2], "Najsłabsza dzielnica: baza", fmt_pct(inst.base_min_share()), "")
    kpi(c[3], "Najsłabsza dzielnica: po", fmt_pct(sol.min_share), sol.worst_district)

    st.markdown("#### Wpływ screeningu energetycznego na rekomendację")
    st.caption("Te same parametry (próg, liczba inwestycji, limit nakładu, warianty, metoda, skala nakładu, wymuszenia "
               "i wykluczenia) – zmienia się tylko scenariusz. "
               "**Wspólne ograniczenia:** liczba inwestycji, limit nakładu, jeden wariant na parking, potwierdzony limit "
               "mocy (klasa A). **Zależne od scenariusza:** składnik przyłączeniowy nakładu, limit/wykluczenie klasy C.")
    rows, sols = [], {}
    sids = list(s["energy_scenarios"]) + ([sv.CUSTOM] if p.scenario == sv.CUSTOM else [])
    for sid in sids:
        q = dataclasses.replace(p, scenario=sid)
        r = sv.solve(q)
        sols[sid] = r
        rows.append({"scenariusz": sv.scenario_label(p.dataset, sid), "id": sid, "status": r.status,
                     "nowo objęci": int(round(r.new_covered)), "pokrycie [%]": round(100 * r.total_covered_share, 2),
                     "najsłabsza dzielnica [%]": round(100 * r.min_share, 2), "nakład [pkt]": r.effort,
                     "klasa C": r.n_unverified,
                     "wybrane": ", ".join(sv.candidates_table(p.dataset).set_index("cand_id").loc[o.cand_id, "name"]
                                          for o in r.selected)})
    df = pd.DataFrame(rows)
    ref = {o.cand_id for o in sols["S0_ignoruj"].selected}
    df["zmiana vs S0"] = [
        "ten sam plan" if {o.cand_id for o in sols[i].selected} == ref else
        f"−{len(ref - {o.cand_id for o in sols[i].selected})} / +{len({o.cand_id for o in sols[i].selected} - ref)} lokalizacji"
        for i in df["id"]]
    st.dataframe(df.drop(columns="id"), hide_index=True, use_container_width=True)

    st.markdown("#### Udział mieszkańców w zasięgu w dzielnicach")
    d = sv.district_table(p, sol).sort_values("udział bazowy [%]")
    d0 = sv.district_table(dataclasses.replace(p, scenario="S0_ignoruj"), sols["S0_ignoruj"]).set_index("dzielnica")
    fig = go.Figure()
    fig.add_bar(y=d["dzielnica"], x=d["udział bazowy [%]"], orientation="h", name="sieć bazowa",
                marker_color="#c9d9ee", hovertemplate="%{y}: %{x:.1f}%<extra>sieć bazowa</extra>")
    fig.add_bar(y=d["dzielnica"], x=d["przyrost [pp]"], orientation="h", name=f"przyrost – {p.scenario}",
                marker_color=SCEN_COL.get(p.scenario, "#257de0"), base=d["udział bazowy [%]"],
                hovertemplate="%{y}: +%{x:.2f} pp<extra>plan</extra>")
    if p.scenario != "S0_ignoruj":
        fig.add_scatter(y=d["dzielnica"], x=d0.loc[d["dzielnica"], "udział po [%]"], mode="markers",
                        name="plan S0 (bez kryterium energ.)",
                        marker=dict(color="white", size=9, line=dict(color="#257de0", width=2)),
                        hovertemplate="%{y}: %{x:.1f}%<extra>plan S0</extra>")
    fig.update_layout(barmode="overlay", height=560, margin=dict(l=10, r=10, t=10, b=10),
                      xaxis_title="mieszkańcy dzielnicy w zasięgu [%]", plot_bgcolor="white",
                      legend=dict(orientation="h", y=-0.12), font=dict(size=13))
    fig.update_xaxes(gridcolor="#e6e6e6", range=[0, 101])
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(d, hide_index=True, use_container_width=True)
