"""Importery źródeł miejskich i statystycznych: ZTP (P+R), BIP (urządzenia), MSIP (dzielnice), GUS (siatka)."""
from __future__ import annotations

import json
import unicodedata
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio

GUS_HIDDEN_CODES = {-1, -9, -99, -999}


def norm_name(s: str | None) -> str:
    """Normalizacja nazw do łączenia rekordów (bez diakrytyków, prefiksu P+R, wielkości liter)."""
    if s is None or (isinstance(s, float) and np.isnan(s)):
        return ""
    s = str(s).replace("P+R", "").replace("P&R", "").replace("ł", "l").replace("Ł", "L")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return " ".join(s.lower().replace("-", " ").split())


# --------------------------------------------------------------------------- ZTP
def load_ztp_pr(path: Path) -> gpd.GeoDataFrame:
    """Warstwa 'P+R Kraków' (ArcGIS Online ZTP, FeatureServer Park_and_Ride/0).

    Pole ``m_elektryczne`` to liczba MIEJSC POSTOJOWYCH dla pojazdów elektrycznych,
    a nie liczba stacji ani punktów ładowania.
    """
    g = gpd.read_file(path)
    g = g.rename(columns={"Nazwa": "name", "m_ogolem": "capacity",
                          "m_elektryczne": "ev_spaces_ztp", "m_niepełnosp": "disabled_spaces"})
    g["source"] = "ZTP Kraków – warstwa P+R (ArcGIS Online)"
    g["source_url"] = ("https://services-eu1.arcgis.com/svTzSt3AvH7sK6q9/arcgis/rest/services/"
                       "Park_and_Ride/FeatureServer/0")
    g["key"] = g["name"].map(norm_name)
    return g.set_crs("EPSG:4326", allow_override=True)


def load_bip_devices(path: Path) -> pd.DataFrame:
    """Tabela urządzeń przepisana z OPZ (BIP Kraków zid=592987).

    ``liczba_stacji_bip`` to liczba STACJI (urządzeń). Liczba punktów nie jest podana wprost;
    kolumna ``punkty_wnioskowane`` wynika z oznaczenia modelu (2M -> 2 gniazda, 1M -> 1)
    i jest wnioskiem wymagającym potwierdzenia w EIPA.
    """
    df = pd.read_csv(path)
    df["key"] = df["parking_name_bip"].map(norm_name)

    def outlets(model: str) -> float:
        m = str(model)
        if " 2M" in m or m.startswith("EVB 2M"):
            return 2.0
        if " 1M" in m:
            return 1.0
        return np.nan

    df["gniazda_na_stacje_wnioskowane"] = df["model_stacji_bip"].map(outlets)
    df["punkty_wnioskowane"] = df["liczba_stacji_bip"] * df["gniazda_na_stacje_wnioskowane"]
    df["status_eipa"] = "brak danych"  # do zestawienia z aktualnym wyciągiem EIPA
    return df


# --------------------------------------------------------------------------- MSIP
def load_districts(path: Path) -> gpd.GeoDataFrame:
    g = gpd.read_file(path)
    keep = ["id_dzielni", "nr_dzielni", "nazwa", "data_aktua", "geometry"]
    g = g[[c for c in keep if c in g.columns]].rename(
        columns={"id_dzielni": "district_id", "nr_dzielni": "district_no", "nazwa": "district",
                 "data_aktua": "district_data_date"})
    g["district_id"] = g["district_id"].astype(int)
    return g.sort_values("district_id").reset_index(drop=True)


# --------------------------------------------------------------------------- GUS
def read_gus_subset(gpkg_or_subset: Path, bbox_3035: tuple[float, float, float, float]) -> gpd.GeoDataFrame:
    """Wczytuje komórki siatki NSP 2021 250 m w prostokącie (EPSG:3035)."""
    g = pyogrio.read_dataframe(gpkg_or_subset, bbox=bbox_3035)
    return g


def clean_gus(g: gpd.GeoDataFrame, value_col: str = "TOT") -> tuple[gpd.GeoDataFrame, dict]:
    """Oznacza wartości ukryte/puste jako ``pop_hidden`` – NIE zamienia ich na 0.

    Zwraca ramkę z kolumnami ``pop`` (float, NaN gdy ukryte), ``pop_hidden`` (bool).
    """
    g = g.copy()
    v = pd.to_numeric(g[value_col], errors="coerce")
    hidden = v.isna() | v.isin(GUS_HIDDEN_CODES) | (v < 0)
    g["pop"] = v.where(~hidden, np.nan).astype(float)
    g["pop_hidden"] = hidden
    g = g.rename(columns={"code": "cell_id"})
    rep = {"komorki": int(len(g)), "komorki_ukryte_lub_puste": int(hidden.sum()),
           "komorki_zero": int((v == 0).sum()), "ludnosc_jawna": float(np.nansum(g["pop"]))}
    return g, rep


def write_json(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
