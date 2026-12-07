"""Wczytywanie przetworzonych danych (wspólne dla CLI, eksperymentów i GUI)."""
from __future__ import annotations

import json
from dataclasses import dataclass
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

    def instance(self, threshold_m: float, scenario_id: str, variant_ids: list[str] | None = None) -> Instance:
        s = self.settings
        vids = variant_ids or s["base_variants"]
        return build_instance(self.cells, self.candidates, self.dist_existing, self.dist_candidates,
                              self.cards, self.districts, threshold_m, scenario_id, s.scenario(scenario_id),
                              [s.variant(v) for v in vids], s["effort"])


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
