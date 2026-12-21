"""Testy modelu MCLP, metod odniesienia i ε-ograniczeń."""
import numpy as np
import pulp
import pytest

from ev_krakow import optimize as op
from tests.conftest import make_instance, opt


def test_resident_counted_once_when_covered_by_two_sites():
    # komórka 0 (100 os.) objęta przez obu kandydatów
    inst = make_instance([100, 50, 30], [0, 0, 0], [[0, 1], [0, 2]], [opt(0), opt(1)])
    both = op.evaluate(inst, inst.options, "test")
    assert both.new_covered == 180          # nie 280
    sol = op.solve_milp(inst, 2, None)
    assert sol.status == "optimal"
    assert sol.new_covered == 180
    assert len(sol.selected) == 2


def test_existing_coverage_is_preserved_and_not_recounted():
    # dzielnica: 1000 os., 900 już objęte bazowo; kandydat może objąć tylko pozostałe 100
    inst = make_instance([100], [0], [[0]], [opt(0)], D=[1000], B=[900])
    sol = op.solve_milp(inst, 1, None)
    assert sol.new_covered == 100
    assert sol.total_covered_share == pytest.approx(1.0)
    # bez wyboru sieć bazowa zostaje
    empty = op.evaluate(inst, [], "test")
    assert empty.total_covered_share == pytest.approx(0.9)


def test_extension_without_new_cells_gives_zero_gain():
    # rozbudowa w miejscu istniejącej stacji: brak komórek nieobjętych w zasięgu
    inst = make_instance([40], [0], [[], [0]], [opt(0, inv="rozbudowa"), opt(1)], D=[100], B=[60])
    s = op.evaluate(inst, [inst.options[0]], "test")
    assert s.new_covered == 0
    best = op.solve_milp(inst, 1, None)
    assert [o.cand_id for o in best.selected] == ["C1"]


def test_budget_constraint_respected_by_all_methods():
    inst = make_instance([100, 90, 80], [0, 0, 0], [[0], [1], [2]],
                         [opt(0, effort=30), opt(1, effort=20), opt(2, effort=20)])
    for sol in (op.solve_milp(inst, 3, 40), op.solve_single_objective(inst, 3, 40),
                op.solve_greedy(inst, 3, 40), op.solve_enumeration(inst, 3, 40)):
        assert sol.effort <= 40
    assert op.solve_milp(inst, 3, 40).new_covered == 170
    # budżet poniżej każdej opcji: rozwiązanie puste (dopuszczalne), nie błąd
    s = op.solve_milp(inst, 3, 5)
    assert s.status == "optimal" and s.selected == [] and s.new_covered == 0


def test_greedy_can_be_suboptimal_and_is_flagged():
    # klasyczny przykład: zachłanny bierze największy zbiór, optimum to dwa mniejsze
    inst = make_instance([10] * 6, [0] * 6, [[0, 1, 2, 3], [0, 1, 4], [2, 3, 5]],
                         [opt(0), opt(1), opt(2)])
    g = op.solve_greedy(inst, 2, None)
    m = op.solve_milp(inst, 2, None)
    assert m.new_covered == 60 and g.new_covered == 50
    assert not g.optimal


def test_one_variant_per_parking():
    o = [opt(0, effort=20, variant="dc50"), opt(0, effort=28, variant="dc100", kw=100.0)]
    inst = make_instance([100], [0], [[0]], o)
    s = op.solve_milp(inst, 5, None)
    assert len(s.selected) == 1 and s.selected[0].variant == "dc50"   # tańszy przy tym samym pokryciu


def test_unverified_limit_and_exclusion():
    covers = [[0], [1], [2]]
    o = [opt(0, cls="C"), opt(1, cls="C"), opt(2, cls="B")]
    inst = make_instance([100, 90, 10], [0, 0, 0], covers, o, scenario={"max_unverified": 1})
    s = op.solve_milp(inst, 3, None)
    assert s.n_unverified == 1 and s.new_covered == 110
    g = op.solve_greedy(inst, 3, None)
    assert g.n_unverified <= 1


def test_infeasible_epsilon_reports_message():
    inst = make_instance([10, 1000], [0, 1], [[0]], [opt(0)], D=[10, 1000], B=[0, 0])
    s = op.solve_milp(inst, 1, None, min_share=0.5)   # dzielnica 1 nieosiągalna
    assert s.status == "infeasible"
    assert "Brak rozwiązania dopuszczalnego" in s.message
    assert not s.feasible and s.selected == []


def test_no_options_is_reported_as_infeasible():
    inst = make_instance([10], [0], [[0]], [])
    s = op.solve_milp(inst, 1, None)
    assert s.status == "infeasible" and "brak dopuszczalnych opcji" in s.message


def test_status_mapping_timeout_and_feasible():
    class Fake:
        status = 0
        sol_status = pulp.LpSolutionNoSolutionFound
    assert op._status(Fake()) == "timeout"
    Fake.sol_status = pulp.LpSolutionIntegerFeasible
    assert op._status(Fake()) == "feasible"
    assert "bez potwierdzenia optymalności" in op.STATUS_PL["feasible"]


def test_equity_lexicographic_prefers_weak_district_when_tied():
    # dwa kandydaty o tym samym przyroście; jeden poprawia słabszą dzielnicę
    inst = make_instance([50, 50], [0, 1], [[0], [1]], [opt(0), opt(1)], D=[100, 1000], B=[50, 900])
    s = op.solve_milp(inst, 1, None)
    # dzielnica 1: 900/1000 -> 950/1000; dzielnica 0: 50/100 -> 100/100 ; min rośnie tylko gdy wybrany 1? nie:
    # min przed = min(0.5, 0.9) = 0.5; wybór C0 -> min(1.0, 0.9)=0.9; wybór C1 -> min(0.5, 0.95)=0.5
    assert [o.cand_id for o in s.selected] == ["C0"]
    assert s.min_share == pytest.approx(0.9)


@pytest.mark.parametrize("seed", range(8))
def test_milp_matches_enumeration_on_random_small_instances(seed):
    rng = np.random.default_rng(seed)
    n_cells, n_c = 25, 8
    pop = rng.integers(1, 100, n_cells)
    district = rng.integers(0, 3, n_cells)
    covers = [sorted(rng.choice(n_cells, rng.integers(1, 7), replace=False)) for _ in range(n_c)]
    options = [opt(j, effort=int(rng.integers(5, 20)), cls=rng.choice(["B", "C"])) for j in range(n_c)]
    inst = make_instance(pop, district, covers, options, scenario={"max_unverified": 2})
    for P in (1, 2, 3):
        for E in (None, 25):
            m = op.solve_milp(inst, P, E, equity_stage=False)
            e = op.solve_enumeration(inst, P, E)
            assert m.new_covered == pytest.approx(e.new_covered)
            assert m.effort == e.effort


def test_pareto_filter_removes_duplicates_and_dominated():
    inst = make_instance([100, 90, 80], [0, 1, 1], [[0], [1], [2]], [opt(0, 10), opt(1, 10), opt(2, 30)])
    a = op.evaluate(inst, [inst.options[0]], "a")
    a2 = op.evaluate(inst, [inst.options[0]], "a-dup")
    b = op.evaluate(inst, [inst.options[2]], "b")    # mniej pokrycia, większy nakład -> zdominowane?
    c = op.evaluate(inst, [inst.options[1]], "c")
    front = op.pareto_filter([a, a2, b, c])
    keys = [s.key() for s in front]
    assert len(keys) == len(set(keys))
    # b (80 os., nakład 30) jest zdominowane przez c (90 os., nakład 10, ten sam lub lepszy min-udział)
    assert b.key() not in keys


def test_epsilon_front_is_nondominated():
    rng = np.random.default_rng(3)
    covers = [sorted(rng.choice(30, 5, replace=False)) for _ in range(8)]
    inst = make_instance(rng.integers(1, 50, 30), rng.integers(0, 3, 30), covers,
                         [opt(j, effort=int(rng.integers(5, 15))) for j in range(8)])
    front, runs = op.epsilon_front(inst, 3, [10, 20, 40], 5)
    assert front and len(runs) >= len(front)
    for s in front:
        for t in front:
            if s is t:
                continue
            assert not (t.new_covered >= s.new_covered and t.min_share >= s.min_share and t.effort <= s.effort
                        and (t.new_covered > s.new_covered or t.min_share > s.min_share or t.effort < s.effort))


# --------------------------------------------------------------------------- interaktywne rozszerzenia (GUI)
def _three_sites():
    # C0 obejmuje 100 os., C1 60 os., C2 40 os. (rozłączne). Dzielnica 0 ma już 40 os. w zasięgu (20%),
    # dzielnica 1 – nikogo, więc tylko C2 podnosi minimalny udział.
    return make_instance([100, 60, 40], [0, 0, 1], [[0], [1], [2]], [opt(0, 10), opt(1, 10), opt(2, 10)],
                         D=[200, 40], B=[40, 0])


def test_forced_site_is_selected_by_milp_and_greedy():
    inst = _three_sites()
    assert {o.cand_id for o in op.solve_milp(inst, 1, None).selected} == {"C0"}
    for sol in (op.solve_milp(inst, 1, None, force=("C2",)), op.solve_greedy(inst, 1, None, force=("C2",))):
        assert {o.cand_id for o in sol.selected} == {"C2"}
        assert sol.new_covered == 40


def test_forcing_more_sites_than_P_or_unknown_site_is_infeasible():
    inst = _three_sites()
    assert op.solve_milp(inst, 1, None, force=("C0", "C1")).status == "infeasible"
    s = op.solve_milp(inst, 2, None, force=("C9",))
    assert s.status == "infeasible" and "C9" in s.message
    assert op.solve_greedy(inst, 1, None, force=("C9",)).status == "infeasible"


def test_weighted_sum_extremes():
    inst = _three_sites()
    cov = op.solve_weighted(inst, 1, None, w_cov=1, w_eq=0, w_eff=0)
    assert {o.cand_id for o in cov.selected} == {"C0"}
    eq = op.solve_weighted(inst, 1, None, w_cov=0.1, w_eq=1, w_eff=0)
    assert {o.cand_id for o in eq.selected} == {"C2"}       # jedyny poprawia dzielnicę 1
    cheap = op.solve_weighted(inst, 1, None, w_cov=0.1, w_eq=0, w_eff=1)
    assert cheap.selected == [] and cheap.status == "optimal"   # kara za nakład przeważa


def test_instance_overrides_exclude_and_effort(tmp_demo_settings):
    from ev_krakow.data import load_processed
    from ev_krakow.demo import run_demo
    run_demo(tmp_demo_settings)
    P = load_processed(tmp_demo_settings)
    base = P.instance(1500, "S1_naklad")
    ex = P.instance(1500, "S1_naklad", exclude=("DEMO_P02",))
    assert all(o.cand_id != "DEMO_P02" for o in ex.options)
    assert len(ex.options) == len(base.options) - sum(o.cand_id == "DEMO_P02" for o in base.options)
    eff = P.instance(1500, "S1_naklad", effort={"extension_discount": 0, "connection_by_class": {"A": 0, "B": 0, "C": 0}},
                     variant_points={"dc100": 7})
    assert {o.effort for o in eff.options} == {7}
    custom = P.instance(1500, "S1_naklad", scenario={"use_connection_effort": False, "exclude_unverified": True,
                                                     "max_unverified": 0})
    assert all(o.cls != "C" for o in custom.options)


def test_gpz_forecast_year_changes_class():
    """Prognoza wolnej mocy GPZ: GPZ z 0 MW w roku bazowym, a z mocą później -> klasa C przechodzi w B."""
    import pandas as pd
    from ev_krakow import screening as scr
    gpz = pd.DataFrame({"gpz_id": [1, 2], "gpz_code": ["A", "B"], "name": ["A", "B"], "mw": [0.0, 5.0],
                        "x": [0.0, 10_000.0], "y": [0.0, 0.0]})
    fc = pd.DataFrame({"gpz_id": [1], "MW_2026": [0.0], "MW_2030": [13.0]})
    cand = pd.DataFrame({"cand_id": ["P1"], "name": ["P1"], "x": [10.0], "y": [0.0], "investment_type": ["rozbudowa"],
                         "existing_devices": ["1"], "existing_devices_source": ["BIP"], "source": ["t"],
                         "source_date": ["2026"]})
    cls = {y: scr.build_screening(cand, None, None, 100, "", gpz=scr.gpz_for_year(gpz, fc, y))["screening_class"][0]
           for y in (2026, 2030)}
    assert cls == {2026: "C", 2030: "B"}
    g = scr.gpz_for_year(gpz, fc, 2030)
    assert list(g["mw_zrodlo"]) == ["prognoza TAURON 2030", "mapa (rok bazowy)"]   # GPZ spoza prognozy bez zmian


# --------------------------------------------------------------------------- grupowe MCDA (ELECTRE III, RSM)
MCDA_CFG = {
    "electre": {"q": 0.05, "p": 0.2},
    "rsm": {"p": 2, "lam": 1.0},
    "experts": [
        {"id": "A", "reliability": 0.6, "weights": [0.7, 0.1, 0.1, 0.1], "veto": [None, None, None, None],
         "reference": {"aspiracja": [[0.8, 0.5, 0.5, 0.5]], "status_quo": [[0.4, 0.3, 0.3, 0.3]],
                       "niepozadane": [[0.1, 0.1, 0.1, 0.1]]}},
        {"id": "B", "reliability": 0.4, "weights": [0.1, 0.1, 0.7, 0.1], "veto": [None, None, 0.5, None],
         "reference": {"aspiracja": [[0.4, 0.3, 0.9, 0.5]], "status_quo": [[0.2, 0.2, 0.5, 0.3]],
                       "niepozadane": [[0.0, 0.0, 0.1, 0.1]]}},
    ],
}


def test_electre_credibility_and_distillation():
    from ev_krakow import mcda
    L = np.array([[1.0, 1.0, 1.0], [0.5, 0.5, 0.5], [0.0, 0.0, 0.0]])
    S = mcda.electre_credibility(L, np.ones(3) / 3, 0.05, 0.2, np.inf)
    assert S[0, 1] == 1.0 and S[1, 0] == 0.0 and S[0, 2] == 1.0     # dominacja -> pełne przewyższanie
    r = mcda.electre_rank(S)
    assert list(np.argsort(-r["score"])) == [0, 1, 2]
    # veto: b dużo lepsze na kryterium z vetem blokuje "a S b" mimo przewagi na pozostałych
    L2 = np.array([[1.0, 1.0, 0.0], [0.8, 0.8, 1.0]])
    w = np.array([0.45, 0.45, 0.1])
    assert mcda.electre_credibility(L2, w, 0.05, 0.2, np.array([np.inf, np.inf, 0.5]))[0, 1] == 0.0
    assert mcda.electre_credibility(L2, w, 0.05, 0.2, np.inf)[0, 1] > 0.5


def test_rsm_expert_orders_by_reference_classes():
    from ev_krakow import mcda
    cls = [np.array([[0.8, 0.8]]), np.array([[0.4, 0.4]]), np.array([[0.1, 0.1]])]
    L = np.array([[0.9, 0.9], [0.6, 0.6], [0.3, 0.3], [0.05, 0.05]])
    r = mcda.rsm_expert(1 - L, cls)
    assert list(np.argsort(-r["score"])) == [0, 1, 2, 3] and not r["sprzecznosci"]
    bad = [np.array([[0.4, 0.4]]), np.array([[0.8, 0.8]]), np.array([[0.1, 0.1]])]   # status quo lepsze od aspiracji
    assert mcda.rsm_expert(1 - L, bad)["sprzecznosci"]


def test_group_reliability_changes_ranking():
    """Ekspert A ceni pokrycie, B – niski nakład: wiarygodność przesuwa zwycięzcę."""
    from ev_krakow import mcda
    X = np.array([[100, 0.5, 30, 10], [40, 0.5, 10, 10]], float)
    L = mcda.relative_levels(X, ["max", "max", "min", "min"])
    for fn in ("electre", "rsm"):
        win = {}
        for ra in (0.95, 0.05):
            ex = mcda.load_experts(MCDA_CFG, [0, 1, 2, 3], reliability={"A": ra, "B": 1 - ra})
            sc = (mcda.electre_group(L, ex, 0.05, 0.2) if fn == "electre" else mcda.rsm_group(L, ex))["score"]
            win[ra] = int(np.argmax(sc))
        assert win[0.95] == 0 and win[0.05] == 1, fn


def test_ranking_ignores_overlap_and_dominance():
    """Dwie lokalizacje o największym przyroście obsługują tych samych mieszkańców: ranking wybiera obie,
    model zbioru wybiera uzupełniające się – i dominuje plan z rankingu."""
    from ev_krakow import mcda
    inst = make_instance([100, 100, 100, 60], [0, 0, 0, 1], [[0, 1, 2], [0, 1, 2], [3]], [opt(0), opt(1), opt(2)])
    r = mcda.solve_electre(inst, 2, None, MCDA_CFG)
    m = op.solve_milp(inst, 2, None)
    assert r.new_covered == 300 and m.new_covered == 360
    d = op.solve_milp(inst, 2, float(r.effort), min_share=r.min_share)
    assert d.new_covered > r.new_covered
