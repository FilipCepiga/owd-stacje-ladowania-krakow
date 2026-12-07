from __future__ import annotations

import copy

import numpy as np
import pytest

from ev_krakow import optimize as op
from ev_krakow.config import load_settings


def make_instance(pop, district, covers, options, D=None, B=None, scenario=None, names=None):
    """Ręcznie zbudowana instancja: covers[j] = lista pozycji komórek objętych przez kandydata j."""
    pop = np.asarray(pop, dtype=float)
    district = np.asarray(district, dtype=int)
    K = int(district.max()) + 1 if len(district) else 1
    if D is None:
        D = np.bincount(district, weights=pop, minlength=K)
    if B is None:
        B = np.zeros(K)
    opts = [op.Option(*o) for o in options]
    return op.Instance(1500.0, "test", scenario or {}, pop, np.arange(len(pop)), district,
                       [f"C{j}" for j in range(len(covers))], [np.asarray(c, dtype=int) for c in covers],
                       opts, names or [f"D{k}" for k in range(K)], np.asarray(D, float), np.asarray(B, float))


def opt(j, effort=10, cls="B", inv="nowa instalacja", variant="ac2x11", kw=22.0):
    return (j, f"C{j}", variant, effort, kw, cls, inv)


@pytest.fixture
def tmp_demo_settings(tmp_path):
    s = load_settings("demo")
    s.raw = copy.deepcopy(s.raw)
    for k in ("raw", "processed", "exports", "figures"):
        s.raw["paths"][k] = str(tmp_path / k)
    return s
