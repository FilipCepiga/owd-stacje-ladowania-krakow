"""Eksperymenty obliczeniowe, eksporty CSV/JSON i wykresy (tylko z wykonanych przebiegów)."""
from __future__ import annotations

import datetime as dt
import json
import platform
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from . import mcda  # noqa: E402
from . import optimize as op  # noqa: E402
from .config import ROOT, Settings, dataset_label  # noqa: E402
from .data import Processed, load_processed  # noqa: E402

# paleta referencyjna (kolejność stała): S0..S3
SCEN_COLORS = {"S0_ignoruj": "#257de0", "S1_naklad": "#f47230",
               "S2_limit_niezweryfikowanych": "#00b894", "S3_tylko_udokumentowane": "#f2a600"}
SCEN_MARK = {"S0_ignoruj": "o", "S1_naklad": "s", "S2_limit_niezweryfikowanych": "^", "S3_tylko_udokumentowane": "D"}
SCEN_SHORT = {"S0_ignoruj": "S0 bez kryterium energ.", "S1_naklad": "S1 nakład wg screeningu",
              "S2_limit_niezweryfikowanych": "S2 ≤1 niezweryfikowana", "S3_tylko_udokumentowane": "S3 tylko udokumentowane"}
TEXT = "#191919"
TEXT2 = "#666666"
GRID = "#e6e6e6"


def _style(ax, title: str, xlabel: str, ylabel: str) -> None:
    ax.set_title(title, loc="left", fontsize=11, color=TEXT)
    ax.set_xlabel(xlabel, color=TEXT2)
    ax.set_ylabel(ylabel, color=TEXT2)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=TEXT2)


def _stamp(fig, label: str) -> None:
    fig.text(0.01, 0.005, f"Zbiór: {label}", fontsize=7, color=TEXT2)


def _export(df: pd.DataFrame, path, label: str) -> None:
    df = df.copy()
    df.insert(0, "zbior_danych", label)
    df.to_csv(path, index=False)


def run_experiments(settings: Settings, quick: bool = False) -> dict:
    t_all = time.time()
    P = load_processed(settings)
    ex = settings["experiments"]
    opt = settings["optimization"]
    kw = dict(solver=opt["solver"], time_limit=opt["time_limit_s"], gap=opt["mip_gap"])
    label = dataset_label(settings)
    out, fig_dir = settings.exports_dir, settings.figures_dir
    thresholds = ex["thresholds_m"] if not quick else [settings["coverage"]["default_threshold_m"]]
    invest = ex["investments"]
    budgets = ex["budgets"]
    scen = ex["scenarios"]

    # ------------------------------------------------------------- 1. siatka eksperymentów
    rows, sols = [], {}
    insts = {}
    for R in thresholds:
        for sc in scen:
            inst = P.instance(R, sc)
            insts[(R, sc)] = inst
            for Pn in invest:
                for E in budgets:
                    for meth, fn in (("MILP leksykograficzny", lambda: op.solve_milp(inst, Pn, E, **kw)),
                                     ("MILP jednocelowy", lambda: op.solve_single_objective(inst, Pn, E, **kw)),
                                     ("zachłanny", lambda: op.solve_greedy(inst, Pn, E))):
                        s = fn()
                        s.method = meth
                        rows.append(s.to_row(inst))
                        sols[(R, sc, Pn, E, meth)] = s
    grid = pd.DataFrame(rows)
    _export(grid, out / "wyniki_siatka.csv", label)

    # ------------------------------------------------------------- 2. sieć bazowa vs plany (dzielnice)
    R0 = settings["coverage"]["default_threshold_m"]
    drows = []
    for sc in scen:
        inst = insts[(R0, sc)]
        base_share = inst.B / inst.D
        for Pn in invest:
            s = sols[(R0, sc, Pn, None, "MILP leksykograficzny")]
            for k, name in enumerate(inst.district_names):
                drows.append({"scenariusz": sc, "P": Pn, "prog_m": R0, "dzielnica": name,
                              "ludnosc": inst.D[k], "udzial_bazowy": round(base_share[k], 5),
                              "udzial_po": round(s.district_share[k], 5),
                              "przyrost_pp": round(100 * (s.district_share[k] - base_share[k]), 3)})
    dist_df = pd.DataFrame(drows)
    _export(dist_df, out / "pokrycie_dzielnic.csv", label)

    # ------------------------------------------------------------- 3. wpływ screeningu energetycznego
    comp = []
    for R in thresholds:
        for Pn in invest:
            for E in budgets:
                ref = sols[(R, "S0_ignoruj", Pn, E, "MILP leksykograficzny")]
                for sc in scen:
                    s = sols[(R, sc, Pn, E, "MILP leksykograficzny")]
                    a, b = {o.cand_id for o in ref.selected}, {o.cand_id for o in s.selected}
                    comp.append({"prog_m": R, "P": Pn, "budzet": E if E is not None else "brak", "scenariusz": sc,
                                 "status": s.status, "nowo_objeci": round(s.new_covered),
                                 "roznica_vs_S0": round(s.new_covered - ref.new_covered),
                                 "naklad_pkt": s.effort, "niezweryfikowane_C": s.n_unverified,
                                 "usuniete_vs_S0": ";".join(sorted(a - b)), "dodane_vs_S0": ";".join(sorted(b - a)),
                                 "ten_sam_plan_co_S0": a == b})
    comp_df = pd.DataFrame(comp)
    _export(comp_df, out / "porownanie_energetyczne.csv", label)

    # ------------------------------------------------------------- 4. częstotliwość wyboru
    main = grid[grid["metoda"] == "MILP leksykograficzny"]
    n_feas = int((main["status"].isin(["optimal", "feasible"])).sum())
    cnt: dict[str, int] = {}
    for w in main["wybrane"].dropna():
        for item in filter(None, w.split(";")):
            cid = item.split("[")[0]
            cnt[cid] = cnt.get(cid, 0) + 1
    cand = P.candidates.set_index("cand_id")
    freq = pd.DataFrame([{"cand_id": c, "nazwa": cand.loc[c, "name"], "dzielnica": cand.loc[c, "district"],
                          "typ_inwestycji": cand.loc[c, "investment_type"], "klasa": cand.loc[c, "screening_class"],
                          "liczba_wyborow": cnt.get(c, 0), "udzial_przebiegow": round(cnt.get(c, 0) / max(n_feas, 1), 4)}
                         for c in P.candidates["cand_id"]]).sort_values(["liczba_wyborow", "cand_id"], ascending=[False, True])
    _export(freq, out / "czestotliwosc_wyboru.csv", label)

    # ------------------------------------------------------------- 5. front ε-ograniczeń
    eps = opt["epsilon"]
    Rf, Pf = ex.get("front_threshold_m", R0), ex.get("front_investments", max(invest))
    fronts, all_runs = [], []
    for sc in ex.get("front_scenarios", scen):
        inst = insts.get((Rf, sc)) or P.instance(Rf, sc)
        front, runs = op.epsilon_front(inst, Pf, eps["budget_levels"], eps["equity_steps"], **kw)
        for k, s in enumerate(front):
            r = s.to_row(inst)
            r["front_id"] = f"{sc}#{k + 1}"
            fronts.append(r)
        for s in runs:
            all_runs.append(s.to_row(inst))
    front_df = pd.DataFrame(fronts)
    _export(front_df, out / "front_pareto.csv", label)
    _export(pd.DataFrame(all_runs), out / "front_wszystkie_przebiegi.csv", label)

    # ------------------------------------------------------------- 6. weryfikacja: enumeracja vs MILP
    ver = []
    ntop = ex.get("enumeration_top_candidates", 12)
    for sc in ["S0_ignoruj", "S2_limit_niezweryfikowanych"]:
        inst = insts.get((R0, sc)) or P.instance(R0, sc)
        small = _restrict(inst, ntop)
        for Pn in (1, 2, 3):
            for E in (None, 70):
                m = op.solve_milp(small, Pn, E, lexicographic=True, equity_stage=False, **kw)
                e = op.solve_enumeration(small, Pn, E, max_options=ntop * 2)
                ver.append({"scenariusz": sc, "P": Pn, "budzet": E if E is not None else "brak",
                            "opcje": len(small.options), "milp_pokrycie": round(m.new_covered),
                            "enum_pokrycie": round(e.new_covered), "milp_naklad": m.effort, "enum_naklad": e.effort,
                            "zgodne": abs(m.new_covered - e.new_covered) < 0.5 and m.effort == e.effort,
                            "czas_milp_s": round(m.runtime_s, 3), "czas_enum_s": round(e.runtime_s, 3)})
    ver_df = pd.DataFrame(ver)
    _export(ver_df, out / "weryfikacja_enumeracja.csv", label)

    # ------------------------------------------------------------- 7. przypadki brzegowe (komunikaty)
    edge = []
    inst = insts[(R0, "S3_tylko_udokumentowane")]
    s = op.solve_milp(inst, 3, None, min_share=0.99, **kw)
    edge.append({"przypadek": "ε: min. udział dzielnicy 99%", **s.to_row(inst)})
    s = op.solve_milp(inst, 3, None, time_limit=1e-3, solver=kw["solver"])
    edge.append({"przypadek": "limit czasu 0.001 s", **s.to_row(inst)})
    _export(pd.DataFrame(edge), out / "przypadki_brzegowe.csv", label)

    # ------------------------------------------------------------- 8. wariant mocy (wrażliwość)
    var_df = None
    if ex.get("variant_sensitivity"):
        vr = []
        for sc in scen:
            for vids in ([v["id"]] for v in settings["variants"]):
                inst = P.instance(R0, sc, vids)
                for Pn in invest:
                    s = op.solve_milp(inst, Pn, None, **kw)
                    vr.append({"wariant": "+".join(vids), "opcje_dopuszczalne": len(inst.options), **s.to_row(inst)})
        var_df = pd.DataFrame(vr)
        _export(var_df, out / "wrazliwosc_wariant_mocy.csv", label)

    # ------------------------------------------------------------- 9. grupowe metody rankingowe vs MILP
    mc = settings["mcda"]
    solvers = {mcda.ELECTRE: mcda.solve_electre, mcda.RSM: mcda.solve_rsm}
    mrows = []
    for R in thresholds:
        for sc in scen:
            inst = insts[(R, sc)]
            for Pn in range(1, 7):
                m = op.solve_milp(inst, Pn, None, **kw)
                for meth, fn in solvers.items():
                    s = fn(inst, Pn, None, mc)
                    row = {"prog_m": R, "scenariusz": sc, "P": Pn, "metoda": meth, "status": s.status,
                           "nowo_objeci": round(s.new_covered), "min_udzial": round(s.min_share, 5),
                           "naklad_pkt": s.effort, "wybrane": ";".join(o.cand_id for o in s.selected),
                           "milp_lex_nowo_objeci": round(m.new_covered), "milp_lex_min_udzial": round(m.min_share, 5),
                           "milp_lex_naklad": m.effort,
                           "tau_ekspertow_srednia": s.params.get("zgodnosc", {}).get("tau_srednia_par")}
                    if s.feasible and s.selected:
                        d = op.solve_milp(inst, Pn, float(s.effort), min_share=s.min_share - 1e-9, **kw)
                        row.update({"test_nowo_objeci": round(d.new_covered), "test_min_udzial": round(d.min_share, 5),
                                    "test_naklad": d.effort, "test_wybrane": ";".join(o.cand_id for o in d.selected),
                                    "zdominowany": bool(d.feasible and d.new_covered > s.new_covered + 0.5),
                                    "przewaga_milp": round(d.new_covered - s.new_covered),
                                    "przewaga_milp_proc": round(100 * (d.new_covered / s.new_covered - 1), 1)
                                    if s.new_covered else None})
                    mrows.append(row)
    mcda_df = pd.DataFrame(mrows)
    _export(mcda_df, out / "porownanie_mcda.csv", label)

    # ------------------------------------------------------------- 9b. rok przyłączenia (prognoza wolnej mocy GPZ)
    yrows = []
    R0 = settings["coverage"]["default_threshold_m"]
    for y in P.gpz_years():
        for sc in [x for x in ("S1_naklad", "S3_tylko_udokumentowane") if x in scen]:
            inst = P.instance(R0, sc, gpz_year=y)
            for Pn in (3, 5):
                s = op.solve_milp(inst, Pn, None, **kw)
                yrows.append({"rok": y, "prog_m": R0, "scenariusz": sc, "P": Pn,
                              "klasa_B": int((P.cards[f"klasa_{y}"] == "B").sum()),
                              "klasa_C": int((P.cards[f"klasa_{y}"] == "C").sum()),
                              "status": s.status, "nowo_objeci": round(s.new_covered), "min_udzial": round(s.min_share, 5),
                              "naklad_pkt": s.effort, "wybrane_C": s.n_unverified,
                              "wybrane": ";".join(o.cand_id for o in s.selected)})
    year_df = pd.DataFrame(yrows)
    if len(year_df):
        _export(year_df, out / "wrazliwosc_rok_gpz.csv", label)

    # ------------------------------------------------------------- 10. wrażliwość na skład grupy ekspertów
    R0 = settings["coverage"]["default_threshold_m"]
    ids = [e["id"] for e in mc["experts"]]
    erows = []
    for sc in [x for x in ("S1_naklad", "S3_tylko_udokumentowane") if x in scen]:
        inst = insts.get((R0, sc)) or P.instance(R0, sc)
        Pn = 3
        for meth, fn in solvers.items():
            g = fn(inst, Pn, None, mc)
            g_rank = [c for c, _, _ in g.params.get("ranking", [])]
            configs = [("grupa", None)] + [(f"tylko {e}", [e]) for e in ids] + \
                      [(f"bez {e}", [x for x in ids if x != e]) for e in ids]
            for name, act in configs:
                s = g if act is None else fn(inst, Pn, None, mc, active=act)
                r = [c for c, _, _ in s.params.get("ranking", [])]
                common = [c for c in g_rank if c in r]
                tau = mcda._tau(np.array([-g_rank.index(c) for c in common], float),
                                np.array([-r.index(c) for c in common], float)) if len(common) > 2 else None
                erows.append({"prog_m": R0, "scenariusz": sc, "P": Pn, "metoda": meth, "sklad": name,
                              "wybrane": ";".join(o.cand_id for o in s.selected), "nowo_objeci": round(s.new_covered),
                              "min_udzial": round(s.min_share, 5), "naklad_pkt": s.effort,
                              "plan_jak_grupa": {o.cand_id for o in s.selected} == {o.cand_id for o in g.selected},
                              "tau_top15_z_grupa": tau})
    exp_df = pd.DataFrame(erows)
    _export(exp_df, out / "eksperci_wrazliwosc.csv", label)

    # ------------------------------------------------------------- wykresy
    figs = _figures(settings, grid, dist_df, freq, front_df, comp_df, var_df, label, fig_dir, thresholds, mcda_df)

    summary = {
        "zbior_danych": label, "wykonano": dt.datetime.now().isoformat(timespec="seconds"),
        "python": platform.python_version(), "pulp": __import__("pulp").__version__,
        "solver": opt["solver"], "liczba_przebiegow_siatki": len(grid),
        "statusy_siatki": grid["status"].value_counts().to_dict(),
        "punkty_frontu": len(front_df), "przebiegi_epsilon": len(all_runs),
        "enumeracja_zgodna": bool(ver_df["zgodne"].all()),
        "mcda_planow": int(mcda_df["zdominowany"].notna().sum()),
        "mcda_zdominowanych": int(mcda_df["zdominowany"].fillna(False).astype(bool).sum()),
        "mcda_mediana_przewagi_milp_proc": float(mcda_df.loc[mcda_df["zdominowany"].fillna(False).astype(bool),
                                                               "przewaga_milp_proc"].median())
        if mcda_df["zdominowany"].fillna(False).astype(bool).any() else None,
        "eksperci_plan_jak_grupa": f"{int(exp_df['plan_jak_grupa'].sum())}/{len(exp_df)}" if len(exp_df) else None,
        "wykresy": [str(Path(f).resolve().relative_to(ROOT)) if Path(f).resolve().is_relative_to(ROOT) else str(f) for f in figs],
        "czas_calkowity_s": round(time.time() - t_all, 1),
        "uwaga": "Front Pareto dotyczy przebadanej siatki progów (nakład × min. udział dzielnicy).",
    }
    (out / "podsumowanie.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def _restrict(inst: op.Instance, n: int) -> op.Instance:
    """Mała instancja: n kandydatów o największym indywidualnym przyroście (do enumeracji)."""
    gains = [(float(inst.pop[c].sum()), -j) for j, c in enumerate(inst.cand_cover)]
    keep = sorted(range(len(gains)), key=lambda j: gains[j], reverse=True)[:n]
    keep_set = set(keep)
    opts = [o for o in inst.options if o.cand_idx in keep_set]
    return op.Instance(inst.threshold_m, inst.scenario_id, inst.scenario, inst.pop, inst.cell_global,
                       inst.cell_district, inst.cand_ids, inst.cand_cover, opts, inst.district_names,
                       inst.D, inst.B, meta={**inst.meta, "restricted_to": n})


def _figures(settings, grid, dist_df, freq, front_df, comp_df, var_df, label, fig_dir, thresholds,
             mcda_df=None) -> list[str]:
    files = []
    main = grid[(grid["metoda"] == "MILP leksykograficzny") & (grid["budzet"] == "brak")]

    # 1. pokrycie całkowite vs P dla progów (małe wielokrotności po progu)
    fig, axes = plt.subplots(1, len(thresholds), figsize=(4.2 * len(thresholds), 3.6), sharey=False, squeeze=False)
    for ax, R in zip(axes[0], thresholds):
        sub = main[main["prog_m"] == R]
        base = sub["pokrycie_bazowe"].iloc[0] * 100 if len(sub) else np.nan
        ax.axhline(base, color="#999999", linestyle="--", linewidth=1)
        ax.text(0.02, base, " sieć bazowa", va="bottom", fontsize=8, color=TEXT2, transform=ax.get_yaxis_transform())
        for sc in reversed(list(SCEN_COLORS)):   # S0 rysowane na końcu (na wierzchu)
            col = SCEN_COLORS[sc]
            d = sub[sub["scenariusz"] == sc].sort_values("P")
            if d.empty:
                continue
            ax.plot(d["P"], d["pokrycie_calkowite"] * 100, color=col, linewidth=2 if sc != "S0_ignoruj" else 1.2,
                    linestyle="-" if sc != "S0_ignoruj" else (0, (4, 2)), marker=SCEN_MARK[sc],
                    markersize=8 if sc != "S0_ignoruj" else 5, label=SCEN_SHORT[sc])
        s0 = sub[sub["scenariusz"] == "S0_ignoruj"].set_index("P")["pokrycie_calkowite"]
        s1 = sub[sub["scenariusz"] == "S1_naklad"].set_index("P")["pokrycie_calkowite"]
        if len(s0) and s0.equals(s1):
            ax.text(0.98, 0.04, "S0 i S1: to samo pokrycie\n(S1 zmienia tylko nakład)", transform=ax.transAxes,
                    ha="right", va="bottom", fontsize=7, color=TEXT2)
        _style(ax, f"Próg {R / 1000:g} km po drogach", "liczba nowych instalacji P", "mieszkańcy w zasięgu [%]")
        ax.set_xticks(sorted(main["P"].unique()))
    h, lab = axes[0][0].get_legend_handles_labels()
    fig.legend(h[::-1], lab[::-1], fontsize=8, frameon=False, loc="upper center", ncol=4, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0.03, 1, 0.92))
    _stamp(fig, label)
    files.append(_save(fig, fig_dir / "pokrycie_vs_P.png"))

    # 2. pokrycie dzielnic: baza vs plan (S0 i S2, P max)
    Pm = dist_df["P"].max()
    fig, ax = plt.subplots(figsize=(9, 5.2))
    d0 = dist_df[(dist_df["scenariusz"] == "S0_ignoruj") & (dist_df["P"] == Pm)].sort_values("udzial_bazowy")
    y = np.arange(len(d0))
    ax.barh(y, d0["udzial_bazowy"] * 100, height=0.6, color="#c9d9ee", label="sieć bazowa")
    ax.barh(y, (d0["udzial_po"] - d0["udzial_bazowy"]) * 100, left=d0["udzial_bazowy"] * 100, height=0.6,
            color="#257de0", label=f"przyrost – plan S0, P={Pm}")
    d2 = dist_df[(dist_df["scenariusz"] == "S2_limit_niezweryfikowanych") & (dist_df["P"] == Pm)].set_index("dzielnica")
    ax.scatter(d2.loc[d0["dzielnica"], "udzial_po"] * 100, y, color="#00b894", s=36, zorder=3,
               edgecolor="white", linewidth=1.5, label=f"plan S2, P={Pm}")
    ax.set_yticks(y, d0["dzielnica"])
    _style(ax, f"Udział mieszkańców w zasięgu ładowania w dzielnicach (próg {dist_df['prog_m'].iloc[0] / 1000:g} km)",
           "mieszkańcy dzielnicy w zasięgu [%]", "")
    ax.grid(axis="x", color=GRID)
    ax.grid(axis="y", visible=False)
    ax.legend(fontsize=8, frameon=False, loc="lower right")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    _stamp(fig, label)
    files.append(_save(fig, fig_dir / "pokrycie_dzielnic.png"))

    # 3. front Pareto – małe wielokrotności po scenariuszu; wypełnienie = poprawa najsłabszej dzielnicy
    scs = [sc for sc in SCEN_COLORS if len(front_df) and (front_df["scenariusz"] == sc).any()]
    if scs:
        nc = 2 if len(scs) > 1 else 1
        nr = int(np.ceil(len(scs) / nc))
        fig, axes = plt.subplots(nr, nc, figsize=(5 * nc, 3.4 * nr), sharex=True, sharey=True, squeeze=False)
        zb = front_df["min_udzial_dzielnicy"].min()
        for ax, sc in zip(axes.flat, scs):
            d = front_df[front_df["scenariusz"] == sc]
            col = SCEN_COLORS[sc]
            hi = d["min_udzial_dzielnicy"] > zb + 1e-9
            ax.plot(d.loc[~hi, "naklad_pkt"], d.loc[~hi, "nowo_objeci"], linewidth=0, marker="o", markersize=8,
                    markerfacecolor="white", markeredgecolor=col, markeredgewidth=2,
                    label=f"najsłabsza dzielnica bez zmian ({zb * 100:.1f}%)")
            ax.plot(d.loc[hi, "naklad_pkt"], d.loc[hi, "nowo_objeci"], linewidth=0, marker="o", markersize=8,
                    markerfacecolor=col, markeredgecolor="white", markeredgewidth=1.5,
                    label="najsłabsza dzielnica poprawiona")
            _style(ax, SCEN_SHORT[sc], "nakład [pkt]", "nowo objęci mieszkańcy")
            ax.legend(fontsize=7, frameon=False, loc="lower right")
        for ax in axes.flat[len(scs):]:
            ax.set_visible(False)
        fig.suptitle("Front niezdominowany metody ε-ograniczeń (przebadana siatka progów)", x=0.01, ha="left",
                     fontsize=11, color=TEXT)
        fig.tight_layout(rect=(0, 0.03, 1, 0.96))
        _stamp(fig, label)
        files.append(_save(fig, fig_dir / "front_pareto.png"))

    # 3b. front: min udział vs nowe pokrycie
    fig, ax = plt.subplots(figsize=(8, 4.6))
    for sc, col in SCEN_COLORS.items():
        d = front_df[front_df["scenariusz"] == sc] if len(front_df) else front_df
        if d.empty:
            continue
        ax.plot(d["min_udzial_dzielnicy"] * 100, d["nowo_objeci"], color=col, linewidth=0, marker="o",
                markersize=7, markeredgecolor="white", markeredgewidth=1.5, label=SCEN_SHORT[sc])
    _style(ax, "Kompromis: najsłabsza dzielnica vs nowe pokrycie (punkty frontu)",
           "udział mieszkańców w zasięgu w najsłabszej dzielnicy [%]", "nowo objęci mieszkańcy")
    ax.legend(fontsize=8, frameon=False)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    _stamp(fig, label)
    files.append(_save(fig, fig_dir / "front_rownosc.png"))

    # 4. częstotliwość wyboru
    f = freq[freq["liczba_wyborow"] > 0].head(15).iloc[::-1]
    fig, ax = plt.subplots(figsize=(9, max(2.5, 0.32 * len(f) + 1)))
    ax.barh(np.arange(len(f)), f["udzial_przebiegow"] * 100, height=0.6, color="#257de0")
    ax.set_yticks(np.arange(len(f)), [f"{n} [{k}]" for n, k in zip(f["nazwa"], f["klasa"])], fontsize=8)
    for yy, v in enumerate(f["udzial_przebiegow"] * 100):
        ax.text(v + 0.5, yy, f"{v:.0f}%", va="center", fontsize=7, color=TEXT2)
    _style(ax, "Częstotliwość wyboru (MILP, cała siatka)", "udział przebiegów [%]", "")
    ax.grid(axis="x", color=GRID)
    ax.grid(axis="y", visible=False)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    _stamp(fig, label)
    files.append(_save(fig, fig_dir / "czestotliwosc_wyboru.png"))

    # 5. wpływ scenariusza energetycznego (próg domyślny, bez limitu nakładu)
    R0 = settings["coverage"]["default_threshold_m"]
    c = comp_df[(comp_df["prog_m"] == R0) & (comp_df["budzet"] == "brak")]
    fig, ax = plt.subplots(figsize=(8, 4))
    Ps = sorted(c["P"].unique())
    w = 0.8 / max(len(SCEN_COLORS), 1)
    for k, (sc, col) in enumerate(SCEN_COLORS.items()):
        d = c[c["scenariusz"] == sc].set_index("P").reindex(Ps)
        ax.bar(np.arange(len(Ps)) + (k - 1.5) * w, d["nowo_objeci"], width=w * 0.92, color=col, label=SCEN_SHORT[sc])
    ax.set_xticks(np.arange(len(Ps)), [f"P = {p}" for p in Ps])
    _style(ax, f"Nowo objęci mieszkańcy wg scenariusza energetycznego (próg {R0 / 1000:g} km)", "", "mieszkańcy")
    ax.legend(fontsize=8, frameon=False)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    _stamp(fig, label)
    files.append(_save(fig, fig_dir / "scenariusze_energetyczne.png"))

    # 6. wrażliwość na wariant mocy (tylko gdy wykonano)
    if var_df is not None and len(var_df):
        fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
        for vid, col in zip([v["id"] for v in settings["variants"]], ("#257de0", "#f47230", "#14B8A6")):
            d = var_df[(var_df["wariant"] == vid) & (var_df["scenariusz"] == "S1_naklad")].sort_values("P")
            axes[0].plot(d["P"], d["naklad_pkt"], color=col, marker="o", linewidth=2, label=vid)
            axes[1].plot(d["P"], d["nowo_objeci"], color=col, marker="o", linewidth=2, label=vid)
        _style(axes[0], "Nakład wg wariantu mocy (S1)", "P", "nakład [pkt]")
        _style(axes[1], "Nowo objęci wg wariantu mocy (S1)", "P", "mieszkańcy")
        axes[0].legend(fontsize=8, frameon=False)
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        _stamp(fig, label)
        files.append(_save(fig, fig_dir / "wariant_mocy.png"))

    # 7. metody rankingowe vs MILP (próg domyślny): nowe pokrycie i test dominacji
    if mcda_df is not None and len(mcda_df):
        R0 = settings["coverage"]["default_threshold_m"]
        scs = [sc for sc in ("S1_naklad", "S3_tylko_udokumentowane") if (mcda_df["scenariusz"] == sc).any()]
        fig, axes = plt.subplots(1, len(scs), figsize=(5.2 * len(scs), 3.8), sharey=True, squeeze=False)
        for ax, sc in zip(axes[0], scs):
            d = mcda_df[(mcda_df["prog_m"] == R0) & (mcda_df["scenariusz"] == sc)]
            m = d[d["metoda"] == mcda.ELECTRE].sort_values("P")
            ax.plot(m["P"], m["milp_lex_nowo_objeci"], color="#257de0", marker="o", linewidth=2, label="MILP (zbiór)")
            for meth, col, mk in ((mcda.ELECTRE, "#c026d3", "s"), (mcda.RSM, "#e11d48", "^")):
                x = d[d["metoda"] == meth].sort_values("P")
                ax.plot(x["P"], x["nowo_objeci"], color=col, marker=mk, linewidth=1.6, label=f"{meth} (grupa ekspertów)")
                dom = x[x["zdominowany"].fillna(False).astype(bool)]
                ax.scatter(dom["P"], dom["nowo_objeci"], s=120, facecolor="none", edgecolor=col, linewidth=1.2)
            _style(ax, SCEN_SHORT[sc], "liczba nowych instalacji P", "nowo objęci mieszkańcy")
            ax.set_xticks(sorted(d["P"].unique()))
        axes[0][0].legend(fontsize=8, frameon=False, loc="upper left")
        fig.suptitle(f"Grupowy ranking lokalizacji (ELECTRE III, RSM) a model pokrycia – próg {R0 / 1000:g} km; "
                     "okrąg = plan zdominowany przez MILP", x=0.01, ha="left", fontsize=10, color=TEXT)
        fig.tight_layout(rect=(0, 0.03, 1, 0.93))
        _stamp(fig, label)
        files.append(_save(fig, fig_dir / "mcda_vs_milp.png"))
    return files


def _save(fig, path) -> str:
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return str(path)
