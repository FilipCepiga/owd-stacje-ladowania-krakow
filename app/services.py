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

from ev_krakow import optimize as op  # noqa: E402
from ev_krakow.config import NO_DATA, dataset_label, load_settings  # noqa: E402
from ev_krakow.data import load_processed, missing_files  # noqa: E402

DATASETS = {"real": ("default", "Dane rzeczywiste – Kraków"), "demo": ("demo", "DEMO – dane syntetyczne")}


@dataclass(frozen=True)
class Params:
    dataset: str
    threshold: int
    scenario: str
    P: int
    budget: float | None
    variants: tuple[str, ...]
    method: str


def available_datasets() -> dict[str, bool]:
    return {k: not missing_files(load_settings(cfg).processed_dir) for k, (cfg, _) in DATASETS.items()}


@st.cache_resource(show_spinner="Wczytywanie przetworzonych danych…")
def processed(dataset: str):
    return load_processed(load_settings(DATASETS[dataset][0]))


def settings(dataset: str):
    return processed(dataset).settings


def label(dataset: str) -> str:
    return dataset_label(settings(dataset))


@st.cache_resource(show_spinner=False)
def instance(dataset: str, threshold: int, scenario: str, variants: tuple[str, ...]):
    return processed(dataset).instance(threshold, scenario, list(variants))


def _kw(dataset: str) -> dict:
    o = settings(dataset)["optimization"]
    return dict(solver=o["solver"], time_limit=o["time_limit_s"], gap=o["mip_gap"])


@st.cache_resource(show_spinner="Optymalizacja…")
def solve(p: Params):
    inst = instance(p.dataset, p.threshold, p.scenario, p.variants)
    if p.method == "MILP (leksykograficzny)":
        return op.solve_milp(inst, p.P, p.budget, **_kw(p.dataset))
    if p.method == "MILP jednocelowy":
        return op.solve_single_objective(inst, p.P, p.budget, **_kw(p.dataset))
    return op.solve_greedy(inst, p.P, p.budget)


@st.cache_resource(show_spinner="Wyznaczanie frontu metodą ε-ograniczeń…")
def front(dataset: str, threshold: int, scenario: str, P: int, variants: tuple[str, ...]):
    inst = instance(dataset, threshold, scenario, variants)
    eps = settings(dataset)["optimization"]["epsilon"]
    f, runs = op.epsilon_front(inst, P, eps["budget_levels"], eps["equity_steps"], **_kw(dataset))
    return f, runs


# --------------------------------------------------------------------------- warstwy mapy (WGS84)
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


def marginal_gain(dataset: str, threshold: int, scenario: str, variants: tuple[str, ...], cand_id: str) -> float:
    """Przyrost pokrycia kandydata względem sieci bazowej (bez innych nowych stacji)."""
    inst = instance(dataset, threshold, scenario, variants)
    j = inst.cand_ids.index(cand_id)
    return float(inst.pop[inst.cand_cover[j]].sum())


def covered_cells(dataset: str, threshold: int, scenario: str, variants: tuple[str, ...], sol) -> tuple[np.ndarray, np.ndarray]:
    """(maska bazowo objętych, maska nowo objętych) w indeksach cells.parquet."""
    P = processed(dataset)
    inst = instance(dataset, threshold, scenario, variants)
    base = np.zeros(len(P.cells), dtype=bool)
    de = P.dist_existing
    base[de.loc[de["dist_m"] <= threshold, "cell_idx"].to_numpy()] = True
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


def district_table(dataset: str, threshold: int, scenario: str, variants: tuple[str, ...], sol) -> pd.DataFrame:
    inst = instance(dataset, threshold, scenario, variants)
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
