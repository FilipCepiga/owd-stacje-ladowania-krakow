"""Model MCLP (maximal covering location problem) z kryteriami równości i nakładu.

Oznaczenia (zob. raport, rozdz. „Model matematyczny”):

* ``I`` – komórki ludności NIEobjęte siecią bazową, które mogą zostać objęte przez ≥1 kandydata,
  ``d_i`` – liczba mieszkańców (komórki objęte bazowo są stałą ``B_k``: zachowanie pokrycia),
* ``O`` – opcje (kandydat ``j`` × wariant ``v``), ``x_o ∈ {0,1}``, ``c_o`` – nakład [pkt],
* ``y_i ∈ {0,1}`` – komórka objęta przez nową sieć (liczona raz, niezależnie od liczby stacji),
* ``z`` – minimalny końcowy udział objętej ludności w dzielnicy.

    max  Σ d_i y_i                                   (f1: nowo objęci mieszkańcy)
    max  z                                           (f2: najsłabsza dzielnica)
    min  Σ c_o x_o                                   (f3: nakład)
    s.t. y_i ≤ Σ_{o: i ∈ N(o)} x_o                   ∀ i
         Σ_{v} x_{jv} ≤ 1                             ∀ j   (najwyżej jeden wariant na parking)
         Σ x_o ≤ P                                    (liczba inwestycji)
         Σ c_o x_o ≤ E                                (limit nakładu, opcjonalnie)
         Σ_{o ∈ C} x_o ≤ U                            (limit lokalizacji niezweryfikowanych, scenariusz)
         x_o = 0 gdy moc wariantu > potwierdzony limit (klasa A)
         (B_k + Σ_{i∈k} d_i y_i) ≥ z · D_k            ∀ k
"""
from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import pulp

from . import screening as scr

STATUS_PL = {
    "optimal": "Rozwiązanie optymalne",
    "feasible": "Rozwiązanie dopuszczalne bez potwierdzenia optymalności (limit czasu)",
    "infeasible": "Brak rozwiązania dopuszczalnego",
    "timeout": "Przekroczono limit czasu bez rozwiązania dopuszczalnego",
    "error": "Błąd solvera",
}


@dataclass
class Option:
    cand_idx: int
    cand_id: str
    variant: str
    effort: int
    power_kw: float
    cls: str
    investment_type: str
    dist_sn_m: float = float("nan")   # odległość od infrastruktury SN (GESUT/OSM) – kryterium g4 metod grupowych


@dataclass
class Instance:
    threshold_m: float
    scenario_id: str
    scenario: dict
    pop: np.ndarray                 # d_i dla komórek I
    cell_global: np.ndarray         # indeks komórki w cells.parquet
    cell_district: np.ndarray       # indeks dzielnicy (0..K-1)
    cand_ids: list[str]
    cand_cover: list[np.ndarray]    # pozycje w I objęte przez kandydata
    options: list[Option]
    district_names: list[str]
    D: np.ndarray                   # ludność dzielnic
    B: np.ndarray                   # ludność objęta bazowo
    meta: dict = field(default_factory=dict)

    @property
    def base_covered(self) -> float:
        return float(self.B.sum())

    @property
    def total_pop(self) -> float:
        return float(self.D.sum())

    def base_min_share(self) -> float:
        ok = self.D > 0
        return float(np.min(self.B[ok] / self.D[ok]))


@dataclass
class Solution:
    method: str
    status: str
    message: str
    selected: list[Option]
    new_covered: float
    total_covered_share: float
    district_share: np.ndarray
    min_share: float
    worst_district: str
    effort: int
    n_unverified: int
    runtime_s: float
    optimal: bool
    params: dict = field(default_factory=dict)

    @property
    def feasible(self) -> bool:
        return self.status in ("optimal", "feasible")

    def key(self) -> tuple:
        return tuple(sorted((o.cand_id, o.variant) for o in self.selected))

    def to_row(self, inst: Instance) -> dict:
        return {
            "metoda": self.method, "status": self.status, "komunikat": self.message,
            "prog_m": inst.threshold_m, "scenariusz": inst.scenario_id,
            **{k: v for k, v in self.params.items()},
            "wybrane": ";".join(f"{o.cand_id}[{o.variant}]" for o in self.selected),
            "liczba_wybranych": len(self.selected),
            "nowo_objeci": round(self.new_covered),
            "pokrycie_calkowite": round(self.total_covered_share, 5),
            "pokrycie_bazowe": round(inst.base_covered / inst.total_pop, 5),
            "min_udzial_dzielnicy": round(self.min_share, 5),
            "najslabsza_dzielnica": self.worst_district,
            "naklad_pkt": self.effort,
            "niezweryfikowane_C": self.n_unverified,
            "rozbudowy": sum(o.investment_type == "rozbudowa" for o in self.selected),
            "czas_s": round(self.runtime_s, 3), "optymalnosc_potwierdzona": self.optimal,
        }


# --------------------------------------------------------------------------- budowa instancji
def build_instance(cells: pd.DataFrame, cand: pd.DataFrame, dist_existing: pd.DataFrame,
                   dist_cand: pd.DataFrame, cards: pd.DataFrame, districts: pd.DataFrame,
                   threshold_m: float, scenario_id: str, scenario: dict, variants: list[dict],
                   effort_cfg: dict) -> Instance:
    pop = cells["pop"].fillna(0.0).to_numpy()
    covered_base = np.zeros(len(cells), dtype=bool)
    covered_base[dist_existing.loc[dist_existing["dist_m"] <= threshold_m, "cell_idx"].to_numpy()] = True
    dnames = districts.sort_values("district_id")["district"].tolist()
    did = districts.sort_values("district_id")["district_id"].tolist()
    dpos = {d: k for k, d in enumerate(did)}
    cell_d = cells["district_id"].map(dpos).to_numpy()
    K = len(did)
    D = np.bincount(cell_d, weights=pop, minlength=K)
    B = np.bincount(cell_d, weights=pop * covered_base, minlength=K)

    dc = dist_cand[dist_cand["dist_m"] <= threshold_m]
    dc = dc[~covered_base[dc["cell_idx"].to_numpy()] & (pop[dc["cell_idx"].to_numpy()] > 0)]
    rel = np.unique(dc["cell_idx"].to_numpy())
    pos = {c: k for k, c in enumerate(rel)}
    cover = [np.array(sorted(pos[c] for c in dc.loc[dc["site_idx"] == j, "cell_idx"]), dtype=int)
             for j in range(len(cand))]

    card = cards.set_index("parking_id")
    opts: list[Option] = []
    for j, r in enumerate(cand.itertuples()):
        cls = card.loc[r.cand_id, "screening_class"] if r.cand_id in card.index else "C"
        ckw = card.loc[r.cand_id, "confirmed_kw"] if r.cand_id in card.index else np.nan
        dsn = float(card.loc[r.cand_id, "dist_sn_m"]) if r.cand_id in card.index and "dist_sn_m" in card.columns \
            else np.nan
        if scenario.get("exclude_unverified") and cls == "C":
            continue
        for v in variants:
            if not scr.variant_allowed(v, ckw):
                continue
            opts.append(Option(j, r.cand_id, v["id"],
                               scr.effort_points(v, r.investment_type, cls, scenario, effort_cfg),
                               float(v["power_kw"]), cls, r.investment_type, dsn))
    return Instance(threshold_m, scenario_id, scenario, pop[rel], rel, cell_d[rel],
                    cand["cand_id"].tolist(), cover, opts, dnames, D, B,
                    meta={"n_cells_relevant": len(rel), "n_options": len(opts)})


# --------------------------------------------------------------------------- ewaluacja
def evaluate(inst: Instance, selected: list[Option], method: str, status: str = "optimal",
             runtime: float = 0.0, optimal: bool = True, params: dict | None = None,
             message: str | None = None) -> Solution:
    """Liczy wskaźniki z wybranych opcji (każdy mieszkaniec liczony raz)."""
    cov = np.zeros(len(inst.pop), dtype=bool)
    for o in selected:
        cov[inst.cand_cover[o.cand_idx]] = True
    new_k = np.bincount(inst.cell_district[cov], weights=inst.pop[cov], minlength=len(inst.D))
    share = np.where(inst.D > 0, (inst.B + new_k) / np.where(inst.D > 0, inst.D, 1), np.nan)
    k = int(np.nanargmin(share))
    return Solution(method, status, message or STATUS_PL[status], list(selected),
                    float(inst.pop[cov].sum()), float((inst.B.sum() + inst.pop[cov].sum()) / inst.D.sum()),
                    share, float(share[k]), inst.district_names[k], int(sum(o.effort for o in selected)),
                    int(sum(o.cls == "C" for o in selected)), runtime, optimal, params or {})


def _empty(inst: Instance, method: str, status: str, runtime: float, params: dict, msg: str = "") -> Solution:
    s = evaluate(inst, [], method, status=status, runtime=runtime, optimal=False, params=params)
    s.message = STATUS_PL[status] + (f": {msg}" if msg else "")
    s.selected = []
    return s


# --------------------------------------------------------------------------- MILP
def _var(prob: pulp.LpProblem, name: str, lowBound=None, upBound=None, cat="Continuous"):
    """Zmienna zgodna z PuLP 3.x (add_variable) i starszymi wersjami (LpVariable)."""
    if hasattr(prob, "add_variable"):
        return prob.add_variable(name, lowBound, upBound, cat=cat)
    return pulp.LpVariable(name, lowBound, upBound, cat=cat)


def _solver(name: str, time_limit: float, gap: float):
    if name.upper() == "HIGHS":
        try:
            return pulp.HiGHS(msg=False, timeLimit=time_limit, gapRel=gap)
        except Exception:  # noqa: BLE001
            pass
    return pulp.PULP_CBC_CMD(msg=False, timeLimit=time_limit, gapRel=gap)


def _status(prob: pulp.LpProblem) -> str:
    ss = prob.sol_status
    if ss == pulp.LpSolutionOptimal:
        return "optimal"
    if ss == pulp.LpSolutionIntegerFeasible:
        return "feasible"
    if ss == pulp.LpSolutionInfeasible or prob.status == pulp.LpStatusInfeasible:
        return "infeasible"
    if ss == pulp.LpSolutionNoSolutionFound:
        return "timeout"
    return "error"


def solve_milp(inst: Instance, max_investments: int, budget: float | None = None,
               min_share: float | None = None, lexicographic: bool = True,
               equity_stage: bool = True, primary: str = "coverage", solver: str = "HiGHS",
               time_limit: float = 60.0, gap: float = 0.0, method: str = "MILP",
               force: tuple[str, ...] = (), weights: dict | None = None) -> Solution:
    """Rozwiązuje model leksykograficznie.

    ``primary='coverage'``: (1) max f1, (2) max z przy f1 = f1*, (3) min nakład + deterministyczny
    rozstrzygacz remisów (najmniejsze indeksy opcji).
    ``primary='equity'``: (1) max z, (2) max f1 przy z = z*, (3) jw.
    ``equity_stage=False`` pomija etap (2) – jednocelowa metoda odniesienia.
    ``force`` – identyfikatory kandydatów, którzy muszą znaleźć się w planie (dokładnie jeden wariant).
    ``weights`` – zamiast etapów leksykograficznych jedna funkcja celu (suma ważona znormalizowanych
    kryteriów), patrz :func:`solve_weighted`; klucze: w_cov, w_eq, w_eff, n_cov, n_eq, n_eff, z_base.
    """
    params = {"P": max_investments, "budzet": budget if budget is not None else "brak",
              "eps_min_udzial": min_share if min_share is not None else "brak"}
    t0 = time.time()
    O, I, K = inst.options, len(inst.pop), len(inst.D)
    if force:
        params["wymuszone"] = ";".join(force)
    if not O:
        return _empty(inst, method, "infeasible", time.time() - t0, params,
                      "brak dopuszczalnych opcji (wykluczenia scenariusza / limity mocy)")
    have = {o.cand_id for o in O}
    missing = [c for c in force if c not in have]
    if missing:
        return _empty(inst, method, "infeasible", time.time() - t0, params,
                      f"wymuszona lokalizacja nie ma dopuszczalnej opcji: {', '.join(missing)}")
    if len(set(force)) > max_investments:
        return _empty(inst, method, "infeasible", time.time() - t0, params,
                      f"wymuszono {len(set(force))} lokalizacji przy limicie {max_investments} inwestycji")
    prob = pulp.LpProblem("mclp", pulp.LpMaximize)
    x = [_var(prob, f"x_{n}", cat="Binary") for n in range(len(O))]
    y = [_var(prob, f"y_{i}", cat="Binary") for i in range(I)]
    z = _var(prob, "z", lowBound=0, upBound=1)
    covers: list[list[int]] = [[] for _ in range(I)]
    for n, o in enumerate(O):
        for i in inst.cand_cover[o.cand_idx]:
            covers[i].append(n)
    for i in range(I):
        prob += y[i] <= pulp.lpSum(x[n] for n in covers[i]), f"cov_{i}"
    by_cand: dict[int, list[int]] = {}
    for n, o in enumerate(O):
        by_cand.setdefault(o.cand_idx, []).append(n)
    for j, ns in by_cand.items():
        if len(ns) > 1:
            prob += pulp.lpSum(x[n] for n in ns) <= 1, f"one_variant_{j}"
    for c in dict.fromkeys(force):
        prob += pulp.lpSum(x[n] for n, o in enumerate(O) if o.cand_id == c) == 1, f"force_{c}"
    prob += pulp.lpSum(x) <= max_investments, "n_invest"
    effort = pulp.lpSum(o.effort * x[n] for n, o in enumerate(O))
    if budget is not None:
        prob += effort <= budget, "budget"
    U = inst.scenario.get("max_unverified")
    if U is not None:
        prob += pulp.lpSum(x[n] for n, o in enumerate(O) if o.cls == "C") <= U, "unverified"
    newcov = pulp.lpSum(inst.pop[i] * y[i] for i in range(I))
    for k in range(K):
        if inst.D[k] <= 0:
            continue
        expr = inst.B[k] + pulp.lpSum(inst.pop[i] * y[i] for i in np.flatnonzero(inst.cell_district == k))
        prob += expr >= z * inst.D[k], f"share_{k}"
        if min_share is not None:
            # tolerancja względna 1e-7 – progi τ pochodzą z obliczeń zmiennoprzecinkowych
            prob += expr >= (min_share - 1e-7) * inst.D[k], f"eps_share_{k}"

    sv = _solver(solver, time_limit, gap)
    optimal = True

    def run(obj, sense) -> str:
        nonlocal optimal
        prob.sense = sense
        prob.setObjective(obj)
        prob.solve(sv)
        st = _status(prob)
        optimal = optimal and st == "optimal"
        return st

    if weights is not None:
        w = weights
        M = len(O) + 1
        tie = pulp.lpSum((n + 1) * x[n] for n in range(len(O))) * (1e-6 / (M * M))
        obj = (w["w_cov"] / w["n_cov"]) * newcov - (w["w_eff"] / w["n_eff"]) * effort - tie
        if w["n_eq"] > 0:
            obj = obj + (w["w_eq"] / w["n_eq"]) * (z - w["z_base"])
        st = run(obj, pulp.LpMaximize)
        if st not in ("optimal", "feasible"):
            return _empty(inst, method, st, time.time() - t0, params)
        sel = [O[n] for n in range(len(O)) if (x[n].value() or 0) > 0.5]
        status = "optimal" if optimal else "feasible"
        params.update({k: weights[k] for k in ("w_cov", "w_eq", "w_eff")})
        return evaluate(inst, sel, method, status=status, runtime=time.time() - t0, optimal=optimal, params=params)

    order = ["coverage", "equity"] if primary == "coverage" else ["equity", "coverage"]
    if not equity_stage:
        order = [primary]
    for stage, crit in enumerate(order):
        obj = newcov if crit == "coverage" else z
        st = run(obj, pulp.LpMaximize)
        if st not in ("optimal", "feasible"):
            return _empty(inst, method, st, time.time() - t0, params)
        val = pulp.value(obj)
        if lexicographic:
            if crit == "coverage":
                prob += newcov >= round(val) - 0.5, f"fix_cov_{stage}"
            else:
                prob += z >= val - 1e-7, f"fix_z_{stage}"
    if lexicographic:
        M = len(O) + 1
        tie = pulp.lpSum((n + 1) * x[n] for n in range(len(O))) * (1.0 / (M * M))
        st = run(effort + tie, pulp.LpMinimize)
        if st not in ("optimal", "feasible"):
            return _empty(inst, method, st, time.time() - t0, params)
    sel = [O[n] for n in range(len(O)) if (x[n].value() or 0) > 0.5]
    status = "optimal" if optimal else "feasible"
    return evaluate(inst, sel, method, status=status, runtime=time.time() - t0, optimal=optimal, params=params)


# --------------------------------------------------------------------------- metody odniesienia
def solve_single_objective(inst: Instance, max_investments: int, budget: float | None, **kw) -> Solution:
    """Jednocelowy MILP: max nowe pokrycie (remisy: min nakład, potem indeks)."""
    return solve_milp(inst, max_investments, budget, equity_stage=False, method="MILP jednocelowy", **kw)


def solve_weighted(inst: Instance, max_investments: int, budget: float | None,
                   w_cov: float = 1.0, w_eq: float = 0.0, w_eff: float = 0.0,
                   min_share: float | None = None, force: tuple[str, ...] = (), **kw) -> Solution:
    """Suma ważona znormalizowanych kryteriów (skalaryzacja), jedno rozwiązanie MILP.

    max  w_cov·f1/f1* + w_eq·(z − z_bazowe)/(z* − z_bazowe) − w_eff·nakład/nakład_max,
    gdzie f1* i z* to wartości idealne (osobne MILP przy tych samych ograniczeniach), a nakład_max to suma
    P największych nakładów opcji. Suma ważona znajduje tylko rozwiązania wspierane (leżące na wypukłej
    otoczce frontu) – rozwiązania niewspierane wymagają metody ε-ograniczeń.
    """
    t0 = time.time()
    base = dict(budget=budget, min_share=min_share, force=force, **kw)
    s1 = solve_milp(inst, max_investments, equity_stage=False, method="ideal f1", **base)
    if not s1.feasible:
        s1.method = "suma ważona"
        return s1
    s2 = solve_milp(inst, max_investments, primary="equity", equity_stage=False, method="ideal z", **base)
    zb = inst.base_min_share()
    eff = sorted((o.effort for o in inst.options), reverse=True)[:max_investments]
    weights = {"w_cov": w_cov, "w_eq": w_eq, "w_eff": w_eff, "n_cov": max(s1.new_covered, 1.0),
               "n_eq": max(s2.min_share - zb, 0.0) if s2.feasible else 0.0, "n_eff": float(max(sum(eff), 1)),
               "z_base": zb}
    if weights["n_eq"] < 1e-9:
        weights["n_eq"] = 0.0
    sol = solve_milp(inst, max_investments, method="suma ważona", weights=weights, **base)
    sol.runtime_s = time.time() - t0
    sol.params.update({"ideal_f1": s1.new_covered, "ideal_z": s2.min_share if s2.feasible else None})
    return sol


def solve_greedy(inst: Instance, max_investments: int, budget: float | None,
                 force: tuple[str, ...] = ()) -> Solution:
    """Zachłanny: kolejno opcja o największym przyroście (remis: mniejszy nakład, mniejszy indeks).

    Lokalizacje z ``force`` są dodawane na początku (najtańszy dopuszczalny wariant).
    """
    t0 = time.time()
    cov = np.zeros(len(inst.pop), dtype=bool)
    sel: list[Option] = []
    used_c, spent, n_c = set(), 0, 0
    U = inst.scenario.get("max_unverified")
    params = {"P": max_investments, "budzet": budget if budget is not None else "brak", "eps_min_udzial": "brak"}
    for c in dict.fromkeys(force):
        cand_opts = sorted((o for o in inst.options if o.cand_id == c), key=lambda o: o.effort)
        if not cand_opts:
            return _empty(inst, "zachłanny", "infeasible", time.time() - t0, params,
                          f"wymuszona lokalizacja nie ma dopuszczalnej opcji: {c}")
        o = cand_opts[0]
        sel.append(o)
        used_c.add(o.cand_idx)
        spent += o.effort
        n_c += o.cls == "C"
        cov[inst.cand_cover[o.cand_idx]] = True
    if len(sel) > max_investments or (budget is not None and spent > budget) or (U is not None and n_c > U):
        return _empty(inst, "zachłanny", "infeasible", time.time() - t0, params,
                      "wymuszone lokalizacje naruszają limit inwestycji, nakładu lub klasy C")
    while len(sel) < max_investments:
        best, best_key = None, None
        for n, o in enumerate(inst.options):
            if o.cand_idx in used_c:
                continue
            if budget is not None and spent + o.effort > budget:
                continue
            if U is not None and o.cls == "C" and n_c >= U:
                continue
            idx = inst.cand_cover[o.cand_idx]
            gain = float(inst.pop[idx][~cov[idx]].sum())
            key = (-gain, o.effort, n)
            if gain > 0 and (best_key is None or key < best_key):
                best, best_key = o, key
        if best is None:
            break
        sel.append(best)
        used_c.add(best.cand_idx)
        spent += best.effort
        n_c += best.cls == "C"
        cov[inst.cand_cover[best.cand_idx]] = True
    return evaluate(inst, sel, "zachłanny", runtime=time.time() - t0, optimal=False, params=params,
                    message="Heurystyka – brak gwarancji optymalności")


def solve_enumeration(inst: Instance, max_investments: int, budget: float | None,
                      max_options: int = 30) -> Solution:
    """Pełna enumeracja (mała instancja): max pokrycie, remis min nakład, potem leksykograficznie."""
    if len(inst.options) > max_options:
        raise ValueError(f"Enumeracja tylko dla małych instancji (opcje: {len(inst.options)} > {max_options})")
    t0 = time.time()
    U = inst.scenario.get("max_unverified")
    best, best_key = [], (0.0, 0, ())
    n = len(inst.options)
    for p in range(1, max_investments + 1):
        for combo in itertools.combinations(range(n), p):
            opts = [inst.options[c] for c in combo]
            if len({o.cand_idx for o in opts}) < p:
                continue
            eff = sum(o.effort for o in opts)
            if budget is not None and eff > budget:
                continue
            if U is not None and sum(o.cls == "C" for o in opts) > U:
                continue
            cov = np.zeros(len(inst.pop), dtype=bool)
            for o in opts:
                cov[inst.cand_cover[o.cand_idx]] = True
            val = float(inst.pop[cov].sum())
            key = (-val, eff, combo)
            if not best or key < best_key:
                best, best_key = opts, key
    params = {"P": max_investments, "budzet": budget if budget is not None else "brak", "eps_min_udzial": "brak"}
    return evaluate(inst, best, "enumeracja", runtime=time.time() - t0, params=params)


# --------------------------------------------------------------------------- ε-ograniczenia
def pareto_filter(sols: list[Solution]) -> list[Solution]:
    """Usuwa duplikaty (ten sam zbiór opcji) i rozwiązania zdominowane w (f1↑, z↑, nakład↓)."""
    uniq: dict[tuple, Solution] = {}
    for s in sols:
        if s.feasible and s.key() not in uniq:
            uniq[s.key()] = s
    items = list(uniq.values())

    def dominates(a: Solution, b: Solution) -> bool:
        ge = (a.new_covered >= b.new_covered - 1e-9 and a.min_share >= b.min_share - 1e-9
              and a.effort <= b.effort)
        gt = (a.new_covered > b.new_covered + 1e-9 or a.min_share > b.min_share + 1e-9
              or a.effort < b.effort)
        return ge and gt

    front = [s for s in items if not any(dominates(t, s) for t in items if t is not s)]
    return sorted(front, key=lambda s: (s.effort, -s.new_covered, -s.min_share))


def epsilon_front(inst: Instance, max_investments: int, budget_levels: list[float],
                  equity_steps: int = 10, **kw) -> tuple[list[Solution], list[Solution]]:
    """Metoda ε-ograniczeń: max f1 przy nakładzie ≤ E i z ≥ τ dla siatki (E, τ).

    Zwraca (front niezdominowany, wszystkie przebiegi). Front dotyczy przebadanej siatki progów.
    """
    runs: list[Solution] = []
    zb = inst.base_min_share()
    for E in budget_levels:
        top = solve_milp(inst, max_investments, E, primary="equity", method="ε: max z", **kw)
        runs.append(top)
        if not top.feasible:
            continue
        zmax = top.min_share
        taus = np.linspace(zb, zmax, equity_steps) if zmax > zb + 1e-9 else np.array([zb])
        for tau in taus:
            s = solve_milp(inst, max_investments, E, min_share=float(tau), method="ε-ograniczenia", **kw)
            s.params["eps_budzet"] = E
            s.params["eps_tau"] = float(tau)
            runs.append(s)
    return pareto_filter(runs), runs
