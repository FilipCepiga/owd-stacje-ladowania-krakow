"""Wariant DEMO: deterministycznie generowane dane SYNTETYCZNE do testów i prezentacji.

Wszystkie obiekty mają prefiks "DEMO", a etykieta zbioru trafia do manifestu, eksportów i GUI.
Dane nie przedstawiają rzeczywistej ludności, stacji ani parkingów. Obszar jest umieszczony
w okolicy Krakowa wyłącznie po to, aby podkład mapowy był czytelny.
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer
from shapely.geometry import Point, box

from . import screening as scr
from .config import NO_DATA, Settings
from .preprocess import Manifest, run_core

N = 20          # komórek na bok
CELL = 250.0    # m
ORIGIN_LONLAT = (19.86, 50.02)


def _origin(crs: str) -> tuple[float, float]:
    tr = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    return tr.transform(*ORIGIN_LONLAT)


def generate(settings: Settings, seed: int = 42) -> dict:
    crs = settings["crs"]["work"]
    rng = np.random.default_rng(seed)
    x0, y0 = _origin(crs)
    L = N * CELL

    # dzielnice: 4 ćwiartki
    half = L / 2
    dist = gpd.GeoDataFrame({
        "district_id": [1, 2, 3, 4], "district_no": ["D1", "D2", "D3", "D4"],
        "district": ["DEMO Północny Zachód", "DEMO Północny Wschód", "DEMO Południowy Zachód", "DEMO Południowy Wschód"],
        "district_data_date": ["syntetyczne"] * 4,
        "geometry": [box(x0, y0 + half, x0 + half, y0 + L), box(x0 + half, y0 + half, x0 + L, y0 + L),
                     box(x0, y0, x0 + half, y0 + half), box(x0 + half, y0, x0 + L, y0 + half)]}, crs=crs)

    # komórki ludności: dwa skupiska + tło; jedna komórka ukryta (NaN), kilka zerowych
    rows = []
    for r in range(N):
        for c in range(N):
            cx, cy = x0 + (c + 0.5) * CELL, y0 + (r + 0.5) * CELL
            v = 40 + 900 * np.exp(-(((c - 5) ** 2 + (r - 14) ** 2) / 12.0)) \
                + 700 * np.exp(-(((c - 14) ** 2 + (r - 5) ** 2) / 18.0)) + rng.integers(0, 30)
            rows.append({"cell_id": f"DEMO_{r:02d}_{c:02d}", "pop": float(round(v)), "x": cx, "y": cy,
                         "geometry": box(cx - CELL / 2, cy - CELL / 2, cx + CELL / 2, cy + CELL / 2)})
    cells = gpd.GeoDataFrame(rows, crs=crs)
    cells.loc[cells["cell_id"] == "DEMO_10_10", "pop"] = np.nan        # ukryta (nie zero!)
    cells.loc[cells["cell_id"].isin(["DEMO_00_00", "DEMO_00_19"]), "pop"] = 0.0
    cells["pop_hidden"] = cells["pop"].isna()
    cells["in_city"] = True

    # sieć dróg: siatka ulic co 250 m (narożniki komórek), jedna ulica jednokierunkowa,
    # usunięte odcinki tworzą objazd (rzeka/tory)
    tr = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    nid = lambda i, j: 1_000_000 + i * 100 + j  # noqa: E731
    node_rows, edge_rows = [], []
    for i in range(N + 1):
        for j in range(N + 1):
            lon, lat = tr.transform(x0 + j * CELL, y0 + i * CELL)
            node_rows.append((nid(i, j), lon, lat))
    for i in range(N + 1):
        for j in range(N + 1):
            if j < N:
                ow = 1 if i == 8 else 0
                edge_rows.append((nid(i, j), nid(i, j + 1), 900_000 + i, "residential", ow))
            if i < N and not (i == 9 and 3 <= j <= 16):   # bariera między północą a południem
                edge_rows.append((nid(i, j), nid(i + 1, j), 800_000 + j, "residential", 0))
    road_nodes = pd.DataFrame(node_rows, columns=["node_id", "lon", "lat"])
    road_edges = pd.DataFrame(edge_rows, columns=["u", "v", "way_id", "highway", "oneway"])

    # istniejące stacje (sieć bazowa) – skupione na północnym zachodzie
    st_xy = [(4, 15), (6, 13), (3, 11)]
    stations = gpd.GeoDataFrame({
        "station_uid": [f"DEMO_ST_{k}" for k in range(len(st_xy))],
        "name": [f"DEMO stacja istniejąca {k + 1}" for k in range(len(st_xy))],
        "source": "DEMO (syntetyczne)", "n_stations": 1, "n_points_known": [2.0, 4.0, np.nan],
        "status": NO_DATA,
        # stacje w węzłach siatki ulic (narożniki komórek)
        "geometry": [Point(x0 + c * CELL, y0 + r * CELL) for c, r in st_xy]}, crs=crs)
    stations["x"], stations["y"] = stations.geometry.x, stations.geometry.y

    # kandydaci: 12 parkingów z różnymi klasami informacji przyłączeniowej
    cspec = [  # (kolumna, wiersz, typ, klasa docelowa, potwierdzona moc kW)
        (4.02, 15.0, "rozbudowa", "B", None),   # 5 m od istniejącej stacji (ten sam węzeł) -> brak przyrostu
        (14, 5, "nowa instalacja", "A", 120),
        (15, 7, "nowa instalacja", "A", 60),     # DC 100 kW niedopuszczalne
        (12, 3, "nowa instalacja", "C", None),
        (17, 4, "nowa instalacja", "B", None),
        (9, 6, "nowa instalacja", "C", None),
        (16, 15, "nowa instalacja", "C", None),
        (13, 17, "nowa instalacja", "B", None),
        (2, 4, "nowa instalacja", "C", None),
        (5, 2, "nowa instalacja", "B", None),
        (10, 12, "nowa instalacja", "C", None),
        (18, 11, "nowa instalacja", "B", None),
    ]
    cand_rows, power_rows, card_rows = [], [], []
    for k, (c, r, inv, cls, kw) in enumerate(cspec):
        if inv == "rozbudowa":   # ten sam wjazd/węzeł co istniejąca stacja
            cx, cy = x0 + c * CELL, y0 + r * CELL
        else:
            cx, cy = x0 + (c + 0.5) * CELL, y0 + (r + 0.5) * CELL
        cid = f"DEMO_P{k + 1:02d}"
        cand_rows.append({
            "cand_id": cid, "name": f"DEMO parking {chr(65 + k)}", "kind": "DEMO parking syntetyczny",
            "geometry": Point(cx, cy), "polygon": box(cx - 30, cy - 20, cx + 30, cy + 20),
            "capacity": float(60 + 20 * k), "capacity_source": "DEMO", "ev_spaces_ztp": np.nan,
            "source": "DEMO (syntetyczne)", "source_url": "", "source_date": "syntetyczne",
            "verification": "DEMO", "bip_stations": 0, "bip_points_inferred": np.nan, "bip_model": NO_DATA,
            "investment_type": inv,
            "existing_devices": "DEMO stacja istniejąca 1" if inv == "rozbudowa" else NO_DATA,
            "existing_devices_source": "DEMO" if inv == "rozbudowa" else NO_DATA,
            "baseline_station_nearby": "DEMO_ST_0" if inv == "rozbudowa" else NO_DATA,
        })
        if cls == "B" and inv != "rozbudowa":
            power_rows.append({"osm_id": f"DEMO_T{k}", "power": "transformer", "x": cx + 40, "y": cy})
        if kw is not None:
            card_rows.append({**{col: NO_DATA for col in scr.CARD_COLUMNS}, "parking_id": cid,
                              "parking_name": f"DEMO parking {chr(65 + k)}",
                              "potwierdzona_dodatkowa_moc_kw": str(kw),
                              "infrastruktura_typ": "DEMO złącze kablowe nN",
                              "status_weryfikacji": "DEMO potwierdzony",
                              "zrodlo_informacji": "DEMO (syntetyczne warunki przyłączenia)"})
    cand = gpd.GeoDataFrame(cand_rows, geometry="geometry", crs=crs)
    cand["x"], cand["y"] = cand.geometry.x, cand.geometry.y
    dj = gpd.sjoin(cand[["geometry"]], dist[["district_id", "district", "geometry"]], how="left", predicate="within")
    cand["district_id"] = dj["district_id"].groupby(level=0).first()
    cand["district"] = dj["district"].groupby(level=0).first()
    power = pd.DataFrame(power_rows)
    manual = pd.DataFrame(card_rows, columns=scr.CARD_COLUMNS)

    # zapis wejść syntetycznych (przejrzystość)
    ddir = settings.raw_dir
    cells.drop(columns="geometry").to_csv(ddir / "demo_cells.csv", index=False)
    manual.to_csv(ddir / "demo_karty_parkingow.csv", index=False)
    cand.drop(columns=["polygon"]).to_crs(4326).to_file(ddir / "demo_candidates.geojson", driver="GeoJSON")
    stations.to_crs(4326).to_file(ddir / "demo_stations.geojson", driver="GeoJSON")
    manual_loaded = scr.load_cards(ddir / "demo_karty_parkingow.csv")
    return {"cells": cells, "districts": dist, "stations": stations, "cand": cand,
            "road_nodes": road_nodes, "road_edges": road_edges, "power": power, "manual": manual_loaded}


def run_demo(settings: Settings) -> dict:
    if not settings.is_demo:
        raise ValueError("run_demo wymaga konfiguracji demo (configs/demo.yaml)")
    g = generate(settings)
    man = Manifest(settings)
    man.stage(1, "generowanie danych syntetycznych (DEMO)", {
        "komorki": len(g["cells"]), "komorki_ukryte": int(g["cells"]["pop_hidden"].sum()),
        "stacje": len(g["stations"]), "kandydaci": len(g["cand"]), "wezly_drog": len(g["road_nodes"])},
        notes="DEMO – dane syntetyczne, nie przedstawiają rzeczywistości.")
    man.stage(2, "ujednolicenie CRS i identyfikatorów", {"CRS": settings["crs"]["work"]})
    man.stage(3, "przycięcie do obszaru analizy", {"komorki_w_obszarze": len(g["cells"])})
    man.stage(4, "deduplikacja; stacje vs punkty", {"stacje": len(g["stations"]),
                                                    "kandydaci_rozbudowa": int((g["cand"]["investment_type"] == "rozbudowa").sum())})
    return run_core(settings, man, g["cells"], g["districts"], g["stations"], g["cand"], g["road_nodes"],
                    g["road_edges"], g["power"], g["manual"],
                    "DEMO – brak odniesienia do GESUT.", {"dane": "DEMO – syntetyczne (src/ev_krakow/demo.py, seed=42)"})
