"""Interfejs wiersza poleceń: ``python -m ev_krakow <polecenie>``."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _settings(name: str):
    from .config import load_settings
    return load_settings(name)


def cmd_preprocess(a) -> None:
    s = _settings(a.config)
    if s.is_demo:
        from .demo import run_demo
        run_demo(s)
    else:
        from .preprocess import run_preprocess
        run_preprocess(s)
    print(f"Zapisano: {s.processed_dir}")


def cmd_demo(a) -> None:
    from .demo import run_demo
    s = _settings("demo")
    run_demo(s)
    print(f"Zapisano dane DEMO: {s.processed_dir}")


def cmd_import_eipa(a) -> None:
    """Walidacja i kopia lokalnych plików EIPA do data/raw/eipa (bez pobierania z sieci)."""
    import shutil

    from .io_eipa import REQUIRED, OPTIONAL, import_eipa
    src = Path(a.directory)
    imp = import_eipa(src)
    print(json.dumps({"raport": imp.report, "wygenerowano": imp.generated}, ensure_ascii=False, indent=2))
    if a.copy:
        dst = _settings("default").raw_dir / "eipa"
        dst.mkdir(parents=True, exist_ok=True)
        for n in list(REQUIRED) + OPTIONAL:
            if (src / n).exists() and (src / n).resolve() != (dst / n).resolve():
                shutil.copy2(src / n, dst / n)
        print(f"Skopiowano do {dst}. Uruchom ponownie: python -m ev_krakow preprocess")


def cmd_cards_template(a) -> None:
    from .screening import write_template
    p = write_template(Path(a.out))
    print(f"Szablon karty parkingu: {p}")


def cmd_collect_energy(a) -> None:
    """Agent zbierający dane o sieci energetycznej: OSM (Overpass API) + GESUT (Geoportal/KIUT -> MSIP Kraków)."""
    import pandas as pd

    from .io_energy import collect
    s = _settings("default")
    cpath = s.processed_dir / "candidates.parquet"
    if not cpath.exists():
        raise FileNotFoundError(f"{cpath} – najpierw: ev-krakow preprocess (lista parkingów kandydackich)")
    import geopandas as gpd
    cand = pd.read_parquet(cpath, columns=["cand_id", "name", "x", "y"])
    d = gpd.read_parquet(s.processed_dir / "districts.parquet")
    bbox = tuple(gpd.GeoSeries([d.unary_union.buffer(s["area"]["graph_buffer_m"])], crs=d.crs).to_crs(4326).total_bounds)
    sc = s["screening"].get("energy", {})
    man = collect(s.raw_dir, cand, bbox, radius_m=float(a.radius or sc.get("gesut_window_m", 250)),
                  skip_osm=a.skip_osm, skip_gesut=a.skip_gesut)
    print(json.dumps(man, ensure_ascii=False, indent=2, default=str))
    print("Uruchom ponownie: ev-krakow preprocess (screening z nowymi danymi)")


def cmd_solve(a) -> None:
    from . import optimize as op
    from .data import load_processed
    s = _settings(a.config)
    P = load_processed(s)
    thr = a.threshold if a.threshold is not None else s["coverage"]["default_threshold_m"]
    inst = P.instance(thr, a.scenario, a.variants.split(",") if a.variants else None)
    kw = dict(solver=s["optimization"]["solver"], time_limit=s["optimization"]["time_limit_s"])
    if a.method == "milp":
        sol = op.solve_milp(inst, a.P, a.budget, min_share=a.min_share, **kw)
    elif a.method == "single":
        sol = op.solve_single_objective(inst, a.P, a.budget, **kw)
    elif a.method == "greedy":
        sol = op.solve_greedy(inst, a.P, a.budget)
    else:
        sol = op.solve_enumeration(inst, a.P, a.budget, max_options=10_000)
    print(json.dumps(sol.to_row(inst), ensure_ascii=False, indent=2, default=str))


def cmd_experiments(a) -> None:
    from .experiments import run_experiments
    s = _settings(a.config)
    summ = run_experiments(s, quick=a.quick)
    print(json.dumps(summ, ensure_ascii=False, indent=2))


def cmd_info(a) -> None:
    from .data import missing_files
    for name in ("default", "demo"):
        s = _settings(name)
        miss = missing_files(s.processed_dir)
        print(f"{name:8s} {s.processed_dir}: {'gotowe' if not miss else 'brak ' + ', '.join(miss)}")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="ev-krakow", description="Rozmieszczenie stacji ładowania EV w Krakowie")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("preprocess", help="pipeline danych (configs/<config>.yaml)")
    s.add_argument("--config", default="default")
    s.set_defaults(fn=cmd_preprocess)

    s = sub.add_parser("demo", help="generuje i przetwarza dane DEMO (syntetyczne)")
    s.set_defaults(fn=cmd_demo)

    s = sub.add_parser("import-eipa", help="waliduje lokalne pliki JSON EIPA")
    s.add_argument("directory", help="katalog z pool.json, station.json, point.json [dynamic.json ...]")
    s.add_argument("--copy", action="store_true", help="skopiuj do data/raw/eipa")
    s.set_defaults(fn=cmd_import_eipa)

    s = sub.add_parser("cards-template", help="zapisuje szablon CSV karty parkingu")
    s.add_argument("--out", default="data/raw/manual/karty_parkingow_szablon.csv")
    s.set_defaults(fn=cmd_cards_template)

    s = sub.add_parser("collect-energy", help="pobiera dane o sieci energetycznej (Overpass OSM + GESUT Geoportal)")
    s.add_argument("--radius", type=float, default=None, help="okno GESUT wokół parkingu [m]")
    s.add_argument("--skip-osm", action="store_true")
    s.add_argument("--skip-gesut", action="store_true")
    s.set_defaults(fn=cmd_collect_energy)

    s = sub.add_parser("solve", help="pojedyncze rozwiązanie")
    s.add_argument("--config", default="default")
    s.add_argument("--threshold", type=float, default=None, help="m; domyślnie coverage.default_threshold_m")
    s.add_argument("--scenario", default="S1_naklad")
    s.add_argument("--P", type=int, default=3)
    s.add_argument("--budget", type=float, default=None)
    s.add_argument("--min-share", type=float, default=None)
    s.add_argument("--variants", default=None, help="np. dc50,dc100")
    s.add_argument("--method", choices=["milp", "single", "greedy", "enum"], default="milp")
    s.set_defaults(fn=cmd_solve)

    s = sub.add_parser("experiments", help="siatka eksperymentów, front ε, eksporty i wykresy")
    s.add_argument("--config", default="default")
    s.add_argument("--quick", action="store_true", help="tylko próg domyślny")
    s.set_defaults(fn=cmd_experiments)

    s = sub.add_parser("info", help="status przetworzonych danych")
    s.set_defaults(fn=cmd_info)

    a = p.parse_args(argv)
    try:
        a.fn(a)
    except FileNotFoundError as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
