"""Importer lokalnych plików JSON z EIPA (Ewidencja Infrastruktury Paliw Alternatywnych, UDT).

Dostęp do plików wymaga rejestracji w EIPA (https://eipa.udt.gov.pl/reader/docs).
Kod NIE pobiera danych automatycznie i NIE przechowuje danych logowania – pliki
``pool.json``, ``station.json``, ``point.json`` (opcjonalnie ``dynamic.json``,
``dictionary.json``, ``operator.json``) należy pobrać ręcznie do ``data/raw/eipa/``
(instrukcja w ``data/raw/eipa/README.md``) lub wskazać katalogiem w CLI.

Struktura plików zgodnie z dokumentacją EIPA: obiekt ``{"data": [...], "generated": "..."}``.
Rozróżniamy:
* bazę (pool) – miejsce/lokalizację operatora,
* stację (station, ``type == "E"``) – urządzenie,
* punkt ładowania (point) – element stacji umożliwiający ładowanie jednego pojazdu.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

REQUIRED = {
    "pool.json": {"id", "latitude", "longitude"},
    "station.json": {"id", "pool_id", "type"},
    "point.json": {"id", "station_id"},
}
OPTIONAL = ["dynamic.json", "dictionary.json", "operator.json"]


class EipaSchemaError(ValueError):
    """Błąd struktury pliku EIPA."""


@dataclass
class EipaImport:
    stations: gpd.GeoDataFrame
    generated: dict[str, str]
    report: dict = field(default_factory=dict)


def _load(path: Path) -> tuple[list[dict], str | None]:
    with path.open(encoding="utf-8") as f:
        obj = json.load(f)
    if not isinstance(obj, dict) or "data" not in obj or not isinstance(obj["data"], list):
        raise EipaSchemaError(f"{path.name}: oczekiwano obiektu z tablicą 'data'")
    return obj["data"], obj.get("generated")


def _check_fields(name: str, rows: list[dict]) -> list[str]:
    missing_counts = []
    req = REQUIRED.get(name, set())
    if rows:
        keys = set().union(*(r.keys() for r in rows[:500]))
        absent = req - keys
        if absent:
            raise EipaSchemaError(f"{name}: brak wymaganych pól {sorted(absent)}")
    for k in sorted(req):
        n = sum(1 for r in rows if r.get(k) is None)
        if n:
            missing_counts.append(f"{name}.{k}: {n} pustych")
    return missing_counts


def _point_power(p: dict) -> float:
    powers = [c.get("power") for c in (p.get("connectors") or []) if c.get("power") is not None]
    powers += [s.get("power") for s in (p.get("charging_solutions") or []) if s.get("power") is not None]
    return float(max(powers)) if powers else np.nan


def _point_is_dc(p: dict, dc_modes: set[int]) -> bool | None:
    modes = [s.get("mode") for s in (p.get("charging_solutions") or [])]
    if not modes:
        return None
    return any(m in dc_modes for m in modes)


def import_eipa(directory: Path, city_filter: str | None = None) -> EipaImport:
    """Wczytuje pliki EIPA i zwraca stacje elektryczne z liczbą punktów i statusem.

    ``city_filter`` – opcjonalne zawężenie po ``location.city`` (np. "Kraków"); przestrzenne
    przycięcie wykonuje pipeline, więc domyślnie nie filtrujemy po nazwie.
    """
    directory = Path(directory)
    files = {n: directory / n for n in list(REQUIRED) + OPTIONAL}
    missing = [n for n in REQUIRED if not files[n].exists()]
    if missing:
        raise FileNotFoundError(
            f"Brak plików EIPA w {directory}: {missing}. Zob. data/raw/eipa/README.md")

    report: dict = {"brakujace_pola": []}
    generated: dict[str, str] = {}
    data: dict[str, list[dict]] = {}
    for n in REQUIRED:
        rows, gen = _load(files[n])
        report["brakujace_pola"] += _check_fields(n, rows)
        data[n] = rows
        generated[n] = gen
    dyn: dict[int, dict] = {}
    if files["dynamic.json"].exists():
        rows, generated["dynamic.json"] = _load(files["dynamic.json"])
        dyn = {r["point_id"]: r for r in rows if "point_id" in r}
    dc_modes: set[int] = set()
    if files["dictionary.json"].exists():
        with files["dictionary.json"].open(encoding="utf-8") as f:
            d = json.load(f)
        for m in d.get("charging_mode", []):
            if "DC" in str(m.get("name", "")).upper():
                dc_modes.add(m["id"])

    pools = {p["id"]: p for p in data["pool.json"]}
    st_rows = []
    for s in data["station.json"]:
        if s.get("type") != "E":
            continue
        pool = pools.get(s.get("pool_id"), {})
        lat = s.get("latitude") if s.get("latitude") is not None else pool.get("latitude")
        lon = s.get("longitude") if s.get("longitude") is not None else pool.get("longitude")
        loc = s.get("location") or {}
        st_rows.append({
            "eipa_station_id": s["id"], "eipa_pool_id": s.get("pool_id"),
            "pool_name": pool.get("name"), "operator_id": pool.get("operator_id"),
            "street": pool.get("street"), "city": loc.get("city") or pool.get("city"),
            "lat": lat, "lon": lon, "ts": s.get("ts"),
            "pool_accessibility": pool.get("accessibility"),
        })
    st = pd.DataFrame(st_rows)
    report["stacje_E"] = len(st)
    if st.empty:
        raise EipaSchemaError("Brak stacji elektrycznych (type='E') w station.json")

    pts = pd.DataFrame([{
        "point_id": p["id"], "eipa_station_id": p["station_id"],
        "max_power_kw": _point_power(p),
        "is_dc": _point_is_dc(p, dc_modes),
        "availability": (dyn.get(p["id"], {}).get("status") or {}).get("availability"),
    } for p in data["point.json"]])
    report["punkty"] = len(pts)
    orphan = ~pts["eipa_station_id"].isin(st["eipa_station_id"])
    report["punkty_bez_stacji_E"] = int(orphan.sum())
    pts = pts[~orphan]
    agg = pts.groupby("eipa_station_id").agg(
        n_points=("point_id", "count"),
        max_power_kw=("max_power_kw", "max"),
        n_dc=("is_dc", lambda s: int(np.nansum([bool(x) for x in s if x is not None]))),
        n_status_known=("availability", lambda s: int(s.notna().sum())),
        n_available=("availability", lambda s: int((s == 1).sum())),
    ).reset_index()
    st = st.merge(agg, on="eipa_station_id", how="left")
    st["n_points"] = st["n_points"].fillna(0).astype(int)
    report["stacje_bez_punktow"] = int((st["n_points"] == 0).sum())
    bad_xy = st["lat"].isna() | st["lon"].isna()
    report["stacje_bez_wspolrzednych"] = int(bad_xy.sum())
    st = st[~bad_xy]
    if city_filter:
        st = st[st["city"].fillna("").str.contains(city_filter, case=False)]
    gdf = gpd.GeoDataFrame(st, geometry=gpd.points_from_xy(st["lon"], st["lat"]), crs="EPSG:4326")
    gdf["source"] = "EIPA/UDT"
    gdf["station_uid"] = "eipa_" + gdf["eipa_station_id"].astype(str)
    return EipaImport(stations=gdf, generated=generated, report=report)
