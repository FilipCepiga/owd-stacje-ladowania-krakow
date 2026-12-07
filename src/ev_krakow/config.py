"""Wczytywanie konfiguracji i rozwiązywanie ścieżek projektu."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "configs"

#: tekst brakującej wartości w kartach i eksportach (brak danych != 0)
NO_DATA = "brak danych"


@dataclass
class Settings:
    """Konfiguracja przebiegu (real / demo) z rozwiązanymi ścieżkami."""

    raw: dict[str, Any]
    name: str

    @property
    def dataset(self) -> str:
        return self.raw["dataset"]

    @property
    def is_demo(self) -> bool:
        return self.dataset == "demo"

    def path(self, key: str) -> Path:
        p = ROOT / self.raw["paths"][key]
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def raw_dir(self) -> Path:
        return self.path("raw")

    @property
    def processed_dir(self) -> Path:
        return self.path("processed")

    @property
    def exports_dir(self) -> Path:
        return self.path("exports")

    @property
    def figures_dir(self) -> Path:
        return self.path("figures")

    def __getitem__(self, key: str) -> Any:
        return self.raw[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.raw.get(key, default)

    def variant(self, vid: str) -> dict:
        for v in self.raw["variants"]:
            if v["id"] == vid:
                return v
        raise KeyError(f"Nieznany wariant stacji: {vid}")

    def scenario(self, sid: str) -> dict:
        try:
            return self.raw["energy_scenarios"][sid]
        except KeyError as exc:
            raise KeyError(f"Nieznany scenariusz energetyczny: {sid}") from exc


def _deep_update(base: dict, upd: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in upd.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_update(out[k], v)
        else:
            out[k] = v
    return out


def load_settings(name: str = "default") -> Settings:
    """Wczytuje ``configs/<name>.yaml``; pliki inne niż default dziedziczą po default."""
    base = yaml.safe_load((CONFIG_DIR / "default.yaml").read_text(encoding="utf-8"))
    if name not in ("default", "real"):
        path = CONFIG_DIR / f"{name}.yaml"
        if not path.exists():
            raise FileNotFoundError(f"Brak pliku konfiguracji {path}")
        base = _deep_update(base, yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    return Settings(raw=base, name=name)


def dataset_label(settings: Settings) -> str:
    """Etykieta umieszczana w każdym eksporcie i raporcie."""
    if settings.is_demo:
        return "DEMO – dane syntetyczne, nie przedstawiają rzeczywistości"
    return "REAL – dane rzeczywiste (patrz rejestr danych)"
