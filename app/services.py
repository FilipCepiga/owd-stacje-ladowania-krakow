"""Warstwa pośrednia GUI: buforowane wczytywanie danych i wywołania modelu z ``src/ev_krakow``.

Widoki nie zawierają logiki GIS ani optymalizacji – korzystają wyłącznie z funkcji tego modułu.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ev_krakow import mcda  # noqa: E402
from ev_krakow import optimize as op  # noqa: E402
from ev_krakow.config import NO_DATA, dataset_label, load_settings  # noqa: E402
from ev_krakow.data import load_processed, missing_files  # noqa: E402

DATASETS = {"real": ("default", "Dane rzeczywiste – Kraków"), "demo": ("demo", "DEMO – dane syntetyczne")}


ELECTRE = "ELECTRE III (grupa)"
RSM = "RSM (grupa)"
RANKING = (ELECTRE, RSM)
METHODS = ["MILP (leksykograficzny)", "MILP jednocelowy", "Suma ważona (MILP)", "zachłanny", ELECTRE, RSM]
#: metody bez ograniczenia ε (min. udział dzielnicy)
NO_EPS = ("zachłanny", ELECTRE, RSM)
CUSTOM = "WLASNY"


@dataclass(frozen=True)
class Params:
    """Pełny, haszowalny opis jednego przebiegu – klucz buforowania i wpis historii."""
    dataset: str
    threshold: int
    scenario: str                      # id scenariusza z konfiguracji albo CUSTOM
    P: int
    budget: float | None
    variants: tuple[str, ...]
    method: str
    custom_scenario: tuple = ()        # (składnik przyłączeniowy, wyklucz C, limit C | None) dla CUSTOM
    effort_pts: tuple = ()             # ((klucz, punkty), ...) – nadpisanie skali nakładu; () = konfiguracja
    exclude: tuple[str, ...] = ()      # lokalizacje wykluczone przez użytkownika
    force: tuple[str, ...] = ()        # lokalizacje wymuszone przez użytkownika
    min_share: float | None = None     # ε: wymagany udział każdej dzielnicy (metody MILP)
    weights: tuple[float, float, float] = (1.0, 0.0, 0.0)   # suma ważona: pokrycie, równość, nakład
    time_limit: float = 60.0
    experts: tuple = ()                # ((id_eksperta, wiarygodność), ...) – nadpisanie; () = konfiguracja
    gpz_year: int | None = None        # rok przyłączenia: klasy screeningu wg prognozy GPZ; None = rok bazowy


def available_datasets() -> dict[str, bool]:
    return {k: not missing_files(load_settings(cfg).processed_dir) for k, (cfg, _) in DATASETS.items()}


@st.cache_resource(show_spinner="Wczytywanie przetworzonych danych…")
def processed(dataset: str):
    return load_processed(load_settings(DATASETS[dataset][0]))


def settings(dataset: str):
    return processed(dataset).settings


def label(dataset: str) -> str:
    return dataset_label(settings(dataset))


def scenario_cfg(p: Params) -> dict:
    if p.scenario != CUSTOM:
        return settings(p.dataset).scenario(p.scenario)
    conn, excl, lim = p.custom_scenario
    return {"label": "Scenariusz własny", "use_connection_effort": bool(conn), "exclude_unverified": bool(excl),
            "max_unverified": 0 if excl else lim,
            "description": "Ustawiony w panelu bocznym."}


def scenario_label(dataset: str, sid: str) -> str:
    return "Własny" if sid == CUSTOM else f"{sid.split('_')[0]} · {settings(dataset).scenario(sid)['label']}"


def default_effort(dataset: str) -> dict:
    s = settings(dataset)
    d = {v["id"]: int(v["effort_points"]) for v in s["variants"]}
    d["rozbudowa"] = int(s["effort"].get("extension_discount", 0))
    d.update({k: int(v) for k, v in s["effort"]["connection_by_class"].items()})
    return d


def _effort_override(dataset: str, effort_pts: tuple) -> tuple[dict | None, dict | None]:
    if not effort_pts:
        return None, None
    e = dict(effort_pts)
    vids = {v["id"] for v in settings(dataset)["variants"]}
    cfg = {"extension_discount": e["rozbudowa"], "connection_by_class": {k: e[k] for k in ("A", "B", "C")}}
    return cfg, {k: v for k, v in e.items() if k in vids}


@st.cache_resource(show_spinner=False, max_entries=64)
def _instance(dataset, threshold, scenario, custom, variants, effort_pts, exclude, gpz_year=None):
    p = Params(dataset, threshold, scenario, 1, None, variants, METHODS[0], custom, effort_pts, exclude)
    eff, vp = _effort_override(dataset, effort_pts)
    return processed(dataset).instance(threshold, scenario if scenario != CUSTOM else "S1_naklad", list(variants),
                                       scenario=scenario_cfg(p), effort=eff, variant_points=vp, exclude=exclude,
                                       gpz_year=gpz_year)


def instance(p: Params):
    return _instance(p.dataset, p.threshold, p.scenario, p.custom_scenario, p.variants, p.effort_pts, p.exclude,
                     p.gpz_year)


def _kw(p: Params) -> dict:
    o = settings(p.dataset)["optimization"]
    return dict(solver=o["solver"], time_limit=p.time_limit, gap=o["mip_gap"])


def run_method(p: Params, method: str):
    """Jedno rozwiązanie dla parametrów ``p`` wybraną metodą (bez buforowania)."""
    inst = instance(p)
    kw = _kw(p)
    if method == "MILP (leksykograficzny)":
        return op.solve_milp(inst, p.P, p.budget, min_share=p.min_share, force=p.force, **kw)
    if method == "MILP jednocelowy":
        return op.solve_single_objective(inst, p.P, p.budget, min_share=p.min_share, force=p.force, **kw)
    if method == "Suma ważona (MILP)":
        w = p.weights
        return op.solve_weighted(inst, p.P, p.budget, w_cov=w[0], w_eq=w[1], w_eff=w[2], min_share=p.min_share,
                                 force=p.force, **kw)
    if method == "enumeracja":
        return op.solve_enumeration(inst, p.P, p.budget)
    mc = settings(p.dataset)["mcda"]
    rel = dict(p.experts) or None
    if method == ELECTRE:
        return mcda.solve_electre(inst, p.P, p.budget, mc, force=p.force, reliability=rel)
    if method == RSM:
        return mcda.solve_rsm(inst, p.P, p.budget, mc, force=p.force, reliability=rel)
    return op.solve_greedy(inst, p.P, p.budget, force=p.force)


def dominance(p: Params, sol) -> dict:
    """Test dominacji planu (np. z rankingu ELECTRE III / RSM): MILP z tym samym P, nakładem ≤ planu i najsłabszą
    dzielnicą ≥ planu. Jeżeli MILP obejmuje więcej mieszkańców, plan jest zdominowany (Pareto)."""
    if not sol.feasible or not sol.selected:
        return {"tested": False}
    inst = instance(p)
    d = op.solve_milp(inst, p.P, float(sol.effort), min_share=sol.min_share - 1e-9, force=p.force, **_kw(p))
    gain = d.new_covered - sol.new_covered if d.feasible else 0.0
    return {"tested": True, "dominated": bool(d.feasible and gain > 0.5), "milp_new_covered": float(d.new_covered),
            "milp_min_share": float(d.min_share), "milp_effort": int(d.effort), "gain": float(gain),
            "gain_pct": float(gain / sol.new_covered) if sol.new_covered else None,
            "milp_selected": [o.cand_id for o in d.selected]}


@st.cache_resource(show_spinner="Optymalizacja…", max_entries=256)
def solve(p: Params):
    return run_method(p, p.method)


def front_key(p: Params) -> tuple:
    return (p.dataset, p.threshold, p.scenario, p.custom_scenario, p.variants, p.effort_pts, p.exclude, p.force, p.P)


@st.cache_resource(show_spinner="Wyznaczanie frontu metodą ε-ograniczeń…", max_entries=32)
def _front(key: tuple, _p: Params):
    eps = settings(_p.dataset)["optimization"]["epsilon"]
    return op.epsilon_front(instance(_p), _p.P, eps["budget_levels"], eps["equity_steps"], force=_p.force, **_kw(_p))


def front(p: Params):
    return _front(front_key(p), p)


@st.cache_data(show_spinner="Analiza wrażliwości…", max_entries=64)
def sweep(p: Params, param: str, values: tuple, methods: tuple[str, ...]) -> pd.DataFrame:
    """Przelicza model dla kolejnych wartości jednego parametru (pozostałe jak w ``p``)."""
    import dataclasses
    rows = []
    for v in values:
        if param == "w_eq":
            q = dataclasses.replace(p, weights=(round(1 - v, 3), v, p.weights[2]))
        else:
            q = dataclasses.replace(p, **{param: v})
        for m in methods:
            s = solve(dataclasses.replace(q, method=m))
            rows.append({"wartość": v, "metoda": m, "status": s.status, "nowo objęci": round(s.new_covered),
                         "min. udział [%]": round(100 * s.min_share, 2) if s.feasible else None,
                         "nakład [pkt]": s.effort if s.feasible else None, "klasa C": s.n_unverified,
                         "liczba lokalizacji": len(s.selected), "czas [s]": round(s.runtime_s, 3)})
    return pd.DataFrame(rows)


def metrics(sol) -> dict:
    return {"nowo objęci": float(sol.new_covered), "pokrycie": float(sol.total_covered_share),
            "min. udział": float(sol.min_share), "nakład": int(sol.effort), "klasa C": int(sol.n_unverified)}


# --------------------------------------------------------------------------- warstwy mapy (WGS84)
@st.cache_data(show_spinner=False)
def gpz_points(dataset: str) -> list[dict]:
    """GPZ z mapy dostępnych mocy TAURON w otoczeniu miasta (wolna moc SN dla odbiorców, MW)."""
    s = settings(dataset)
    f = s["screening"].get("tauron_file")
    if not f or not (s.raw_dir / f).exists():
        return []
    from ev_krakow.screening import load_tauron_gpz
    g = load_tauron_gpz(s.raw_dir / f, s["crs"]["work"])
    b = processed(dataset).districts.to_crs(4326).total_bounds
    m = g["lng"].between(b[0] - 0.05, b[2] + 0.05) & g["lat"].between(b[1] - 0.03, b[3] + 0.03)
    return [{"name": r.name, "code": r.gpz_code, "mw": r.mw, "lon": r.lng, "lat": r.lat, "group": r.group}
            for r in g[m].itertuples()]



@st.cache_data(show_spinner=False)
def districts_layer(dataset: str) -> list[dict]:
    d = processed(dataset).districts.to_crs(4326)
    out = []
    for r in d.itertuples():
        geoms = getattr(r.geometry, "geoms", [r.geometry])
        for g in geoms:
            out.append({"district": r.district, "polygon": [list(c) for c in g.exterior.coords]})
    return out


@st.cache_data(show_spinner=False)
def cell_polygons(dataset: str) -> pd.DataFrame:
    c = processed(dataset).cells
    g = gpd.GeoSeries(c.geometry, crs=c.crs).to_crs(4326)
    poly = [[list(xy) for xy in (geom.geoms[0] if hasattr(geom, "geoms") else geom).exterior.coords] for geom in g]
    return pd.DataFrame({"polygon": poly, "pop": c["pop"].fillna(-1).to_numpy(),
                         "cell_id": c["cell_id"].to_numpy()})


@st.cache_data(show_spinner=False)
def stations_table(dataset: str) -> pd.DataFrame:
    s = processed(dataset).stations.to_crs(4326)
    df = pd.DataFrame({
        "lon": s.geometry.x, "lat": s.geometry.y, "name": s["name"].fillna("stacja (bez nazwy)"),
        "source": s["source"], "n_points": s["n_points_known"].map(lambda v: NO_DATA if pd.isna(v) else f"{int(v)}"),
        "status": s["status"].fillna(NO_DATA)})
    df["kind"] = "Istniejąca stacja"
    return df


@st.cache_data(show_spinner=False)
def candidates_table(dataset: str) -> pd.DataFrame:
    P = processed(dataset)
    c = P.candidates.to_crs(4326)
    cards = P.cards.set_index("parking_id")
    df = pd.DataFrame({
        "cand_id": c["cand_id"], "name": c["name"], "lon": c.geometry.x, "lat": c.geometry.y,
        "district": c["district"], "kind": c["kind"], "investment_type": c["investment_type"],
        "capacity": c["capacity"].map(lambda v: NO_DATA if pd.isna(v) else f"{int(v)}"),
        "capacity_source": c["capacity_source"], "existing_devices": c["existing_devices"],
        "screening_class": c["screening_class"], "source": c["source"], "source_url": c["source_url"],
        "source_date": c["source_date"], "verification": c["verification"], "entrance_method": c["entrance_method"],
        "snap_dist_m": c["snap_dist_m"].round(0),
    })
    df["infra"] = df["cand_id"].map(lambda i: cards.loc[i, "infrastruktura_typ"] if i in cards.index else NO_DATA)
    df["kw"] = df["cand_id"].map(lambda i: cards.loc[i, "potwierdzona_dodatkowa_moc_kw"] if i in cards.index else NO_DATA)
    return df


def card(dataset: str, cand_id: str) -> dict:
    P = processed(dataset)
    c = P.cards.set_index("parking_id")
    return c.loc[cand_id].to_dict() if cand_id in c.index else {}


def marginal_gain(p: Params, cand_id: str) -> float:
    """Przyrost pokrycia kandydata względem sieci bazowej (bez innych nowych stacji)."""
    inst = instance(p)
    j = inst.cand_ids.index(cand_id)
    return float(inst.pop[inst.cand_cover[j]].sum())


def covered_cells(p: Params, sol) -> tuple[np.ndarray, np.ndarray]:
    """(maska bazowo objętych, maska nowo objętych) w indeksach cells.parquet."""
    P = processed(p.dataset)
    inst = instance(p)
    base = np.zeros(len(P.cells), dtype=bool)
    de = P.dist_existing
    base[de.loc[de["dist_m"] <= p.threshold, "cell_idx"].to_numpy()] = True
    new = np.zeros(len(P.cells), dtype=bool)
    for o in sol.selected:
        new[inst.cell_global[inst.cand_cover[o.cand_idx]]] = True
    return base, new


def selection_table(dataset: str, sol) -> pd.DataFrame:
    cand = candidates_table(dataset).set_index("cand_id")
    rows = []
    for o in sol.selected:
        r = cand.loc[o.cand_id]
        rows.append({"id": o.cand_id, "parking": r["name"], "dzielnica": r["district"], "wariant": o.variant,
                     "typ inwestycji": o.investment_type, "klasa screeningu": o.cls, "nakład [pkt]": o.effort,
                     "lon": round(r["lon"], 6), "lat": round(r["lat"], 6), "źródło": r["source"]})
    return pd.DataFrame(rows)


def district_table(p: Params, sol) -> pd.DataFrame:
    inst = instance(p)
    return pd.DataFrame({"dzielnica": inst.district_names, "ludność": inst.D.astype(int),
                         "udział bazowy [%]": np.round(100 * inst.B / inst.D, 2),
                         "udział po [%]": np.round(100 * sol.district_share, 2),
                         "przyrost [pp]": np.round(100 * (sol.district_share - inst.B / inst.D), 2)})


def geojson_selection(dataset: str, sol, meta: dict) -> str:
    t = selection_table(dataset, sol)
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
              "properties": {k: (v if not isinstance(v, (np.integer, np.floating)) else v.item())
                             for k, v in r.items() if k not in ("lon", "lat")}} for _, r in t.iterrows()]
    return json.dumps({"type": "FeatureCollection", "name": "rekomendowane_lokalizacje",
                       "metadata": meta, "features": feats}, ensure_ascii=False, indent=2)


def registry() -> pd.DataFrame:
    p = ROOT / "data/data_registry.csv"
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


def experiments_summary(dataset: str) -> dict | None:
    p = settings(dataset).exports_dir / "podsumowanie.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
