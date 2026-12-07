"""Widok: Mapa i rekomendacja."""
from __future__ import annotations

import html
import json
import urllib.parse

import numpy as np
import pandas as pd
import pydeck as pdk
import streamlit as st

import services as sv
from views.common import C_BASE, C_CAND, C_CAND_LINE, C_DIST, C_EXIST, C_NEW, C_REC, fmt_int, legend

# styl MapLibre z samym tłem, przekazany jako data-URL (działa bez dostępu do sieci)
BLANK_STYLE = "data:application/json;charset=utf-8," + urllib.parse.quote(json.dumps(
    {"version": 8, "sources": {}, "layers": [{"id": "tlo", "type": "background",
                                               "paint": {"background-color": "#f3f3f0"}}]}))
ATTRIBUTION = "Podkład: © współtwórcy OpenStreetMap, © CARTO · Dane: GUS NSP 2021, ZTP, BIP, MSIP, OSM (ODbL)"


def build_deck(p: sv.Params, sol, layers_on: dict, basemap: bool) -> pdk.Deck:
    ds = p.dataset
    cand = sv.candidates_table(ds)
    sel_ids = {o.cand_id for o in sol.selected}
    cand["rec"] = cand["cand_id"].isin(sel_ids)
    layers = []
    if layers_on["districts"]:
        layers.append(pdk.Layer("PolygonLayer", id="dzielnice", data=sv.districts_layer(ds), get_polygon="polygon",
                                stroked=True, filled=False, get_line_color=C_DIST + [200], line_width_min_pixels=1.2,
                                pickable=False))
    base, new = sv.covered_cells(p, sol)
    cells = sv.cell_polygons(ds)
    if layers_on["base_cells"]:
        b = cells[base & (cells["pop"] > 0)]
        layers.append(pdk.Layer("PolygonLayer", id="komorki_bazowe", data=b, get_polygon="polygon", filled=True,
                                stroked=False, get_fill_color=C_BASE + [38], pickable=False))
    if layers_on["new_cells"]:
        n = cells[new]
        n = n.assign(tooltip=[f"<b>Komórka nowo objęta</b><br/>{int(v)} mieszkańców" for v in n["pop"]])
        layers.append(pdk.Layer("PolygonLayer", id="komorki_nowe", data=n, get_polygon="polygon", filled=True,
                                stroked=True, get_fill_color=C_NEW + [150], get_line_color=C_NEW + [255],
                                line_width_min_pixels=0.5, pickable=True))
    if layers_on["existing"]:
        s = sv.stations_table(ds)
        s = s.assign(tooltip=[f"<b>{html.escape(str(a))}</b><br/>Istniejąca stacja · punkty: {b}<br/>Źródło: {html.escape(str(c))}"
                              for a, b, c in zip(s["name"], s["n_points"], s["source"])])
        layers.append(pdk.Layer("ScatterplotLayer", id="stacje", data=s, get_position=["lon", "lat"],
                                get_radius=55, radius_min_pixels=4, radius_max_pixels=9, get_fill_color=C_EXIST + [230],
                                get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=1.5, pickable=True))
    if layers_on["candidates"]:
        c = cand[~cand["rec"]]
        c = c.assign(tooltip=[f"<b>{html.escape(n)}</b><br/>Kandydat · {t} · klasa {k}"
                              f"{'<br/><b>WYKLUCZONY przez użytkownika</b>' if i in p.exclude else ''}"
                              f"<br/>Kliknij, aby zobaczyć kartę"
                              for i, n, t, k in zip(c["cand_id"], c["name"], c["investment_type"], c["screening_class"])])
        c = c.assign(fill=[[150, 150, 150, 200] if i in p.exclude else C_CAND + [235] for i in c["cand_id"]])
        layers.append(pdk.Layer("ScatterplotLayer", id="kandydaci", data=c, get_position=["lon", "lat"],
                                get_radius=70, radius_min_pixels=5, radius_max_pixels=11, get_fill_color="fill",
                                get_line_color=C_CAND_LINE, stroked=True, line_width_min_pixels=2, pickable=True))
    if layers_on["recommended"]:
        r = cand[cand["rec"]]
        r = r.assign(tooltip=[f"<b>{html.escape(n)}</b><br/>{'WYMUSZONA przez użytkownika' if i in p.force else 'REKOMENDACJA'}"
                              f" · {t} · klasa {k}"
                              for i, n, t, k in zip(r["cand_id"], r["name"], r["investment_type"], r["screening_class"])])
        layers.append(pdk.Layer("ScatterplotLayer", id="rekomendowane", data=r, get_position=["lon", "lat"],
                                get_radius=110, radius_min_pixels=8, radius_max_pixels=16, get_fill_color=C_REC + [255],
                                get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=2.5, pickable=True))
    cen = cand[["lon", "lat"]].mean()
    view = pdk.ViewState(longitude=float(cen["lon"]), latitude=float(cen["lat"]), zoom=10.6 if ds == "real" else 12.3)
    return pdk.Deck(layers=layers, initial_view_state=view,
                    # bez podkładu: lokalny styl MapLibre z samym tłem (nie wymaga sieci); map_provider=None
                    # bywa zastępowany przez Streamlit domyślnym podkładem CARTO
                    map_provider="carto",
                    map_style=pdk.map_styles.CARTO_LIGHT if basemap else BLANK_STYLE,
                    tooltip={"html": "{tooltip}", "style": {"fontSize": "12px", "backgroundColor": "#191919",
                                                            "color": "white"}})


def toggle_pick(key: str, other: str, cand_id: str) -> None:
    """Callback: dodaje/usuwa kandydata z listy wymuszonych lub wykluczonych (widżety panelu bocznego)."""
    cur = list(st.session_state.get(key, []))
    st.session_state[key] = [c for c in cur if c != cand_id] if cand_id in cur else cur + [cand_id]
    st.session_state[other] = [c for c in st.session_state.get(other, []) if c != cand_id]


def render_card(p: sv.Params, cand_id: str, sol) -> None:
    ds = p.dataset
    t = sv.candidates_table(ds).set_index("cand_id")
    if cand_id not in t.index:
        return
    r = t.loc[cand_id]
    c = sv.card(ds, cand_id)
    gain = sv.marginal_gain(p, cand_id)
    in_plan = cand_id in {o.cand_id for o in sol.selected}
    rows = [
        ("Status w planie", "✅ rekomendowany" if in_plan else "nie wybrany"),
        ("Dzielnica", r["district"]), ("Rodzaj", r["kind"]), ("Typ inwestycji", r["investment_type"]),
        ("Pojemność", f'{r["capacity"]} ({r["capacity_source"]})'),
        ("Istniejące urządzenia", r["existing_devices"]),
        (f"Przyrost pokrycia sam ({p.threshold / 1000:g} km)", f"{fmt_int(gain)} mieszkańców"),
        ("Klasa screeningu", f'{r["screening_class"]} – {c.get("ocena_oparta_na", "")}'),
        ("Infrastruktura w otoczeniu", f'{c.get("infrastruktura_typ", "")} ({c.get("infrastruktura_odleglosc_m", "")} m) – {c.get("infrastruktura_zrodlo", "")}'),
        ("Potwierdzona dodatkowa moc", f'{c.get("potwierdzona_dodatkowa_moc_kw", "")} kW' if c.get("potwierdzona_dodatkowa_moc_kw") not in (None, "brak danych") else "brak danych"),
        ("Status weryfikacji", c.get("status_weryfikacji", "")),
        ("Weryfikacja rekordu", r["verification"]),
        ("Wjazd / przypięcie", f'{r["entrance_method"]}; {r["snap_dist_m"]:.0f} m do grafu'),
        ("Źródło", f'{r["source"]} ({r["source_date"]})'),
        ("Uwagi", c.get("uwagi", "")),
    ]
    forced, excluded = cand_id in st.session_state.get("force_ids", []), cand_id in st.session_state.get("excl_ids", [])
    b1, b2 = st.columns(2)
    b1.button("✖ Cofnij wymuszenie" if forced else "📌 Wymuś", key=f"f_{cand_id}", use_container_width=True,
              on_click=toggle_pick, args=("force_ids", "excl_ids", cand_id), disabled=excluded,
              help="Model musi uwzględnić tę lokalizację (pozostałe wybiera optymalnie).")
    b2.button("↩ Przywróć" if excluded else "🚫 Wyklucz", key=f"x_{cand_id}", use_container_width=True,
              on_click=toggle_pick, args=("excl_ids", "force_ids", cand_id), disabled=forced,
              help="Model nie może wybrać tej lokalizacji.")
    trs = "".join(f'<tr><td class="k">{html.escape(k)}</td><td>{html.escape(str(v))}</td></tr>' for k, v in rows)
    link = f'<a href="{r["source_url"]}" target="_blank">otwórz źródło</a>' if str(r["source_url"]).startswith("http") else ""
    st.markdown(f'<div class="card"><h4>{html.escape(r["name"])}</h4><table>{trs}</table>'
                f'<div class="muted">{link}</div></div>', unsafe_allow_html=True)
    if r["investment_type"] == "rozbudowa" and gain == 0:
        st.info("Rozbudowa w tym samym miejscu zwiększa liczbę punktów, ale **nie zmienia pokrycia przestrzennego** "
                "(lokalizacja jest już w sieci bazowej). Wpływ większej przepustowości wymaga osobnego modelu.")


def show(p: sv.Params, sol, active_note: str | None) -> None:
    if active_note:
        st.info(active_note, icon="📌")

    names = {"existing": "Istniejące stacje", "candidates": "Kandydaci", "recommended": "Rekomendowane",
             "districts": "Dzielnice", "new_cells": "Komórki nowo objęte", "base_cells": "Komórki objęte bazowo"}
    lc, bc = st.columns([5, 1.3])
    on = lc.pills("Warstwy mapy", list(names), selection_mode="multi", format_func=names.get,
                  default=["existing", "candidates", "recommended", "districts", "new_cells"], key="layers")
    layers_on = {k: k in (on or []) for k in names}
    basemap = bc.toggle("Podkład mapowy", True, help="Wyłącz, gdy podkład jest niedostępny – dane pozostają widoczne.")
    legend([("istniejąca stacja", C_EXIST, False), ("kandydat", [235, 235, 235], False),
            ("rekomendowana lokalizacja", C_REC, False), ("komórka 250 m nowo objęta", C_NEW, True),
            ("objęta przez sieć bazową", [180, 205, 238], True), ("granice dzielnic", C_DIST, True)])

    left, right = st.columns([2.3, 1])
    with left:
        deck = build_deck(p, sol, layers_on, basemap)
        ev = st.pydeck_chart(deck, height=600, on_select="rerun", selection_mode="single-object",
                             key=f"map_{p.dataset}_{'podklad' if basemap else 'bez'}")
        st.caption(ATTRIBUTION if basemap else "Podkład wyłączony – widoczne wyłącznie warstwy danych. " + ATTRIBUTION)
        try:
            objs = ev.selection.objects if ev is not None else {}
        except AttributeError:
            objs = {}
        for lid in ("rekomendowane", "kandydaci"):
            if objs and objs.get(lid):
                st.session_state["picked_cand"] = objs[lid][0]["cand_id"]
    with right:
        cand = sv.candidates_table(p.dataset)
        ids = cand["cand_id"].tolist()
        default = st.session_state.get("picked_cand") or (sol.selected[0].cand_id if sol.selected else ids[0])
        if default not in ids:
            default = ids[0]
        pick = st.selectbox("Karta parkingu (kliknij punkt na mapie lub wybierz)", ids, index=ids.index(default),
                            format_func=lambda i: f'{"★ " if i in {o.cand_id for o in sol.selected} else ""}'
                                                  f'{cand.set_index("cand_id").loc[i, "name"]}')
        st.session_state["picked_cand"] = pick
        render_card(p, pick, sol)

    st.markdown("##### Rekomendowane lokalizacje")
    t = sv.selection_table(p.dataset, sol)
    if t.empty:
        st.write("Brak wybranych lokalizacji dla bieżących ustawień.")
    else:
        st.dataframe(t.drop(columns=["lon", "lat"]), hide_index=True, use_container_width=True)
    with st.expander("Widok danych bez mapy (tabela komórek nowo objętych)"):
        base, new = sv.covered_cells(p, sol)
        P = sv.processed(p.dataset)
        cells = P.cells.loc[new, ["cell_id", "pop", "district_id"]].merge(
            P.districts[["district_id", "district"]], on="district_id")
        st.dataframe(cells.rename(columns={"cell_id": "komórka", "pop": "ludność", "district": "dzielnica"})
                     .drop(columns="district_id"), hide_index=True, use_container_width=True)
