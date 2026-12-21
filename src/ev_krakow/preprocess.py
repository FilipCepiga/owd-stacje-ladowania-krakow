"""Odtwarzalny pipeline przetwarzania danych rzeczywistych (CLI: ``python -m ev_krakow preprocess``).

Etapy (numeracja zgodna z manifestem):
 1. import i walidacja schematu, raport braków
 2. ujednolicenie CRS (EPSG:2180), identyfikatorów i jednostek
 3. przycięcie komórek i kandydatów do obszaru analizy (+ bufor dla grafu i stacji)
 4. deduplikacja; rozróżnienie stacji i punktów ładowania
 5. przypisanie komórek do dzielnic (reguła centroidu)
 6. przypięcie komórek, stacji i wjazdów parkingowych do grafu dróg
 7. macierz odległości po drogach (parquet)
 8. pokrycie bazowe i kontrola jakości
"""
from __future__ import annotations

import datetime as dt
import json
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from . import candidates as cand_mod
from . import io_energy
from . import io_sources as src
from . import network as net
from . import screening as scr
from .config import NO_DATA, Settings, dataset_label

GESUT_NOTE = ("Sieć lokalna nN/SN: inwentarz GESUT (Geoportal KIUT -> MSIP Kraków) zebrany automatycznie "
              "(ev-krakow collect-energy); przewód SN w pobliżu = krótsze przyłącze, nie dostępna moc – "
              "do weryfikacji razem z warunkami przyłączenia.")


class Manifest:
    def __init__(self, settings: Settings):
        self.data = {"dataset": settings.dataset, "etykieta": dataset_label(settings),
                     "utworzono": dt.datetime.now().isoformat(timespec="seconds"), "etapy": []}
        self._t = time.time()

    def stage(self, no: int, name: str, counts: dict, notes: str = "") -> None:
        now = time.time()
        self.data["etapy"].append({"etap": no, "nazwa": name, "liczebnosci": counts,
                                   "uwagi": notes, "czas_s": round(now - self._t, 2)})
        self._t = now
        print(f"[{no}] {name}: {counts}")

    def save(self, path: Path) -> None:
        src.write_json(self.data, path)


def _osm_cache(settings: Settings, bbox_wgs84) -> dict:
    from .io_osm import extract_osm
    cache = settings.processed_dir / "cache"
    cache.mkdir(exist_ok=True)
    pbfs = sorted((settings.raw_dir / "osm").glob("*.osm.pbf"))
    if not pbfs:
        raise FileNotFoundError("Brak pliku OSM PBF w data/raw/osm (zob. data/raw/README.md)")
    pbf = pbfs[-1]
    stamp = cache / "osm_source.json"
    names = ["road_nodes", "road_edges", "charging", "parking", "parking_entrances", "power"]
    if stamp.exists() and json.loads(stamp.read_text())["pbf"] == pbf.name and \
            [round(v, 5) for v in json.loads(stamp.read_text()).get("bbox", [])] == [round(v, 5) for v in bbox_wgs84] and \
            all((cache / f"osm_{n}.parquet").exists() for n in names):
        out = {}
        for n in names:
            p = cache / f"osm_{n}.parquet"
            out[n] = gpd.read_parquet(p) if n not in ("road_nodes", "road_edges") else pd.read_parquet(p)
        out["pbf"] = pbf.name
        return out
    cfg = settings["network"]
    out = extract_osm(pbf, bbox_wgs84, cfg["drivable_highways"], cfg["excluded_access"], cfg["excluded_service"])
    for n in names:
        out[n].to_parquet(cache / f"osm_{n}.parquet")
    stamp.write_text(json.dumps({"pbf": pbf.name, "bbox": bbox_wgs84}))
    out["pbf"] = pbf.name
    return out


def _gus_cells(settings: Settings, bbox3035) -> gpd.GeoDataFrame:
    gdir = settings.raw_dir / "gus"
    subset = gdir / "NSP2021_TOT_GRID250m_krakow_subset.gpkg"
    if subset.exists():
        return gpd.read_file(subset)
    full = gdir / "NSP2021_TOT_GRID250m.gpkg"
    if not full.exists():
        z = gdir / "NSP2021_TOT_GRID250m_GPKG.zip"
        if not z.exists():
            raise FileNotFoundError("Brak siatki GUS (zob. data/raw/README.md)")
        import zipfile
        zipfile.ZipFile(z).extractall(gdir)
    g = src.read_gus_subset(full, bbox3035)
    g.to_file(subset, driver="GPKG")  # wycinek surowych danych bez zmian wartości
    return g


def run_preprocess(settings: Settings) -> dict:
    crs = settings["crs"]["work"]
    man = Manifest(settings)
    raw = settings.raw_dir

    # ------------------------------------------------------------------ 1. import i walidacja
    districts = src.load_districts(raw / "msip/dzielnice_shp/Dzielnice.shp").to_crs(crs)
    city = gpd.GeoDataFrame(geometry=[districts.unary_union], crs=crs)
    gbuf = city.buffer(settings["area"]["graph_buffer_m"])
    sbuf = city.buffer(settings["area"]["station_buffer_m"])
    bbox_wgs = tuple(gpd.GeoSeries(gbuf, crs=crs).to_crs(4326).total_bounds)
    bbox3035 = tuple(gpd.GeoSeries(gbuf, crs=crs).to_crs(3035).total_bounds)

    gus_raw = _gus_cells(settings, bbox3035)
    cells, gus_rep = src.clean_gus(gus_raw)
    pr = src.load_ztp_pr(raw / "ztp/ztp_park_and_ride_arcgis.geojson")
    bip = src.load_bip_devices(raw / "bip/bip_urzadzenia_pr.csv")
    osm = _osm_cache(settings, bbox_wgs)
    eipa_dir = raw / "eipa"
    eipa = None
    eipa_rep = {"status": "brak lokalnych plików EIPA – sieć bazowa z OSM + BIP"}
    if settings["baseline"]["prefer"] == "eipa" and (eipa_dir / "station.json").exists():
        from .io_eipa import import_eipa
        imp = import_eipa(eipa_dir)
        eipa = imp.stations
        eipa_rep = {"status": "wczytano", **imp.report, "generated": imp.generated}
    man.stage(1, "import i walidacja", {
        "dzielnice": len(districts), "komorki_GUS_prostokat": gus_rep["komorki"],
        "komorki_GUS_ukryte_lub_puste": gus_rep["komorki_ukryte_lub_puste"],
        "PR_ZTP": len(pr), "BIP_wiersze": len(bip),
        "OSM_wezly_drog": len(osm["road_nodes"]), "OSM_odcinki": len(osm["road_edges"]),
        "OSM_stacje_ladowania": len(osm["charging"]), "OSM_parkingi": len(osm["parking"]),
        "OSM_power": len(osm["power"]), "EIPA": eipa_rep["status"]},
        notes="Wartości ukryte/puste GUS oznaczane pop_hidden=True (nie zero).")

    # ------------------------------------------------------------------ 2. CRS i identyfikatory
    cells = cells.to_crs(crs)
    cells["cell_id"] = cells["cell_id"].astype(str)
    cent = cells.geometry.centroid
    cells["x"], cells["y"] = cent.x, cent.y
    man.stage(2, "ujednolicenie CRS i identyfikatorów",
              {"CRS": crs, "komorki": len(cells), "duplikaty_id_komorek": int(cells["cell_id"].duplicated().sum())},
              notes="Jednostki: metry (EPSG:2180), ludność = osoby (NSP 2021, stan 31.03.2021).")

    # ------------------------------------------------------------------ 3. przycięcie
    n0 = len(cells)
    in_city = gpd.GeoSeries(gpd.points_from_xy(cells["x"], cells["y"]), crs=crs).within(city.unary_union)
    cells["in_city"] = in_city.to_numpy()
    touches_city = cells.intersects(city.unary_union)
    edge_out = touches_city & ~cells["in_city"]
    edge_pop = float(cells.loc[edge_out, "pop"].sum())
    cells = cells[cells["in_city"]].copy().reset_index(drop=True)
    man.stage(3, "przycięcie do obszaru analizy", {
        "komorki_przed": n0, "komorki_w_Krakowie(centroid)": len(cells),
        "komorki_graniczne_z_centroidem_poza": int(edge_out.sum()),
        "ludnosc_komorek_granicznych_poza": edge_pop,
        "bufor_grafu_m": settings["area"]["graph_buffer_m"], "bufor_stacji_m": settings["area"]["station_buffer_m"]},
        notes="Komórka należy do analizy, gdy jej centroid leży w granicach Krakowa.")

    # ------------------------------------------------------------------ 4. deduplikacja, stacje/punkty
    baseline, brep = cand_mod.build_baseline_stations(
        osm["charging"], eipa, bip, pr, sbuf, crs, settings["baseline"]["include_bip_devices"])
    osm_date = _osm_date(osm["pbf"])
    ztp_date = "2026-01-30 (dataLastEditDate warstwy); pobrano 2026-12-07"
    # typ inwestycji („rozbudowa”) – względem WSZYSTKICH istniejących ładowarek (AC i DC)
    cand, crep = cand_mod.build_candidates(pr, osm["parking"], bip, baseline, city, districts, crs,
                                           settings["candidates"], osm_date, ztp_date)
    n_all = len(baseline)
    if settings["baseline"].get("dc_only"):
        baseline = baseline[baseline["dc"]].reset_index(drop=True)
    brep["siec_bazowa"] = (f"tylko DC: {len(baseline)} z {n_all} lokalizacji"
                           if settings["baseline"].get("dc_only") else f"wszystkie: {n_all}")
    man.stage(4, "deduplikacja; stacje vs punkty", {**brep, **crep,
              "stacje_z_znana_liczba_punktow": int(baseline["n_points_known"].notna().sum()),
              "suma_znanych_punktow": float(baseline["n_points_known"].sum())},
              notes="OSM capacity = liczba pojazdów ładowanych jednocześnie (≈ punkty); brak tagu = brak danych.")

    # obiekty energetyczne OSM: świeży stan z Overpass API (collect-energy), awaryjnie z ekstraktu PBF
    ovp = io_energy.load_overpass_power(raw / "energy/osm_power_overpass.json", crs)
    if ovp is not None:
        power, power_src = ovp, ovp.attrs["source"]
    else:
        power = osm["power"].to_crs(crs)
        power = power.assign(x=power.geometry.x, y=power.geometry.y)
        power_src = f"OSM PBF {osm['pbf']}"
    # wskaźnik B: tylko obiekty sieci rozdzielczej SN/nN; pomijamy podstacje trakcyjne,
    # przemysłowe i GPZ (bliskość GPZ nie informuje o możliwości przyłączenia w nN)
    sub = power["substation"].fillna("")
    power = power[(power["power"] == "transformer") |
                  ((power["power"] == "substation") & sub.isin(["minor_distribution", ""]))].reset_index(drop=True)
    energy = io_energy.load_energy_indicators(raw / "energy/energia_kandydaci.csv")
    bdot = io_energy.bdot_indicators(raw / "bdot10k/Krakow_EV.gpkg", cand)
    manual_path = raw / "manual/karty_parkingow.csv"
    manual = scr.load_cards(manual_path) if manual_path.exists() else None
    scr.write_template(raw / "manual/karty_parkingow_szablon.csv")
    sc = settings["screening"]
    gpz = scr.load_tauron_gpz(raw / sc["tauron_file"], crs) if sc.get("tauron_file") and \
        (raw / sc["tauron_file"]).exists() else None
    sources = {"osm_pbf": osm["pbf"], "eipa": eipa_rep,
               "tauron": gpz.attrs["source"] if gpz is not None else "brak pliku – screening bez GPZ",
               "gus": "NSP2021_TOT_GRID250m (ATOM GUS, aktualizacja 2026-01-26)",
               "msip_dzielnice": "Dzielnice_SHP.zip (wygenerowano 2025-12-05)",
               "ztp": ztp_date, "bip": "zid=592987, PDF 2025-07-07", "osm_power": power_src,
               "gesut": ("data/raw/energy/energia_kandydaci.csv (ev-krakow collect-energy)" if energy is not None
                         else "brak – uruchom ev-krakow collect-energy"),
               "bdot10k": bdot.attrs["source"] if bdot is not None else "brak data/raw/bdot10k/Krakow_EV.gpkg"}
    return run_core(settings, man, cells, districts, baseline, cand, osm["road_nodes"], osm["road_edges"],
                    power, manual, GESUT_NOTE, sources, gpz=gpz, energy=energy, bdot=bdot)



def run_core(settings: Settings, man: "Manifest", cells: gpd.GeoDataFrame, districts: gpd.GeoDataFrame,
             baseline: gpd.GeoDataFrame, cand: gpd.GeoDataFrame, road_nodes: pd.DataFrame,
             road_edges: pd.DataFrame, power: pd.DataFrame, manual: pd.DataFrame | None,
             gesut_note: str, sources: dict, gpz: pd.DataFrame | None = None,
             energy: pd.DataFrame | None = None, bdot: pd.DataFrame | None = None) -> dict:
    """Etapy 5–8 wspólne dla danych rzeczywistych i wariantu demo."""
    crs = settings["crs"]["work"]
    out_dir = settings.processed_dir
    # ------------------------------------------------------------------ 5. dzielnice
    dj = gpd.sjoin(gpd.GeoDataFrame(cells[["cell_id"]], geometry=gpd.points_from_xy(cells["x"], cells["y"]), crs=crs),
                   districts[["district_id", "geometry"]], how="left", predicate="within")
    dj = dj[~dj.index.duplicated(keep="first")]
    cells["district_id"] = dj["district_id"].to_numpy()
    # komórka graniczna = ma niezerową część powierzchni w >= 2 dzielnicach (styczność się nie liczy)
    ov = gpd.overlay(cells[["cell_id", "geometry"]], districts[["district_id", "geometry"]],
                     how="intersection", keep_geom_type=True)
    ov = ov[ov.geometry.area > 1.0]
    n_border = int((ov.groupby("cell_id")["district_id"].nunique() >= 2).sum())
    frac_in = ov.groupby("cell_id").apply(lambda g: g.geometry.area.sum()) / (cells.set_index("cell_id").geometry.area)
    n_city_edge = int((frac_in.reindex(cells["cell_id"]).fillna(0) < 0.999).sum())
    man.stage(5, "przypisanie do dzielnic", {
        "komorki_bez_dzielnicy": int(cells["district_id"].isna().sum()),
        "komorki_na_granicy_dzielnic": n_border,
        "komorki_czesciowo_poza_miastem": n_city_edge,
        "ludnosc_w_obszarze": float(cells["pop"].sum()),
        "komorki_ukryte_w_obszarze": int(cells["pop_hidden"].sum())},
        notes="Reguła centroidu: komórka przecinająca kilka dzielnic trafia w całości do dzielnicy zawierającej centroid.")

    # ------------------------------------------------------------------ 6. graf i przypięcie
    g = net.build_graph(road_nodes, road_edges, crs, settings["network"]["respect_oneway"])
    ms = settings["network"]["max_snap_m"]
    cs = net.snap_points(g, cells[["x", "y"]].to_numpy(), ms)
    cells = pd.concat([cells.reset_index(drop=True), cs], axis=1)
    bs = net.snap_points(g, baseline[["x", "y"]].to_numpy(), ms)
    baseline = pd.concat([baseline.reset_index(drop=True), bs], axis=1)
    polys = [p if p is not None else gpt for p, gpt in zip(cand["polygon"], cand.geometry)]
    ps = net.snap_polygons(g, polys, ms)
    cand = pd.concat([cand.reset_index(drop=True), ps], axis=1)
    cand["entrance_method"] = np.where(cand["polygon"].notna(),
                                       "węzeł grafu najbliższy obrysowi parkingu (OSM)",
                                       "węzeł grafu najbliższy punktowi parkingu (ZTP)")
    pop_unsnapped = float(cells.loc[~cells["snapped"], "pop"].sum())
    man.stage(6, "przypięcie do grafu", {
        **g.stats,
        "komorki_nieprzypiete": int((~cells["snapped"]).sum()),
        "ludnosc_komorek_nieprzypietych": pop_unsnapped,
        "stacje_nieprzypiete": int((~baseline["snapped"]).sum()),
        "kandydaci_nieprzypieci": int((~cand["snapped"]).sum()),
        "max_snap_m": ms},
        notes="Nieprzypięte obiekty nie mogą być objęte zasięgiem; ich ludność zostaje w mianowniku.")

    # ------------------------------------------------------------------ 7. odległości
    rmax = float(max(settings["coverage"]["thresholds_m"]))
    cell_ok = cells["snapped"].to_numpy() & (cells["pop"].fillna(0).to_numpy() > 0)
    de = net.distance_table(g, cells["snap_node"].to_numpy(), cells["snap_dist_m"].to_numpy(), cell_ok,
                            baseline["snap_node"].to_numpy(), baseline["snap_dist_m"].to_numpy(),
                            baseline["snapped"].to_numpy(), rmax)
    dc = net.distance_table(g, cells["snap_node"].to_numpy(), cells["snap_dist_m"].to_numpy(), cell_ok,
                            cand["snap_node"].to_numpy(), cand["snap_dist_m"].to_numpy(),
                            cand["snapped"].to_numpy(), rmax)
    de.to_parquet(out_dir / "dist_existing.parquet")
    dc.to_parquet(out_dir / "dist_candidates.parquet")
    man.stage(7, "macierz odległości po drogach", {
        "pary_komorka_stacja": len(de), "pary_komorka_kandydat": len(dc), "max_prog_m": rmax,
        f"kandydaci_bez_zadnej_komorki_w_{rmax / 1000:g}km": int(len(cand) - dc["site_idx"].nunique())},
        notes="Zapis rzadki (parquet): tylko pary z odległością <= maks. progu.")

    # ------------------------------------------------------------------ screening
    cards = scr.build_screening(cand, power, manual, settings["screening"]["infra_radius_m"], gesut_note,
                                gpz=gpz, gpz_min_mw=float(settings["screening"].get("gpz_min_mw", 0)),
                                energy=energy, bdot=bdot,
                                sn_window_m=float(settings["screening"].get("energy", {}).get("gesut_window_m", 250)))
    man.data["infrastruktura_energetyczna"] = {
        "osm_obiekty_SN_nN": len(power) if power is not None else 0,
        "gesut_parkingi": int(energy["gesut_odpowiedz"].sum()) if energy is not None else 0,
        "klasa_B_przez_GESUT": int((cards["infrastruktura_typ"] == "przewód SN (GESUT)").sum()),
        "klasa_B_przez_BDOT10k": int(cards["infrastruktura_typ"].str.contains("BDOT10k").sum()),
        "bdot10k_transformator_do_100m": int((cards["bdot_dist_trafo_m"] <= 100).sum()),
        "mediana_dist_SN_m": float(cards["dist_sn_m"].median()) if cards["dist_sn_m"].notna().any() else None}
    if gpz is not None:
        man.data["tauron_gpz"] = {"plik": settings["screening"]["tauron_file"], "gpz": len(gpz),
                                  "kandydaci_GPZ_bez_wolnej_mocy": int(cards["gpz_bez_wolnej_mocy"].sum())}
        # klasy screeningu dla kolejnych lat wg prognozy wolnej mocy GPZ (TAURON 2026–2031)
        sc_cfg = settings["screening"]
        fc = scr.load_gpz_forecast(settings.raw_dir / sc_cfg["tauron_forecast_file"]) \
            if sc_cfg.get("tauron_forecast_file") else None
        if fc is not None:
            per_year = {}
            for y in sc_cfg.get("gpz_years", []):
                cy = scr.build_screening(cand, power, manual, sc_cfg["infra_radius_m"], gesut_note,
                                         gpz=scr.gpz_for_year(gpz, fc, int(y)),
                                         gpz_min_mw=float(sc_cfg.get("gpz_min_mw", 0)), energy=energy, bdot=bdot,
                                         sn_window_m=float(sc_cfg.get("energy", {}).get("gesut_window_m", 250)))
                cards[f"klasa_{y}"] = cy["screening_class"].to_numpy()
                cards[f"gpz_mw_{y}"] = cy["gpz_mw"].to_numpy()
                per_year[str(y)] = cy["screening_class"].value_counts().to_dict()
            man.data["tauron_gpz"]["klasy_wg_roku"] = per_year
        tr = scr.nearest_traffic(settings.raw_dir / sc_cfg["traffic_file"], cand, settings["crs"]["work"]) \
            if sc_cfg.get("traffic_file") else None
        if tr is not None:
            cards = cards.merge(tr, on="parking_id", how="left")
    cand = cand.merge(cards[["parking_id", "screening_class", "confirmed_kw", "dist_sn_m"]],
                      left_on="cand_id", right_on="parking_id", how="left").drop(columns="parking_id")

    # ------------------------------------------------------------------ 8. pokrycie bazowe i QC
    qc = {}
    for R in settings["coverage"]["thresholds_m"]:
        cov = np.zeros(len(cells), dtype=bool)
        cov[de.loc[de["dist_m"] <= R, "cell_idx"].unique()] = True
        cells[f"base_cov_{R}"] = cov
        tot = cells["pop"].sum()
        qc[f"pokrycie_bazowe_{R}m"] = float(cells.loc[cov, "pop"].sum() / tot)
    qc["ludnosc_ogolem"] = float(cells["pop"].sum())
    R0 = settings["coverage"]["default_threshold_m"]
    gain_cells = dc[(dc["dist_m"] <= R0) & ~cells[f"base_cov_{R0}"].to_numpy()[dc["cell_idx"]]]
    qc[f"kandydaci_z_zerowym_przyrostem_{R0}m"] = int(len(cand) - gain_cells["site_idx"].nunique())
    qc[f"rozbudowy_z_zerowym_przyrostem_{R0}m"] = int(sum(
        1 for j in np.flatnonzero(cand["investment_type"].to_numpy() == "rozbudowa")
        if j not in set(gain_cells["site_idx"])))
    man.stage(8, "pokrycie bazowe i kontrola jakości", qc)

    # ------------------------------------------------------------------ zapis
    _save_outputs(settings, cells, districts, baseline, cand, cards)
    man.data["zrodla"] = sources
    man.save(out_dir / "manifest.json")
    return man.data

def _osm_date(pbf_name: str) -> str:
    import re
    m = re.search(r"(\d{6})", pbf_name)
    if m:
        s = m.group(1)
        return f"20{s[:2]}-{s[2:4]}-{s[4:]}"
    return NO_DATA


def _save_outputs(settings, cells, districts, baseline, cand, cards) -> None:
    out = settings.processed_dir
    crs = settings["crs"]["work"]
    cg = gpd.GeoDataFrame(cells, geometry="geometry", crs=crs)
    cg.to_parquet(out / "cells.parquet")
    districts.to_parquet(out / "districts.parquet")
    gpd.GeoDataFrame(baseline, geometry="geometry", crs=crs).to_parquet(out / "stations_existing.parquet")
    c = cand.drop(columns=["polygon"]).copy()
    c["polygon_wkt"] = [p.wkt if p is not None else None for p in cand["polygon"]]
    gpd.GeoDataFrame(c, geometry="geometry", crs=crs).to_parquet(out / "candidates.parquet")
    cards.to_csv(out / "screening_cards.csv", index=False)
