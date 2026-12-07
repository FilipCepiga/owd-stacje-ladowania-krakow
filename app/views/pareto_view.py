"""Widok: Front Pareto (metoda ε-ograniczeń) z wyborem rozwiązania pokazywanego na mapie."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import services as sv


front_key = sv.front_key


def show(p: sv.Params) -> None:
    f, runs = sv.front(p)
    eps = sv.settings(p.dataset)["optimization"]["epsilon"]
    st.markdown("#### Front niezdominowany: nowe pokrycie × najsłabsza dzielnica × nakład")
    st.caption(f"Metoda ε-ograniczeń: max nowego pokrycia przy nakładzie ≤ E (E ∈ {eps['budget_levels']}) i "
               f"udziale każdej dzielnicy ≥ τ ({eps['equity_steps']} progów od wartości bazowej do maksimum "
               f"osiągalnego przy danym E). Remisy rozstrzygane leksykograficznie (pokrycie → min. udział → nakład → "
               f"indeks). Usunięto duplikaty i rozwiązania zdominowane. **Wynik dotyczy przebadanej siatki progów.** "
               f"Liczba przebiegów: {len(runs)}, punkty frontu: {len(f)}. Front uwzględnia bieżący scenariusz, skalę "
               f"nakładu, wymuszenia i wykluczenia z panelu bocznego (bez limitu nakładu i ε z panelu).")
    if not f:
        st.error("Brak rozwiązań dopuszczalnych dla bieżących ustawień.")
        return
    cand = sv.candidates_table(p.dataset).set_index("cand_id")
    df = pd.DataFrame([{"nr": k + 1, "nowo objęci": round(s.new_covered), "min. udział [%]": round(100 * s.min_share, 2),
                        "nakład [pkt]": s.effort, "najsłabsza dzielnica": s.worst_district,
                        "klasa C": s.n_unverified,
                        "lokalizacje": "; ".join(cand.loc[o.cand_id, "name"] for o in s.selected)}
                       for k, s in enumerate(f)])
    zb = df["min. udział [%]"].min()
    zspan = df["min. udział [%]"].max() - zb
    if zspan < 0.05:   # brak zróżnicowania – jeden kolor, bez skali sugerującej różnice
        st.caption(f"Wszystkie punkty frontu mają ten sam minimalny udział dzielnicy ({zb:.2f}%) – w tym scenariuszu "
                   f"żaden dopuszczalny kandydat nie poprawia najsłabszej dzielnicy.")
    fig = go.Figure(go.Scatter(
        x=df["nakład [pkt]"], y=df["nowo objęci"], mode="markers+text", text=df["nr"], textposition="top center",
        textfont=dict(size=10, color="#555"), customdata=df[["nr", "min. udział [%]", "najsłabsza dzielnica", "lokalizacje"]],
        marker=(dict(size=14, color=df["min. udział [%]"], colorscale=[[0, "#bcd5f3"], [1, "#0d4ea6"]],
                     cmin=zb, cmax=zb + zspan, line=dict(color="white", width=2),
                     colorbar=dict(title="min. udział<br>dzielnicy [%]"))
                if zspan >= 0.05 else dict(size=14, color="#257de0", line=dict(color="white", width=2))),
        hovertemplate="<b>Rozwiązanie %{customdata[0]}</b><br>nakład: %{x} pkt<br>nowo objęci: %{y:,}<br>"
                      "min. udział: %{customdata[1]}% (%{customdata[2]})<br>%{customdata[3]}<extra></extra>"))
    fig.update_layout(height=470, plot_bgcolor="white", margin=dict(l=10, r=10, t=10, b=10),
                      xaxis_title="nakład [pkt] (minimalizowany)", yaxis_title="nowo objęci mieszkańcy (maksymalizowane)",
                      font=dict(size=13))
    fig.update_xaxes(gridcolor="#e6e6e6")
    fig.update_yaxes(gridcolor="#e6e6e6")
    ev = st.plotly_chart(fig, use_container_width=True, on_select="rerun", selection_mode="points",
                         key=f"front_{front_key(p)}")
    picked = None
    try:
        pts = ev.selection.points if ev is not None else []
        if pts:
            picked = int(pts[0]["customdata"][0]) - 1
    except (AttributeError, KeyError, IndexError, TypeError):
        pass
    c1, c2 = st.columns([1, 2])
    with c1:
        idx = st.selectbox("Rozwiązanie do pokazania na mapie", df["nr"].tolist(),
                           index=picked if picked is not None else 0,
                           format_func=lambda n: f"nr {n}: {df.loc[n - 1, 'nowo objęci']:,} os., "
                                                 f"{df.loc[n - 1, 'nakład [pkt]']} pkt, min {df.loc[n - 1, 'min. udział [%]']}%")
        cur = st.session_state.get("front_pick")
        want = {"key": front_key(p), "idx": int(idx) - 1}
        if st.button("Pokaż wybrane rozwiązanie na mapie", type="primary") or (picked is not None and cur != want):
            if cur != want:
                st.session_state["front_pick"] = want
                st.rerun()
        if cur and cur["key"] == front_key(p):
            st.success(f"Na mapie i w eksporcie pokazywane jest rozwiązanie nr {cur['idx'] + 1} z frontu "
                       f"(zakładka „Mapa i rekomendacja”).")
        if st.session_state.get("front_pick") and st.button("Wróć do rekomendacji z panelu bocznego"):
            st.session_state.pop("front_pick", None)
            st.rerun()
    with c2:
        st.dataframe(df, hide_index=True, use_container_width=True, height=300)
