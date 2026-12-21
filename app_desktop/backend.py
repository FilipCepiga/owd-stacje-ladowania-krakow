"""Backend aplikacji okienkowej: API wywoływane z interfejsu (pywebview ``js_api``).

Cała logika GIS i optymalizacji pochodzi z ``src/ev_krakow`` przez ``app/services.py`` – tę samą warstwę,
z której korzysta wersja Streamlit. Ten moduł tylko tłumaczy parametry z interfejsu na ``services.Params``
i zamienia wyniki na słowniki JSON.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import logging
import math
import sys
import threading
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import streamlit.logger as _stlog  # noqa: E402

_stlog.set_log_level("error")   # bufory Streamlit działają tu w trybie „bare” – bez ostrzeżeń w konsoli

import services as sv  # noqa: E402
from ev_krakow.config import NO_DATA  # noqa: E402

# services używa buforów Streamlit; poza `streamlit run` działają one w trybie „bare” – wyciszamy ostrzeżenia.
for _name in ("streamlit", "streamlit.runtime.caching.cache_data_api",
              "streamlit.runtime.scriptrunner_utils.script_run_context"):
    logging.getLogger(_name).setLevel(logging.ERROR)

ENUM_MAX_OPTIONS = 22
ATTRIBUTION = "© OpenStreetMap contributors © CARTO · Dane: GUS NSP 2021, ZTP, BIP, MSIP, OSM (ODbL)"
_LOCK = threading.RLock()


# --------------------------------------------------------------------------- konwersje
def clean(o):
    """Rekurencyjnie zamienia typy numpy/pandas na typy JSON (NaN → None)."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [clean(v) for v in o]
    if isinstance(o, np.ndarray):
        return [clean(v) for v in o.tolist()]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if o is pd.NaT:
        return None
    return o


def params_from(d: dict) -> sv.Params:
    """Słownik z interfejsu → ``services.Params`` (te same pola co w wersji Streamlit)."""
    ds = d.get("dataset") or "real"
    s = sv.settings(ds)
    variants = tuple(d.get("variants") or s["base_variants"])
    custom = ()
    if d.get("scenario") == sv.CUSTOM:
        c = d.get("custom") or {}
        excl = bool(c.get("exclude_c", False))
        lim = None if excl or c.get("limit_c") is None else int(c["limit_c"])
        custom = (bool(c.get("connection", True)), excl, lim)
    eff = d.get("effort") or {}
    default = sv.default_effort(ds)
    eff_now = {k: int(eff.get(k, v)) for k, v in default.items()}
    effort_pts = () if eff_now == default else tuple(sorted(eff_now.items()))
    force = tuple(d.get("force") or ())
    exclude = tuple(c for c in (d.get("exclude") or ()) if c not in force)
    budget = d.get("budget")
    ms = d.get("min_share")
    method = d.get("method") or sv.METHODS[0]
    if method in sv.NO_EPS:
        ms = None
    w = d.get("weights") or [1.0, 0.0, 0.0]
    return sv.Params(ds, int(d.get("threshold") or s["coverage"]["default_threshold_m"]), d.get("scenario") or "S1_naklad",
                     int(d.get("P") or 3), float(budget) if budget is not None else None, variants, method, custom,
                     effort_pts, exclude, force, float(ms) if ms is not None else None,
                     tuple(float(x) for x in w), float(d.get("time_limit") or 60),
                     tuple(sorted((str(k), float(v)) for k, v in (d.get("experts") or {}).items())),
                     int(d["gpz_year"]) if d.get("gpz_year") else None)


def _names(ds: str) -> dict:
    return sv.candidates_table(ds).set_index("cand_id")["name"].to_dict()


def _sol_summary(p: sv.Params, sol, names: dict | None = None) -> dict:
    names = names or _names(p.dataset)
    return {"method": sol.method, "status": sol.status, "message": sol.message, "feasible": sol.feasible,
            "new_covered": round(sol.new_covered), "total_share": sol.total_covered_share,
            "min_share": sol.min_share, "worst": sol.worst_district, "effort": sol.effort,
            "n_unverified": sol.n_unverified, "runtime": sol.runtime_s, "n_selected": len(sol.selected),
            "selected": [o.cand_id for o in sol.selected],
            "names": [names.get(o.cand_id, o.cand_id) for o in sol.selected]}


class Api:
    """Metody tej klasy są dostępne w interfejsie jako ``window.pywebview.api.<nazwa>``."""

    def __init__(self) -> None:
        self._window = None

    # ------------------------------------------------------------------ dane startowe
    def bootstrap(self) -> dict:
        with _LOCK:
            avail = sv.available_datasets()
            ds = [{"id": k, "label": lab, "available": bool(avail[k])} for k, (_, lab) in sv.DATASETS.items()]
            first = next((d["id"] for d in ds if d["available"]), None)
            return clean({"datasets": ds, "default": first, "methods": sv.METHODS, "custom": sv.CUSTOM,
                          "attribution": ATTRIBUTION})

    def meta(self, dataset: str) -> dict:
        """Wszystko, co interfejs potrzebuje do zbudowania panelu i mapy dla zbioru danych."""
        with _LOCK:
            s = sv.settings(dataset)
            P = sv.processed(dataset)
            cand = sv.candidates_table(dataset)
            st = sv.stations_table(dataset)
            cells = sv.cell_polygons(dataset)
            cell_feats = [{"type": "Feature", "id": int(i),
                           "geometry": {"type": "Polygon", "coordinates": [[[round(x, 6), round(y, 6)] for x, y in poly]]},
                           "properties": {"i": int(i), "pop": float(pop) if pop >= 0 else None}}
                          for i, (poly, pop) in enumerate(zip(cells["polygon"], cells["pop"]))]
            dist_feats = [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [d["polygon"]]},
                           "properties": {"name": d["district"]}} for d in sv.districts_layer(dataset)]
            vlab = {v["id"]: v["label"] for v in s["variants"]}
            elab = {**{v["id"]: f"Instalacja {v['label']}" for v in s["variants"]}, "rozbudowa": "Rozbudowa (korekta)",
                    "A": "Przyłączenie – klasa A", "B": "Przyłączenie – klasa B", "C": "Przyłączenie – klasa C"}
            lons = np.concatenate([cand["lon"].to_numpy(), st["lon"].to_numpy()])
            lats = np.concatenate([cand["lat"].to_numpy(), st["lat"].to_numpy()])
            b = P.districts.to_crs(4326).total_bounds
            return clean({
                "dataset": dataset, "label": sv.label(dataset), "is_demo": dataset == "demo",
                "threshold": {"min": 1000, "max": int(max(s["coverage"]["thresholds_m"])),
                              "default": int(s["coverage"]["default_threshold_m"]), "step": 100},
                "scenarios": [{"id": k, "short": k.split("_")[0], "label": v["label"], "description": v["description"]}
                              for k, v in s["energy_scenarios"].items()],
                "variants": [{"id": k, "label": v} for k, v in vlab.items()],
                "base_variants": list(s["base_variants"]),
                "variant_choice": len(s["variants"]) > 1,
                "mcda": {"experts": [{"id": e["id"], "name": e.get("name", e["id"]),
                                      "reliability": float(e["reliability"])} for e in s["mcda"]["experts"]]},
                "gpz": sv.gpz_points(dataset),
                "gpz_years": sv.processed(dataset).gpz_years(),
                "effort": [{"key": k, "label": elab.get(k, k), "default": v,
                            "min": -10 if k == "rozbudowa" else 0, "max": 0 if k == "rozbudowa" else 30}
                           for k, v in sv.default_effort(dataset).items()],
                "solver": s["optimization"]["solver"], "gap": s["optimization"]["mip_gap"],
                "bounds": [float(b[0]), float(b[1]), float(b[2]), float(b[3])],
                "center": [float(np.mean(lons)), float(np.mean(lats))],
                "candidates": [{"id": r.cand_id, "name": r.name, "lon": r.lon, "lat": r.lat, "district": r.district,
                                "kind": r.kind, "cls": r.screening_class, "investment_type": r.investment_type,
                                "capacity": r.capacity, "source": r.source} for r in cand.itertuples()],
                "stations": [{"lon": r.lon, "lat": r.lat, "name": r.name, "source": r.source, "n_points": r.n_points,
                              "status": r.status} for r in st.itertuples()],
                "cells": {"type": "FeatureCollection", "features": cell_feats},
                "districts": {"type": "FeatureCollection", "features": dist_feats},
                "n_cells": len(cells), "population": float(P.cells["pop"].fillna(0).sum()),
                "n_districts": len(P.districts),
            })

    # ------------------------------------------------------------------ rozwiązanie bieżące
    def _current(self, d: dict):
        p = params_from(d)
        sol = sv.solve(p)
        source = f"{p.method} (panel)"
        fi = d.get("front_idx")
        if fi is not None:
            f, _ = sv.front(p)
            if 0 <= int(fi) < len(f):
                sol = f[int(fi)]
                source = f"front ε-ograniczeń, rozwiązanie nr {int(fi) + 1}"
        return p, sol, source

    def solve(self, d: dict) -> dict:
        with _LOCK:
            p, sol, source = self._current(d)
            inst = sv.instance(p)
            base, new = sv.covered_cells(p, sol)
            cand = sv.candidates_table(p.dataset).set_index("cand_id")
            vlab = {v["id"]: v["label"] for v in sv.settings(p.dataset)["variants"]}
            sel = []
            for o in sol.selected:
                r = cand.loc[o.cand_id]
                sel.append({"id": o.cand_id, "name": r["name"], "district": r["district"], "variant": o.variant,
                            "variant_label": vlab.get(o.variant, o.variant), "investment_type": o.investment_type,
                            "cls": o.cls, "effort": o.effort, "lon": r["lon"], "lat": r["lat"],
                            "forced": o.cand_id in p.force})
            dist = sv.district_table(p, sol)
            return clean({
                **_sol_summary(p, sol), "source": source, "label": sv.label(p.dataset),
                "base_share": inst.base_covered / inst.total_pop, "base_min_share": inst.base_min_share(),
                "total_pop": inst.total_pop, "P": p.P, "threshold": p.threshold,
                "n_cells_relevant": inst.meta.get("n_cells_relevant"), "n_options": inst.meta.get("n_options"),
                "selected_full": sel,
                "base_cells": np.flatnonzero(base).tolist(), "new_cells": np.flatnonzero(new & ~base).tolist(),
                "districts": dist.rename(columns={"dzielnica": "name", "ludność": "pop", "udział bazowy [%]": "base",
                                                  "udział po [%]": "after", "przyrost [pp]": "gain"}).to_dict("records"),
                "excluded": list(p.exclude), "forced": list(p.force),
            })

    def card(self, d: dict, cand_id: str) -> dict:
        with _LOCK:
            p = params_from(d)
            row = sv.candidates_table(p.dataset).set_index("cand_id").loc[cand_id].to_dict()
            c = sv.card(p.dataset, cand_id)
            try:
                gain = sv.marginal_gain(p, cand_id)
            except ValueError:   # kandydat wykluczony z instancji
                gain = None
            return clean({"id": cand_id, **row, "card": {k: (NO_DATA if (isinstance(v, float) and math.isnan(v)) else v)
                                                       for k, v in c.items()}, "gain": gain})

    # ------------------------------------------------------------------ laboratorium
    def compare_methods(self, d: dict) -> dict:
        with _LOCK:
            p, cur, _ = self._current(d)
            inst = sv.instance(p)
            methods = list(sv.METHODS)
            enum_ok = len(inst.options) <= ENUM_MAX_OPTIONS and p.P <= 6 and not p.force and p.min_share is None
            if enum_ok:
                methods.append("enumeracja")
            names = _names(p.dataset)
            ref = {o.cand_id for o in cur.selected}
            rows = []
            for m in methods:
                r = sv.solve(dataclasses.replace(p, method=m))
                ids = {o.cand_id for o in r.selected}
                row = {**_sol_summary(p, r, names), "method": m,
                       "common": f"{len(ids & ref)}/{max(len(ids), len(ref))}"}
                if m in sv.RANKING or m == "zachłanny":
                    dm = sv.dominance(p, r)
                    if dm.get("tested"):
                        dm["milp_names"] = [names.get(c, c) for c in dm["milp_selected"]]
                    row["dominance"] = dm
                if m in sv.RANKING:
                    row["ranking"] = [{"id": c, "name": names.get(c, c), "variant": v, "score": sc}
                                      for c, v, sc in r.params.get("ranking", [])]
                    row["params"] = {k: v for k, v in r.params.items() if k != "ranking"}
                rows.append(row)
            best = max((r["new_covered"] for r in rows if r["feasible"]), default=0)
            for r in rows:
                r["gap"] = r["new_covered"] - best
            return clean({"rows": rows, "enum": enum_ok, "n_options": len(inst.options),
                          "weights": list(p.weights)})

    def sweep(self, d: dict, param: str, methods: list) -> dict:
        with _LOCK:
            p = params_from(d)
            s = sv.settings(p.dataset)
            rmax = int(max(s["coverage"]["thresholds_m"]))
            zb = sv.instance(p).base_min_share()
            specs = {
                "P": ("Liczba inwestycji P", tuple(range(1, 11)), p.P, 1),
                "budget": ("Limit nakładu [pkt]", tuple(float(v) for v in range(30, 301, 15)), p.budget, 1),
                "threshold": ("Próg dojazdu [km]", tuple(range(1000, rmax + 1, 250)), p.threshold, 0.001),
                "min_share": ("ε: min. udział dzielnicy [%]",
                              tuple(float(round(v, 5)) for v in np.linspace(zb, min(zb + 0.4, 1.0), 13)),
                              p.min_share, 100),
                "w_eq": ("Waga równości (suma ważona)", tuple(round(v, 2) for v in np.linspace(0, 1, 11)),
                         p.weights[1], 1),
            }
            label, values, current, scale = specs[param]
            ms = [m for m in methods if not (param == "min_share" and m in sv.NO_EPS)]
            if param == "w_eq":
                ms = ["Suma ważona (MILP)"]
            df = sv.sweep(p, param, values, tuple(ms))
            series = []
            for m in ms:
                g = df[df["metoda"] == m]
                series.append({"method": m, "points": [
                    {"x": float(r["wartość"]) * scale, "status": r["status"], "new_covered": r["nowo objęci"],
                     "min_share": r["min. udział [%]"], "effort": r["nakład [pkt]"], "n": r["liczba lokalizacji"]}
                    for _, r in g.iterrows()]})
            return clean({"label": label, "series": series,
                          "current": None if current is None else float(current) * scale})

    # ------------------------------------------------------------------ front Pareto
    def front(self, d: dict) -> dict:
        with _LOCK:
            p = params_from(d)
            f, runs = sv.front(p)
            eps = sv.settings(p.dataset)["optimization"]["epsilon"]
            names = _names(p.dataset)
            return clean({"points": [{"nr": k + 1, **_sol_summary(p, s, names)} for k, s in enumerate(f)],
                          "n_runs": len(runs), "budget_levels": eps["budget_levels"],
                          "equity_steps": eps["equity_steps"]})

    # ------------------------------------------------------------------ porównanie scenariuszy
    def compare_scenarios(self, d: dict) -> dict:
        with _LOCK:
            p, sol, _ = self._current(d)
            s = sv.settings(p.dataset)
            names = _names(p.dataset)
            sids = list(s["energy_scenarios"]) + ([sv.CUSTOM] if p.scenario == sv.CUSTOM else [])
            sols = {sid: sv.solve(dataclasses.replace(p, scenario=sid)) for sid in sids}
            ref = {o.cand_id for o in sols["S0_ignoruj"].selected}
            rows = []
            for sid in sids:
                r = sols[sid]
                ids = {o.cand_id for o in r.selected}
                rows.append({**_sol_summary(p, r, names), "id": sid,
                             "label": sv.scenario_label(p.dataset, sid),
                             "change": "ten sam plan" if ids == ref else f"−{len(ref - ids)} / +{len(ids - ref)}"})
            dt_cur = sv.district_table(p, sol).set_index("dzielnica")
            dt0 = sv.district_table(dataclasses.replace(p, scenario="S0_ignoruj"), sols["S0_ignoruj"]).set_index("dzielnica")
            dists = [{"name": n, "pop": int(r["ludność"]), "base": r["udział bazowy [%]"], "after": r["udział po [%]"],
                      "s0": dt0.loc[n, "udział po [%]"]} for n, r in dt_cur.iterrows()]
            inst = sv.instance(p)
            return clean({"rows": rows, "districts": dists, "scenario": p.scenario,
                          "base_share": inst.base_covered / inst.total_pop, "base_min_share": inst.base_min_share()})

    # ------------------------------------------------------------------ dane i metodologia
    def data_info(self, dataset: str) -> dict:
        with _LOCK:
            P = sv.processed(dataset)
            reg = sv.registry()
            return clean({"manifest": P.manifest, "registry": reg.fillna("").to_dict("records"),
                          "scenarios": [{"id": k, **v} for k, v in sv.settings(dataset)["energy_scenarios"].items()],
                          "cards_columns": list(P.cards.columns),
                          "cards": P.cards.astype(object).where(P.cards.notna(), NO_DATA).to_dict("records")})

    # ------------------------------------------------------------------ eksport
    def export(self, d: dict, kind: str) -> dict:
        """Zapisuje plik przez systemowe okno „Zapisz jako”. Zwraca ścieżkę albo informację o anulowaniu."""
        import webview
        with _LOCK:
            p, sol, source = self._current(d)
            lab = sv.label(p.dataset)
            meta = {"zbior_danych": lab, "wygenerowano": dt.datetime.now().isoformat(timespec="seconds"),
                    "prog_m": p.threshold, "scenariusz": p.scenario, "P": p.P,
                    "budzet_pkt": p.budget if p.budget is not None else "brak", "warianty": list(p.variants),
                    "metoda": sol.method, "status": sol.status,
                    "eps_min_udzial": p.min_share if p.min_share is not None else "brak",
                    "wagi_suma_wazona": list(p.weights) if p.method == "Suma ważona (MILP)" else "nie dotyczy",
                    "skala_nakladu": dict(p.effort_pts) if p.effort_pts else "konfiguracja",
                    "scenariusz_wlasny": list(p.custom_scenario) if p.custom_scenario else "nie dotyczy",
                    "wymuszone": list(p.force), "wykluczone": list(p.exclude), "zrodlo_rozwiazania": source,
                    "nowo_objeci": round(sol.new_covered), "pokrycie_calkowite": round(sol.total_covered_share, 5),
                    "min_udzial_dzielnicy": round(sol.min_share, 5), "najslabsza_dzielnica": sol.worst_district,
                    "naklad_pkt": sol.effort, "niezweryfikowane_C": sol.n_unverified}
            stamp = f"{p.dataset}_{p.scenario}_R{p.threshold}_P{p.P}"
            if kind == "sites_csv":
                t = sv.selection_table(p.dataset, sol)
                t.insert(0, "zbior_danych", lab)
                name, text = f"lokalizacje_{stamp}.csv", t.to_csv(index=False)
            elif kind == "metrics_csv":
                name, text = f"metryki_{stamp}.csv", pd.DataFrame([meta]).to_csv(index=False)
            elif kind == "districts_csv":
                t = sv.district_table(p, sol)
                t.insert(0, "zbior_danych", lab)
                name, text = f"dzielnice_{stamp}.csv", t.to_csv(index=False)
            elif kind == "geojson":
                name, text = f"lokalizacje_{stamp}.geojson", sv.geojson_selection(p.dataset, sol, meta)
            else:
                return {"ok": False, "message": f"Nieznany format: {kind}"}
        if self._window is None:
            return {"ok": False, "message": "Brak okna aplikacji."}
        res = self._window.create_file_dialog(webview.FileDialog.SAVE, directory=str(Path.home() / "Downloads"),
                                             save_filename=name)
        if not res:
            return {"ok": False, "message": "Anulowano."}
        path = Path(res if isinstance(res, str) else res[0])
        path.write_text(text, encoding="utf-8")
        return {"ok": True, "path": str(path)}

    def export_preview(self, d: dict) -> dict:
        with _LOCK:
            p, sol, source = self._current(d)
            t = sv.selection_table(p.dataset, sol)
            return clean({"rows": t.to_dict("records"), "columns": list(t.columns), "source": source,
                          "label": sv.label(p.dataset)})

    def open_url(self, url: str) -> None:
        import webbrowser
        if url.startswith(("https://", "http://")):
            webbrowser.open(url)
