"""Metody rankingowe MCDA (TOPSIS, UTA*) jako punkt odniesienia dla modelu pokrycia.

Obie metody oceniają KAŻDĄ lokalizację osobno na tych samych kryteriach co model MILP:

* g1 – przyrost pokrycia, gdyby była to jedyna nowa stacja (max),
* g2 – udział objętej ludności w najsłabszej dzielnicy po dodaniu tylko tej stacji (max),
* g3 – nakład w punktach, ze składnikiem przyłączeniowym scenariusza (min).

Plan = P najlepszych pozycji rankingu, z zachowaniem tych samych ograniczeń co MILP (jeden wariant na parking,
limit nakładu, limit lokalizacji klasy C, wymuszenia). Plan jest oceniany funkcją ``optimize.evaluate`` –
każdy mieszkaniec liczony raz. Ranking nie widzi, że dwie sąsiednie lokalizacje obsługują tych samych
mieszkańców (nakładanie się zasięgów) – to jest właśnie różnica względem modelu zbioru (MCLP).
"""
from __future__ import annotations

import time

import numpy as np
import pulp

from . import optimize as op

CRITERIA = [("przyrost pokrycia (sama)", "max"), ("najsłabsza dzielnica (sama)", "max"), ("nakład [pkt]", "min")]


def criteria_matrix(inst: op.Instance) -> np.ndarray:
    """Macierz ocen opcji (wiersze = ``inst.options``) na kryteriach g1..g3."""
    rows = []
    for o in inst.options:
        s = op.evaluate(inst, [o], "ocena")
        rows.append([s.new_covered, s.min_share, float(o.effort)])
    return np.array(rows, dtype=float).reshape(-1, 3)


# --------------------------------------------------------------------------- TOPSIS
def topsis(X: np.ndarray, weights, kinds=("max", "max", "min")) -> np.ndarray:
    """Współczynnik bliskości do rozwiązania idealnego (normalizacja wektorowa, Hwang & Yoon 1981)."""
    w = np.asarray(weights, dtype=float)
    w = w / w.sum() if w.sum() > 0 else np.full(len(w), 1 / len(w))
    norm = np.sqrt((X ** 2).sum(axis=0))
    V = np.where(norm > 0, X / np.where(norm > 0, norm, 1), 0.0) * w
    best = np.array([V[:, k].max() if t == "max" else V[:, k].min() for k, t in enumerate(kinds)])
    worst = np.array([V[:, k].min() if t == "max" else V[:, k].max() for k, t in enumerate(kinds)])
    dp = np.sqrt(((V - best) ** 2).sum(axis=1))
    dm = np.sqrt(((V - worst) ** 2).sum(axis=1))
    return np.where(dp + dm > 0, dm / np.where(dp + dm > 0, dp + dm, 1), 0.0)


# --------------------------------------------------------------------------- UTA*
def uta(X: np.ndarray, ref: list[int], kinds=("max", "max", "min"), segments: int = 3, delta: float = 0.01,
        ties: list[bool] | None = None) -> tuple[np.ndarray, dict]:
    """UTA* (Siskos & Yannacopoulos 1985): addytywna funkcja użyteczności z przedziałami liniowymi, odtwarzająca
    ranking referencyjny decydenta ``ref`` (indeksy wierszy X od najlepszego). ``ties[k]`` = ref[k] ~ ref[k+1].
    Zwraca U dla wszystkich wierszy X oraz opis funkcji cząstkowych i błąd dopasowania."""
    n, m = X.shape
    ties = ties or [False] * (len(ref) - 1)
    lo, hi = X.min(axis=0), X.max(axis=0)
    bps = [np.linspace(lo[k], hi[k], segments + 1) if hi[k] > lo[k] else np.array([lo[k], lo[k] + 1]) for k in range(m)]
    prob = pulp.LpProblem("UTA_star", pulp.LpMinimize)
    # w[k][s] >= 0 – przyrost użyteczności na s-tym odcinku kryterium k (monotoniczność)
    w = [[op._var(prob, f"w_{k}_{s}", 0) for s in range(len(bps[k]) - 1)] for k in range(m)]
    sp = {a: op._var(prob, f"sp_{a}", 0) for a in ref}
    sm = {a: op._var(prob, f"sm_{a}", 0) for a in ref}

    def frac(k: int, v: float) -> list[float]:
        """Współczynniki: u_k(v) = Σ_s frac_s · w_ks (dla 'min' oś odwrócona)."""
        b = bps[k]
        x = v if kinds[k] == "max" else b[0] + b[-1] - v
        out = []
        for s in range(len(b) - 1):
            a0, a1 = b[s], b[s + 1]
            out.append(float(np.clip((x - a0) / (a1 - a0), 0, 1)) if a1 > a0 else 0.0)
        return out

    def U(a: int):
        return pulp.lpSum(c * w[k][s] for k in range(m) for s, c in enumerate(frac(k, X[a, k])))

    prob += pulp.lpSum(sp.values()) + pulp.lpSum(sm.values())
    prob += pulp.lpSum(w[k][s] for k in range(m) for s in range(len(w[k]))) == 1
    for i in range(len(ref) - 1):
        a, b = ref[i], ref[i + 1]
        diff = U(a) - sp[a] + sm[a] - (U(b) - sp[b] + sm[b])
        prob += (diff == 0) if ties[i] else (diff >= delta)
    prob.solve(op._solver("HiGHS", 30, 0.0))
    wv = [[float(v.value() or 0.0) for v in row] for row in w]
    util = np.array([sum(c * wv[k][s] for k in range(m) for s, c in enumerate(frac(k, X[a, k]))) for a in range(n)])
    info = {"blad_dopasowania": float(pulp.value(prob.objective) or 0.0),
            "wagi_kryteriow": [round(sum(r), 4) for r in wv],
            "punkty_zalamania": [list(map(float, b)) for b in bps],
            "przyrosty": wv}
    return util, info


# --------------------------------------------------------------------------- wybór planu z rankingu
def select_from_ranking(inst: op.Instance, score: np.ndarray, P: int, budget: float | None,
                        force: tuple[str, ...] = ()) -> list[op.Option]:
    """P najwyżej ocenionych opcji z zachowaniem ograniczeń modelu (bez optymalizacji zbioru)."""
    lim_c = inst.scenario.get("max_unverified")
    order = sorted(range(len(inst.options)), key=lambda i: (-score[i], inst.options[i].effort, inst.options[i].cand_id))
    forced = [i for i in order if inst.options[i].cand_id in set(force)]
    chosen: list[int] = []
    seen: set[str] = set()
    for i in forced + order:
        o = inst.options[i]
        if o.cand_id in seen or len(chosen) >= P:
            continue
        eff = sum(inst.options[j].effort for j in chosen) + o.effort
        n_c = sum(inst.options[j].cls == "C" for j in chosen) + (o.cls == "C")
        if budget is not None and eff > budget and o.cand_id not in force:
            continue
        if lim_c is not None and n_c > lim_c and o.cand_id not in force:
            continue
        chosen.append(i)
        seen.add(o.cand_id)
    return [inst.options[i] for i in chosen]


def _solution(inst, picked, method, t0, params):
    if not inst.options:
        return op._empty(inst, method, "infeasible", time.time() - t0, params, "brak dopuszczalnych lokalizacji")
    s = op.evaluate(inst, picked, method, status="feasible", runtime=time.time() - t0, optimal=False, params=params,
                    message="Ranking MCDA: P najlepszych lokalizacji ocenianych osobno (bez optymalizacji zbioru)")
    return s


def solve_topsis(inst: op.Instance, P: int, budget: float | None, weights=(0.5, 0.3, 0.2),
                 force: tuple[str, ...] = ()) -> op.Solution:
    t0 = time.time()
    if not inst.options:
        return _solution(inst, [], "TOPSIS", t0, {})
    X = criteria_matrix(inst)
    sc = topsis(X, weights)
    params = {"wagi": tuple(round(float(v), 3) for v in weights)}
    s = _solution(inst, select_from_ranking(inst, sc, P, budget, force), "TOPSIS", t0, params)
    s.params["ranking"] = _ranking(inst, sc)
    return s


def reference_indices(inst: op.Instance, ref_ids: list[str]) -> list[int]:
    """Opcje odpowiadające lokalizacjom rankingu referencyjnego (najtańszy wariant danego parkingu)."""
    out = []
    for cid in ref_ids:
        c = [i for i, o in enumerate(inst.options) if o.cand_id == cid]
        if c:
            out.append(min(c, key=lambda i: inst.options[i].effort))
    return out


def solve_uta(inst: op.Instance, P: int, budget: float | None, ref_ids: list[str],
              force: tuple[str, ...] = (), segments: int = 3) -> op.Solution:
    t0 = time.time()
    if not inst.options:
        return _solution(inst, [], "UTA", t0, {})
    X = criteria_matrix(inst)
    ref = reference_indices(inst, ref_ids)
    if len(ref) < 2:
        return op._empty(inst, "UTA", "infeasible", time.time() - t0, {},
                         "ranking referencyjny ma < 2 dopuszczalne lokalizacje w tym scenariuszu")
    util, info = uta(X, ref, segments=segments)
    s = _solution(inst, select_from_ranking(inst, util, P, budget, force), "UTA", t0,
                  {"ranking_referencyjny": [inst.options[i].cand_id for i in ref], **{k: info[k] for k in
                                                                                     ("blad_dopasowania", "wagi_kryteriow")}})
    s.params["ranking"] = _ranking(inst, util)
    return s


def _ranking(inst: op.Instance, score: np.ndarray, top: int = 15) -> list[tuple[str, str, float]]:
    order = np.argsort(-score)[:top]
    return [(inst.options[i].cand_id, inst.options[i].variant, round(float(score[i]), 4)) for i in order]
