"""Wspólne elementy wyglądu: styl, karty wskaźników, legenda, banery statusu."""
from __future__ import annotations

import streamlit as st

# kolory (paleta referencyjna; tekst zawsze w neutralnych odcieniach)
C_EXIST = [37, 125, 224]       # istniejące stacje
C_REC = [244, 114, 48]         # rekomendowane
C_CAND = [255, 255, 255]       # kandydaci (wypełnienie)
C_CAND_LINE = [60, 60, 60]
C_NEW = [0, 184, 148]          # nowo objęte komórki
C_BASE = [37, 125, 224]        # objęte bazowo (półprzezroczyste)
C_DIST = [70, 70, 70]

CSS = """
<style>
  .block-container {padding-top: 3.2rem; padding-bottom: 2rem; max-width: 1500px;}
  h1, h2, h3 {letter-spacing: -0.01em;}
  .app-title {font-size: 1.55rem; font-weight: 650; margin: 0 0 .1rem 0; color: #191919;}
  .app-sub {color: #555; font-size: .95rem; margin-bottom: .6rem;}
  .ds-badge {display:inline-block; padding: .15rem .6rem; border-radius: 999px; font-size: .8rem;
             font-weight: 600; margin-left: .5rem; vertical-align: middle;}
  .ds-real {background: #e7f0fb; color: #12467f; border: 1px solid #9cc0ea;}
  .ds-demo {background: #fff1c7; color: #6b4a00; border: 1px solid #e3b23c;}
  .kpi {border: 1px solid #e3e3e3; border-radius: 10px; padding: .6rem .8rem; background: #fff; height: 100%;}
  .kpi .l {font-size: .78rem; color: #555; text-transform: none; margin-bottom: .1rem;}
  .kpi .v {font-size: 1.35rem; font-weight: 650; color: #191919; line-height: 1.2;}
  .kpi .d {font-size: .78rem; color: #555;}
  .kpi .c {font-size: .78rem; color: #555; margin-top: .15rem; font-weight: 600;}
  .kpi .c.up {color: #0a7a5c;}
  .kpi .c.down {color: #b3261e;}
  .legend {display:flex; flex-wrap: wrap; gap: .9rem; font-size: .82rem; color: #333; margin: .3rem 0 .4rem 0;}
  .legend span.sw {display:inline-block; width: 12px; height: 12px; border-radius: 50%; margin-right: .35rem;
                   vertical-align: -1px; border: 1px solid #555;}
  .legend span.sq {border-radius: 2px;}
  .card {border: 1px solid #e3e3e3; border-radius: 10px; padding: .8rem 1rem; background: #fafafa;}
  .card h4 {margin: 0 0 .4rem 0; font-size: 1.05rem;}
  .card table {font-size: .82rem; width: 100%;}
  .card td {padding: .12rem .3rem; vertical-align: top; border: none;}
  .card td.k {color: #555; width: 38%;}
  .muted {color: #666; font-size: .82rem;}
</style>
"""


def header(dataset: str, label: str) -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    cls = "ds-demo" if dataset == "demo" else "ds-real"
    badge = "DEMO – dane syntetyczne" if dataset == "demo" else "Dane rzeczywiste"
    st.markdown(
        f'<div class="app-title">Stacje ładowania EV w Krakowie – wielokryterialne wspomaganie decyzji'
        f'<span class="ds-badge {cls}">{badge}</span></div>'
        f'<div class="app-sub">Rozmieszczenie nowych publicznych stacji AC na parkingach: dostępność dla '
        f'mieszkańców, równość między dzielnicami, nakład i screening przyłączeniowy.</div>',
        unsafe_allow_html=True)
    if dataset == "demo":
        st.warning("**Tryb DEMO.** Dane są syntetyczne i służą wyłącznie do prezentacji działania narzędzia – "
                   "nie przedstawiają rzeczywistej ludności, stacji ani parkingów.", icon="⚠️")


def kpi(col, label: str, value: str, delta: str = "", change: str = "", good: bool | None = None) -> None:
    """Karta wskaźnika; ``change`` – zmiana względem poprzedniego przebiegu (zielona = korzystna)."""
    cls = "" if good is None else ("up" if good else "down")
    ch = f'<div class="c {cls}">{change}</div>' if change else ""
    col.markdown(f'<div class="kpi"><div class="l">{label}</div><div class="v">{value}</div>'
                 f'<div class="d">{delta}</div>{ch}</div>', unsafe_allow_html=True)


def legend(items: list[tuple[str, list[int], bool]]) -> None:
    html = '<div class="legend">'
    for name, rgb, square in items:
        html += (f'<span><span class="sw {"sq" if square else ""}" style="background: rgb({rgb[0]},{rgb[1]},{rgb[2]});'
                 f'"></span>{name}</span>')
    st.markdown(html + "</div>", unsafe_allow_html=True)


def status_box(sol) -> None:
    if sol.status == "optimal":
        st.success(f"{sol.message} · czas {sol.runtime_s:.2f} s", icon="✅")
    elif sol.status == "feasible" and sol.method in ("ELECTRE III", "RSM"):
        st.info(sol.message)
    elif sol.status == "feasible":
        st.warning(sol.message, icon="⏱️")
    elif sol.method == "zachłanny":
        st.info(sol.message)
    else:
        st.error(sol.message, icon="⛔")


def fmt_int(v: float) -> str:
    return f"{v:,.0f}".replace(",", " ")


def fmt_pct(v: float, nd: int = 1) -> str:
    return f"{100 * v:.{nd}f}%".replace(".", ",")
