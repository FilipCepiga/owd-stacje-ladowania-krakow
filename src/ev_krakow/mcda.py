"""Grupowe metody rankingowe (wielu ekspertów): ELECTRE III i RSM, porównywane z modelem pokrycia MILP.

Każda lokalizacja (opcja ``inst.options``) jest oceniana osobno na kryteriach:

* g1 – przyrost pokrycia, gdyby była to jedyna nowa stacja (max),
* g2 – udział objętej ludności w najsłabszej dzielnicy po dodaniu tylko tej stacji (max),
* g3 – nakład w punktach, ze składnikiem przyłączeniowym scenariusza (min),
* g4 – odległość od udokumentowanej infrastruktury SN [m] (GESUT / OSM, ``collect-energy``) (min);
  pomijane, gdy brak danych.

Oceny przeliczamy na skalę względną ℓ ∈ [0, 1] (1 = najlepsza wartość w zbiorze, 0 = najgorsza). W tej skali
eksperci podają progi ELECTRE i punkty odniesienia RSM, więc ich preferencje nie zależą od progu dojazdu R.

**Grupa ekspertów** (``configs/default.yaml``, ``mcda.experts``): każdy ekspert e ma współczynnik wiarygodności ρ_e,
wagi kryteriów i progi veta (ELECTRE III) oraz klasy punktów odniesienia (RSM).

* **ELECTRE III (grupowy)** – Roy (1978); Figueira, Mousseau, Roy (2005). Dla każdego eksperta macierz
  wiarygodności przewyższania σ_e(a, b) (zgodność ze progami q, p; niezgodność z progiem veta v). Macierz grupowa
  σ_G = Σ ρ_e σ_e / Σ ρ_e, ranking przez destylację zstępującą i wstępującą; ranking końcowy = średnia pozycji
  w obu destylacjach (remisy rozstrzyga przepływ netto Σσ(a,·) − Σσ(·,a)).
* **RSM (grupowy)** – metoda zbiorów odniesienia, instrukcja ćw. 4 (rozdz. 4–5, warianty RSM w 5.2,
  współczynniki wiarygodności ekspertów w 6.1/7.1); Skulimowski (1996, 1997). Dla eksperta e klasy:
  1 = punkty aspiracji, 2 = status quo, 3 = punkty niepożądane. Wynik eksperta S_e(u) = (L − 1 − i) + f_i(u),
  f_i = d(u, A_{i+1}) / (d(u, A_i) + d(u, A_{i+1})) w warstwie i (wariant rozszerzony, odległości od zbiorów),
  poza obszarem porównywalnym – rozciągnięcie prostopadłościanu wzdłuż przekątnej (5.1.2). Wynik grupy
  S_G = Σ ρ_e S_e / Σ ρ_e (λ > 0 – waga odległości od klasy gorszej, rozdz. 6).

Plan = P najlepszych pozycji rankingu grupowego, z tymi samymi ograniczeniami co MILP (jeden wariant na parking,
limit nakładu, limit lokalizacji klasy C, wymuszenia). Ranking nie widzi nakładania się zasięgów – to różnica
względem modelu zbioru (MCLP), sprawdzana testem dominacji.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np
from scipy.stats import kendalltau

from . import optimize as op

ELECTRE = "ELECTRE III"
RSM = "RSM"
CRITERIA = [("g1 przyrost pokrycia (sama)", "max"), ("g2 najsłabsza dzielnica (sama)", "max"),
            ("g3 nakład [pkt]", "min"), ("g4 odległość od sieci SN [m]", "min")]


# =========================================================================== kryteria
def criteria_matrix(inst: op.Instance) -> tuple[np.ndarray, list[int]]:
    """Macierz ocen (wiersze = ``inst.options``) i lista użytych kryteriów (g4 tylko, gdy są dane)."""
    rows = []
    for o in inst.options:
        s = op.evaluate(inst, [o], "ocena")
        rows.append([s.new_covered, s.min_share, float(o.effort), float(o.dist_sn_m)])
    X = np.array(rows, dtype=float).reshape(-1, 4)
    used = [0, 1, 2]
    if len(X) and np.isfinite(X[:, 3]).any():
        worst = np.nanmax(X[:, 3])
        X[:, 3] = np.where(np.isfinite(X[:, 3]), X[:, 3], worst)   # brak pomiaru = poza oknem zapytania
        used.append(3)
    return X, used


def relative_levels(X: np.ndarray, kinds, bounds=None) -> np.ndarray:
    """ℓ ∈ [0,1], 1 = najlepsza wartość w zbiorze. Kryterium stałe -> ℓ = 1 (nie różnicuje).
    ``bounds[k] = (lo, hi)`` – stała skala kryterium zamiast zakresu w zbiorze (dla g4: okno zapytania 0–250 m,
    żeby jedna skrajna wartość nie przeskalowała oceny wszystkich lokalizacji)."""
    L = np.ones_like(X, dtype=float)
    for k, t in enumerate(kinds):
        lo, hi = X[:, k].min(), X[:, k].max()
        if bounds is not None and bounds[k] is not None:
            lo, hi = bounds[k]
        if hi - lo > 1e-12:
            L[:, k] = (X[:, k] - lo) / (hi - lo) if t == "max" else (hi - X[:, k]) / (hi - lo)
    L = np.clip(L, 0.0, 1.0)
    return L


@dataclass
class Expert:
    id: str
    name: str
    reliability: float
    weights: np.ndarray            # wagi kryteriów (ELECTRE III)
    veto: np.ndarray               # próg veta v_k w skali ℓ (inf = brak veta)
    classes: list[np.ndarray]      # RSM: [aspiracja, status quo, niepożądane] – punkty w skali ℓ

    @classmethod
    def from_cfg(cls, d: dict, used: list[int]) -> "Expert":
        w = np.asarray(d["weights"], float)[used]
        v = np.array([np.inf if x is None else float(x) for x in d.get("veto", [None] * 4)])[used]
        ref = d["reference"]
        classes = [np.atleast_2d(np.asarray(ref[k], float))[:, used] for k in ("aspiracja", "status_quo", "niepozadane")]
        return cls(d["id"], d.get("name", d["id"]), float(d.get("reliability", 1.0)), w / w.sum(), v, classes)


def load_experts(cfg: dict, used: list[int], active: list[str] | None = None,
                 reliability: dict[str, float] | None = None) -> list[Expert]:
    ex = [Expert.from_cfg(d, used) for d in cfg["experts"]]
    if active is not None:
        ex = [e for e in ex if e.id in set(active)]
    for e in ex:
        if reliability and e.id in reliability:
            e.reliability = float(reliability[e.id])
    return [e for e in ex if e.reliability > 0]


# =========================================================================== ELECTRE III
def electre_credibility(L: np.ndarray, w: np.ndarray, q, p, v) -> np.ndarray:
    """σ(a, b) – wiarygodność „a co najmniej tak dobre jak b” (oceny ℓ, wszystkie kryteria max)."""
    q, p, v = (np.broadcast_to(np.asarray(t, float), (L.shape[1],)) for t in (q, p, v))
    diff = L[None, :, :] - L[:, None, :]          # diff[a, b, k] = ℓ_k(b) − ℓ_k(a): przewaga b nad a
    c = np.clip((p - diff) / np.where(p - q > 1e-12, p - q, 1e-12), 0.0, 1.0)
    c = np.where(diff <= q, 1.0, c)
    C = (c * w).sum(axis=2)
    d = np.clip((diff - p) / np.where(v - p > 1e-12, v - p, 1e-12), 0.0, 1.0)
    d = np.where(np.isinf(v), 0.0, d)
    S = C.copy()
    for k in range(L.shape[1]):
        dk = d[:, :, k]
        m = dk > C
        S = np.where(m, S * (1.0 - dk) / np.where(1.0 - C > 1e-12, 1.0 - C, 1e-12), S)
    np.fill_diagonal(S, 1.0)
    return S


def _distill(S: np.ndarray, idx: list[int], descending: bool, alpha: float, beta: float) -> list[int]:
    """Jedna destylacja (Roy 1978): zwraca klasę najlepszych (zstępująca) lub najgorszych (wstępująca)."""
    D = list(idx)
    sub = S[np.ix_(D, D)].copy()
    np.fill_diagonal(sub, 0.0)
    lam0 = sub.max()
    while True:
        s0 = alpha + beta * lam0
        cand = sub[sub < lam0 - s0]
        lam1 = float(cand.max()) if cand.size else 0.0
        T = (sub > lam1) & (sub > sub.T + (alpha + beta * sub))
        qual = T.sum(axis=1) - T.sum(axis=0)
        best = qual.max() if descending else qual.min()
        D1 = [D[i] for i in np.flatnonzero(qual == best)]
        if len(D1) == 1 or lam1 <= 0.0:
            return D1
        keep = [D.index(a) for a in D1]
        sub, D, lam0 = sub[np.ix_(keep, keep)], D1, lam1


def electre_rank(S: np.ndarray, alpha: float = 0.3, beta: float = -0.15) -> dict:
    """Destylacja zstępująca i wstępująca; ranking końcowy = średnia pozycji (1 = najlepsza)."""
    n = len(S)
    pos_d, pos_a = np.zeros(n), np.zeros(n)
    rest, k = list(range(n)), 1
    while rest:
        cls_ = _distill(S, rest, True, alpha, beta)
        pos_d[cls_] = k
        rest, k = [a for a in rest if a not in cls_], k + 1
    rest, asc = list(range(n)), []
    while rest:
        cls_ = _distill(S, rest, False, alpha, beta)
        asc.append(cls_)
        rest = [a for a in rest if a not in cls_]
    for k, cls_ in enumerate(reversed(asc), 1):
        pos_a[cls_] = k
    off = S - np.diag(np.diag(S))
    net = off.sum(axis=1) - off.sum(axis=0)
    mean_pos = (pos_d + pos_a) / 2
    score = -mean_pos + 1e-3 * net / max(n, 1)    # przepływ netto tylko rozstrzyga remisy
    return {"score": score, "pozycja_zstepujaca": pos_d, "pozycja_wstepujaca": pos_a, "przeplyw_netto": net}


def electre_group(L: np.ndarray, experts: list[Expert], q, p, alpha=0.3, beta=-0.15) -> dict:
    rho = np.array([e.reliability for e in experts])
    Ss = [electre_credibility(L, e.weights, q, p, e.veto) for e in experts]
    SG = sum(r * S for r, S in zip(rho, Ss)) / rho.sum()
    res = electre_rank(SG, alpha, beta)
    res["per_expert"] = {e.id: electre_rank(S, alpha, beta)["score"] for e, S in zip(experts, Ss)}
    res["S"] = SG
    return res


# =========================================================================== RSM (port z implementacji ćw. 4)
def lp_dist(A, B, p):
    D = np.abs(A[:, None, :] - B[None, :, :])
    if np.isinf(p):
        return D.max(axis=2)
    if p == 1:
        return D.sum(axis=2)
    return (D ** p).sum(axis=2) ** (1.0 / p)


def check_classes(Z: list[np.ndarray]) -> list[tuple[int, int, int, int]]:
    """Niesprzeczność klas (instrukcja ćw. 4, s. 14–15): punkt klasy gorszej nie może słabo dominować punktu
    klasy lepszej (wszystkie współrzędne minimalizowane). Zwraca (klasa_gorsza, i, klasa_lepsza, k)."""
    bad = []
    for cw in range(len(Z)):
        for cb in range(cw):
            for i, a in enumerate(Z[cw]):
                for k, b in enumerate(Z[cb]):
                    if np.all(a <= b):
                        bad.append((cw + 1, i, cb + 1, k))
    return bad


def _box_distance(U, a, b):
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    return np.max(np.maximum(np.maximum(lo - U, U - hi), 0.0), axis=1)


def _stretch(U, a, b):
    """Rozciągnięcie Q(a,b) wzdłuż przekątnej (5.1.2): najmniejsze s, s' ≥ 0, że F(u) ∈ [a − s(b−a), b + s'(b−a)]."""
    v = np.maximum(b - a, 1e-3 * max(float(np.max(b - a)), 1e-9))
    s = np.maximum(np.max((a - U) / v, axis=1), 0.0)
    s2 = np.maximum(np.max((U - b) / v, axis=1), 0.0)
    return s, s2, v


def _unstretch(f_s, s, s2):
    return 1.0 + s - (1.0 - f_s) * (1.0 + s + s2)


def rsm_expert(Z: np.ndarray, classes: list[np.ndarray], p: float = 2.0, lam: float = 1.0) -> dict:
    """RSM rozszerzony dla jednego eksperta. Z – oceny w postaci minimalizowanej (z = 1 − ℓ)."""
    R = [1.0 - c for c in classes]
    n_layers = len(R) - 1
    pairs = []
    for i in range(n_layers):
        A, B = R[i], R[i + 1]
        pr = [(a, b) for a in A for b in B if np.all(a <= b)]
        pairs.append(pr or [(a, b) for a in A for b in B])
    m = len(Z)
    inside, nearest, best = np.full(m, -1), np.zeros(m, int), np.full(m, np.inf)
    for li, pr in enumerate(pairs):
        d = np.min([_box_distance(Z, a, b) for a, b in pr], axis=0)
        newly = (d <= 1e-12) & (inside < 0)
        inside[newly] = li
        closer = d < best - 1e-12
        best[closer], nearest[closer] = d[closer], li
    layer = np.where(inside >= 0, inside, nearest)
    f = np.zeros(m)
    for li in range(n_layers):
        idx = np.flatnonzero(layer == li)
        if not len(idx):
            continue
        U, A, B = Z[idx], R[li], R[li + 1]
        da, db = lp_dist(U, A, p).min(1), lam * lp_dist(U, B, p).min(1)
        ratio = db / np.where(da + db > 1e-15, da + db, 1.0)
        ca, cb = A.mean(0), B.mean(0)
        if np.all(ca <= cb):
            s, s2, v = _stretch(U, ca, cb)
            da_u = lp_dist(U + s[:, None] * v, A, p).min(1)
            db_u = lam * lp_dist(U - s2[:, None] * v, B, p).min(1)
            ext = _unstretch(db_u / np.where(da_u + db_u > 1e-15, da_u + db_u, 1.0), s, s2)
        else:
            vv = cb - ca
            ext = 1.0 - (U - ca) @ vv / max(float(vv @ vv), 1e-15)
        f[idx] = np.where(inside[idx] >= 0, ratio, ext)
    lo = np.where(layer == n_layers - 1, -np.inf, 0.0)
    hi = np.where(layer == 0, np.inf, 1.0)
    score = (n_layers - 1 - layer) + np.clip(f, lo, hi)
    return {"score": score, "warstwa": layer + 1, "w_obszarze": inside >= 0, "f": f,
            "sprzecznosci": check_classes(R)}


def rsm_group(L: np.ndarray, experts: list[Expert], p: float = 2.0, lam: float = 1.0) -> dict:
    Z = 1.0 - L
    rho = np.array([e.reliability for e in experts])
    res = {e.id: rsm_expert(Z, e.classes, p, lam) for e in experts}
    score = sum(r * res[e.id]["score"] for r, e in zip(rho, experts)) / rho.sum()
    return {"score": score, "per_expert": {k: v["score"] for k, v in res.items()},
            "sprzecznosci": {k: len(v["sprzecznosci"]) for k, v in res.items()},
            "w_obszarze": {k: int(v["w_obszarze"].sum()) for k, v in res.items()}}


# =========================================================================== zgodność ekspertów
def consensus(per_expert: dict[str, np.ndarray], group: np.ndarray) -> dict:
    """τ Kendalla: każdy ekspert vs ranking grupowy i średnia po parach ekspertów (instrukcja ćw. 4, rozdz. 7)."""
    ids = list(per_expert)
    tau_g = {k: _tau(per_expert[k], group) for k in ids}
    pairs = [_tau(per_expert[a], per_expert[b]) for i, a in enumerate(ids) for b in ids[i + 1:]]
    return {"tau_z_grupa": tau_g, "tau_srednia_par": round(float(np.mean(pairs)), 3) if pairs else None}


def _tau(a, b) -> float:
    if len(a) < 2 or np.ptp(a) == 0 or np.ptp(b) == 0:
        return float("nan")
    return round(float(kendalltau(a, b).statistic), 3)


# =========================================================================== wybór planu z rankingu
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


def _ranking(inst: op.Instance, score: np.ndarray, top: int = 15) -> list[tuple[str, str, float]]:
    order = np.argsort(-score, kind="stable")[:top]
    return [(inst.options[i].cand_id, inst.options[i].variant, round(float(score[i]), 4)) for i in order]


def _prepare(inst, cfg, active, reliability):
    X, used = criteria_matrix(inst)
    kinds = [CRITERIA[k][1] for k in used]
    g4 = cfg.get("g4_range_m")
    bounds = [tuple(g4) if (k == 3 and g4) else None for k in used]
    L = relative_levels(X[:, used], kinds, bounds)
    experts = load_experts(cfg, used, active, reliability)
    return L, used, experts


def _finish(inst, method, t0, score, P, budget, force, params, per_expert):
    picked = select_from_ranking(inst, score, P, budget, force)
    s = op.evaluate(inst, picked, method, status="feasible", runtime=time.time() - t0, optimal=False,
                    message=f"{method} (grupa ekspertów): P najlepszych lokalizacji ocenianych osobno "
                            "(bez optymalizacji zbioru)", params=params)
    s.params["ranking"] = _ranking(inst, score)
    s.params["zgodnosc"] = consensus(per_expert, score)
    s.params["top_ekspertow"] = {k: [inst.options[i].cand_id for i in np.argsort(-v, kind="stable")[:max(P, 3)]]
                                 for k, v in per_expert.items()}
    return s


def _check(inst, method, t0, experts):
    if not inst.options:
        return op._empty(inst, method, "infeasible", time.time() - t0, {}, "brak dopuszczalnych lokalizacji")
    if not experts:
        return op._empty(inst, method, "infeasible", time.time() - t0, {}, "brak ekspertów o wiarygodności > 0")
    return None


def solve_electre(inst: op.Instance, P: int, budget: float | None, cfg: dict, force: tuple[str, ...] = (),
                  active: list[str] | None = None, reliability: dict[str, float] | None = None) -> op.Solution:
    t0 = time.time()
    L, used, experts = _prepare(inst, cfg, active, reliability) if inst.options else (None, [], [])
    bad = _check(inst, ELECTRE, t0, experts)
    if bad is not None:
        return bad
    e = cfg.get("electre", {})
    q, p = float(e.get("q", 0.05)), float(e.get("p", 0.2))
    r = electre_group(L, experts, q, p, float(e.get("alpha", 0.3)), float(e.get("beta", -0.15)))
    params = {"eksperci": {x.id: round(x.reliability, 3) for x in experts},
              "kryteria": [CRITERIA[k][0] for k in used], "progi_q_p": (q, p)}
    return _finish(inst, ELECTRE, t0, r["score"], P, budget, force, params, r["per_expert"])


def solve_rsm(inst: op.Instance, P: int, budget: float | None, cfg: dict, force: tuple[str, ...] = (),
              active: list[str] | None = None, reliability: dict[str, float] | None = None) -> op.Solution:
    t0 = time.time()
    L, used, experts = _prepare(inst, cfg, active, reliability) if inst.options else (None, [], [])
    bad = _check(inst, RSM, t0, experts)
    if bad is not None:
        return bad
    rc = cfg.get("rsm", {})
    pp = float(rc.get("p", 2.0))
    r = rsm_group(L, experts, pp if pp > 0 else np.inf, float(rc.get("lam", 1.0)))
    params = {"eksperci": {x.id: round(x.reliability, 3) for x in experts},
              "kryteria": [CRITERIA[k][0] for k in used], "sprzecznosci_klas": r["sprzecznosci"],
              "alternatywy_w_obszarze_porownywalnym": r["w_obszarze"]}
    return _finish(inst, RSM, t0, r["score"], P, budget, force, params, r["per_expert"])
