"""Wczytywanie przetworzonych danych (wspólne dla CLI, eksperymentów i GUI)."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, replace
from pathlib import Path

import geopandas as gpd
import pandas as pd

from .config import Settings
from .optimize import Instance, build_instance

FILES = ["cells.parquet", "districts.parquet", "stations_existing.parquet", "candidates.parquet",
         "dist_existing.parquet", "dist_candidates.parquet", "screening_cards.csv", "manifest.json"]


@dataclass
class Processed:
    cells: gpd.GeoDataFrame
    districts: gpd.GeoDataFrame
    stations: gpd.GeoDataFrame
    candidates: gpd.GeoDataFrame
    dist_existing: pd.DataFrame
    dist_candidates: pd.DataFrame
    cards: pd.DataFrame
    manifest: dict
    settings: Settings

    def instance(self, threshold_m: float, scenario_id: str, variant_ids: list[str] | None = None, *,
                 scenario: dict | None = None, effort: dict | None = None,
                 variant_points: dict[str, int] | None = None, exclude: tuple[str, ...] = (),
                 gpz_year: int | None = None) -> Instance:
        """Instancja modelu. Parametry nazwane nadpisują konfigurację (GUI: scenariusz własny, skala nakładu,
        wykluczone lokalizacje) bez zmiany plików konfiguracyjnych. ``gpz_year`` – rok przyłączenia: klasy
        screeningu wg prognozy wolnej mocy GPZ na ten rok (kolumny ``klasa_<rok>`` kart)."""
        s = self.settings
        vids = variant_ids or s["base_variants"]
        variants = [copy.deepcopy(s.variant(v)) for v in vids]
        for v in variants:
            if variant_points and v["id"] in variant_points:
                v["effort_points"] = int(variant_points[v["id"]])
        cards = self.cards
        if gpz_year is not None:
            col = f"klasa_{int(gpz_year)}"
            if col not in cards.columns:
                raise ValueError(f"Brak klas screeningu dla roku {gpz_year} (dostępne: {self.gpz_years()})")
            cards = cards.assign(screening_class=cards[col])
        inst = build_instance(self.cells, self.candidates, self.dist_existing, self.dist_candidates,
                              cards, self.districts, threshold_m, scenario_id,
                              scenario if scenario is not None else s.scenario(scenario_id),
                              variants, effort if effort is not None else s["effort"])
        if exclude:
            ex = set(exclude)
            opts = [o for o in inst.options if o.cand_id not in ex]
            inst = replace(inst, options=opts, meta={**inst.meta, "n_options": len(opts), "wykluczone": sorted(ex)})
        return inst


def _gpz_years(self) -> list[int]:
    return sorted(int(c.split("_")[1]) for c in self.cards.columns if c.startswith("klasa_"))


Processed.gpz_years = _gpz_years


def missing_files(directory: Path) -> list[str]:
    return [f for f in FILES if not (directory / f).exists()]


def load_processed(settings: Settings) -> Processed:
    d = settings.processed_dir
    miss = missing_files(d)
    if miss:
        raise FileNotFoundError(f"Brak przetworzonych plików w {d}: {miss}. Uruchom: "
                                f"python -m ev_krakow {'demo' if settings.is_demo else 'preprocess'}")
    cards = pd.read_csv(d / "screening_cards.csv")
    return Processed(
        cells=gpd.read_parquet(d / "cells.parquet"),
        districts=gpd.read_parquet(d / "districts.parquet"),
        stations=gpd.read_parquet(d / "stations_existing.parquet"),
        candidates=gpd.read_parquet(d / "candidates.parquet"),
        dist_existing=pd.read_parquet(d / "dist_existing.parquet"),
        dist_candidates=pd.read_parquet(d / "dist_candidates.parquet"),
        cards=cards,
        manifest=json.loads((d / "manifest.json").read_text(encoding="utf-8")),
        settings=settings,
    )
