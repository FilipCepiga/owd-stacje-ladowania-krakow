"""Testy backendu aplikacji okienkowej (app_desktop/backend.py) – bez otwierania okna."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app_desktop"))

backend = pytest.importorskip("backend")


@pytest.fixture(scope="module")
def api():
    a = backend.Api()
    if not a.bootstrap()["default"]:
        pytest.skip("brak przetworzonych danych")
    return a


@pytest.fixture(scope="module")
def ds(api):
    return api.bootstrap()["default"]


def base(ds, **kw):
    d = {"dataset": ds, "threshold": 1500, "scenario": "S1_naklad", "P": 3, "method": "MILP (leksykograficzny)"}
    d.update(kw)
    return d


def test_meta_is_json_and_complete(api, ds):
    m = api.meta(ds)
    json.dumps(m)
    assert m["cells"]["features"] and m["candidates"] and m["scenarios"]
    assert m["threshold"]["min"] <= m["threshold"]["default"] <= m["threshold"]["max"]


def test_params_match_streamlit_semantics(ds):
    p = backend.params_from(base(ds, method="zachłanny", min_share=0.1, force=["X"], exclude=["X", "Y"]))
    assert p.min_share is None            # ε nie dotyczy heurystyki zachłannej
    assert p.exclude == ("Y",)            # wymuszenie ma pierwszeństwo przed wykluczeniem
    assert p.effort_pts == ()             # domyślna skala = klucz bufora jak w Streamlit


def test_solve_is_consistent_with_services(api, ds):
    import services as sv
    r = api.solve(base(ds))
    s = sv.solve(backend.params_from(base(ds)))
    json.dumps(r)
    assert r["new_covered"] == round(s.new_covered)
    assert r["selected"] == [o.cand_id for o in s.selected]
    assert len(r["selected_full"]) == r["n_selected"] <= 3
    assert not set(r["new_cells"]) & set(r["base_cells"])


def test_force_and_exclude_from_ui(api, ds):
    r = api.solve(base(ds))
    first = r["selected"][0]
    ex = api.solve(base(ds, exclude=[first]))
    assert first not in ex["selected"]
    other = next(c["id"] for c in api.meta(ds)["candidates"] if c["id"] not in r["selected"])
    fo = api.solve(base(ds, force=[other]))
    assert other in fo["selected"]


def test_lab_front_and_scenarios(api, ds):
    cm = api.compare_methods(base(ds))
    assert {r["method"] for r in cm["rows"]} >= set(backend.sv.METHODS)
    sw = api.sweep(base(ds), "P", ["MILP (leksykograficzny)"])
    pts = sw["series"][0]["points"]
    assert len(pts) == 10 and all(a["new_covered"] <= b["new_covered"] for a, b in zip(pts, pts[1:]))
    f = api.front(base(ds))
    assert f["points"]
    pick = api.solve(base(ds, front_idx=0))
    assert pick["selected"] == f["points"][0]["selected"] and "front" in pick["source"]
    sc = api.compare_scenarios(base(ds))
    assert any(r["id"] == "S0_ignoruj" for r in sc["rows"])
    json.dumps([cm, sw, f, sc])
