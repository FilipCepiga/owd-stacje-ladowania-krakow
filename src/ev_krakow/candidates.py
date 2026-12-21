"""Katalog parkingów kandydujących i sieć bazowa istniejących stacji.

Reguła doboru kandydatów (jawna, deterministyczna):

1. Wszystkie parkingi P+R z oficjalnej warstwy ZTP (źródło urzędowe).
2. Uzupełnienie parkingami ``amenity=parking`` z OSM położonymi w granicach Krakowa, które:
   * mają dostęp publiczny (``access`` puste / yes / public / permissive),
   * nie dublują parkingów P+R z warstwy ZTP (odległość <= ``dedup_distance_m``); P+R z OSM
     nieobecne w warstwie ZTP pozostają (oznaczone jako "P+R (OSM, poza warstwą ZTP)"),
   * mają ``capacity >= osm_min_capacity`` LUB (brak capacity i powierzchnię >= ``osm_min_area_m2``),
   przejście 1: największy kwalifikujący się parking w każdej dzielnicy;
   przejście 2 – ranking: pojemność szacowana malejąco (znana ``capacity`` albo powierzchnia / 25 m² na
   miejsce – oznaczana jako szacunek), przy remisie parking nazwany przed nienazwanym;
   najwyżej ``osm_max_per_district`` parkingów na dzielnicę (rozproszenie przestrzenne),
   łącznie najwyżej ``osm_max_extra``. Rekord identyfikuje id obiektu OSM.
3. Typ inwestycji: "rozbudowa", jeżeli w promieniu ``dedup_distance_m`` od parkingu istnieje
   udokumentowane urządzenie ładowania (BIP lub OSM/EIPA), inaczej "nowa instalacja".
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd

from .config import NO_DATA
from .io_osm import parse_capacity
from .io_sources import norm_name

PUBLIC_ACCESS = {None, "", "yes", "public", "permissive"}
STATION_OK_ACCESS = {None, "", "yes", "public", "customers", "permissive", "destination"}


def _nearest(xy_a: np.ndarray, xy_b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if len(xy_b) == 0:
        return np.full(len(xy_a), -1), np.full(len(xy_a), np.inf)
    from scipy.spatial import cKDTree
    d, i = cKDTree(xy_b).query(xy_a, k=1)
    return i, d


DC_SOCKETS = ["socket:type2_combo", "socket:chademo", "socket:tesla_supercharger"]


def _dc_flag(g: pd.DataFrame) -> pd.Series:
    """Ładowarka DC = co najmniej jedno gniazdo CCS / CHAdeMO / Tesla SC (OSM) albo moc punktu > 22 kW (EIPA).
    Moc w kW rzadko jest w OSM – flaga opiera się na typie gniazda."""
    out = pd.Series(False, index=g.index)
    for c in DC_SOCKETS:
        if c in g.columns:
            n = pd.to_numeric(g[c], errors="coerce")
            out |= n.fillna(0) > 0
    if "max_power_kw" in g.columns:
        out |= pd.to_numeric(g["max_power_kw"], errors="coerce").fillna(0) > 22
    return out


def build_baseline_stations(osm_charging: gpd.GeoDataFrame, eipa: gpd.GeoDataFrame | None,
                            bip: pd.DataFrame, pr: gpd.GeoDataFrame, area_buffer: gpd.GeoSeries,
                            crs: str, include_bip: bool, match_m: float = 150.0
                            ) -> tuple[gpd.GeoDataFrame, dict]:
    """Zwraca stacje bazowe (jedna lokalizacja = jeden wiersz) w CRS roboczym oraz raport."""
    rep: dict = {}
    if eipa is not None and len(eipa):
        base = eipa.to_crs(crs).copy()
        base["n_stations"] = 1
        base["n_points_known"] = base["n_points"].astype(float)
        base["status"] = np.where(base["n_status_known"] > 0,
                                  base["n_available"].astype(str) + "/" + base["n_status_known"].astype(str)
                                  + " punktów dostępnych operacyjnie", NO_DATA)
        base["name"] = base["pool_name"]
        rep["zrodlo_bazowe"] = "EIPA"
    else:
        g = osm_charging.to_crs(crs).copy()
        rep["osm_charging_w_prostokacie"] = len(g)
        acc = g["access"].where(g["access"].notna(), None)
        car_no = g["motorcar"].fillna("") == "no"
        keep = acc.isin(STATION_OK_ACCESS) | acc.isna()
        rep["osm_charging_odrzucone_dostep"] = int((~keep).sum())
        rep["osm_charging_odrzucone_motorcar_no"] = int((keep & car_no).sum())
        g = g[keep & ~car_no].copy()
        # deduplikacja: węzeł i obszar tej samej stacji (<= 20 m)
        g = g.reset_index(drop=True)
        xy = np.column_stack([g.geometry.x, g.geometry.y])
        drop = set()
        from scipy.spatial import cKDTree
        for a, b in cKDTree(xy).query_pairs(20.0):
            drop.add(max(a, b))
        rep["osm_charging_duplikaty_20m"] = len(drop)
        g = g.drop(index=list(drop)).reset_index(drop=True)
        g["n_stations"] = 1
        g["n_points_known"] = g["capacity"].map(parse_capacity)  # capacity = liczba pojazdów jednocześnie
        g["dc"] = _dc_flag(g)
        g["status"] = NO_DATA
        g["source"] = "OpenStreetMap (amenity=charging_station)"
        g["station_uid"] = "osm_" + g["osm_id"].astype(str)
        base = g
        rep["zrodlo_bazowe"] = "OSM (zastępczo – brak lokalnego wyciągu EIPA)"
    base = base[base.within(area_buffer.unary_union)].copy()
    rep["stacje_w_obszarze_z_buforem"] = len(base)

    if include_bip and len(bip):
        prw = pr.to_crs(crs)
        added = 0
        rows = []
        for r in bip.itertuples():
            m = prw[prw["key"] == r.key]
            if m.empty:
                continue
            pt = m.geometry.iloc[0]
            d = base.distance(pt)
            if len(d) and d.min() <= match_m:
                j = d.idxmin()
                base.loc[j, "bip_match"] = f"P+R {r.parking_name_bip}: {r.liczba_stacji_bip} stacji (BIP)"
                continue
            rows.append({"geometry": pt, "name": f"P+R {r.parking_name_bip} (BIP)", "dc": False,
                         "n_stations": int(r.liczba_stacji_bip),
                         "n_points_known": float(r.punkty_wnioskowane) if not np.isnan(r.punkty_wnioskowane) else np.nan,
                         "status": "brak danych (dokument zamówienia 2025-07; do zestawienia z EIPA)",
                         "source": "BIP Kraków zid=592987 (OPZ)",
                         "station_uid": f"bip_{norm_name(r.parking_name_bip).replace(' ', '_')}"})
            added += 1
        if rows:
            base = pd.concat([base, gpd.GeoDataFrame(rows, geometry="geometry", crs=crs)], ignore_index=True)
        rep["bip_dodane_jako_osobne_lokalizacje"] = added
        rep["bip_dopasowane_do_istniejacych"] = int(base.get("bip_match", pd.Series(dtype=str)).notna().sum())
    base = base.reset_index(drop=True)
    base["x"] = base.geometry.x
    base["y"] = base.geometry.y
    if "dc" not in base.columns:
        base["dc"] = _dc_flag(base)
    base["dc"] = base["dc"].fillna(False).astype(bool)
    rep["stacje_DC_w_obszarze"] = int(base["dc"].sum())
    cols = ["station_uid", "name", "source", "n_stations", "n_points_known", "status", "dc", "x", "y", "geometry"]
    for c in ["operator", "capacity", "access", "bip_match"]:
        if c in base.columns:
            cols.append(c)
    return base[cols], rep


def build_candidates(pr: gpd.GeoDataFrame, osm_parking: gpd.GeoDataFrame, bip: pd.DataFrame,
                     baseline: gpd.GeoDataFrame, city: gpd.GeoDataFrame, districts: gpd.GeoDataFrame,
                     crs: str, cfg: dict, osm_date: str, ztp_date: str) -> tuple[gpd.GeoDataFrame, dict]:
    rep: dict = {}
    city_u = city.to_crs(crs).unary_union
    prw = pr.to_crs(crs).copy()
    rows = []
    for r in prw.itertuples():
        b = bip[bip["key"] == r.key]
        rows.append({
            "cand_id": "PR_" + r.key.upper().replace(" ", "_"),
            "name": r.name, "kind": "P+R (ZTP)", "geometry": r.geometry, "polygon": None,
            "capacity": float(r.capacity) if r.capacity is not None else np.nan,
            "capacity_source": "ZTP", "ev_spaces_ztp": r.ev_spaces_ztp,
            "source": r.source, "source_url": r.source_url, "source_date": ztp_date,
            "verification": "urzędowe (ZTP: lokalizacja, pojemność)",
            "bip_stations": int(b["liczba_stacji_bip"].iloc[0]) if len(b) else 0,
            "bip_points_inferred": float(b["punkty_wnioskowane"].iloc[0]) if len(b) else np.nan,
            "bip_model": b["model_stacji_bip"].iloc[0] if len(b) else NO_DATA,
            "selection": "warstwa P+R ZTP (wszystkie)",
        })
    rep["kandydaci_PR"] = len(rows)

    # ---------------------------------------------------------------- OSM
    op = osm_parking.to_crs(crs).copy()
    rep["osm_parkingi_w_prostokacie"] = len(op)
    op["area_m2"] = op.geometry.area
    op["cap"] = op["capacity"].map(parse_capacity)
    op["rep_pt"] = op.geometry.representative_point()
    in_city = op["rep_pt"].within(city_u)
    acc_ok = op["access"].isin(PUBLIC_ACCESS) | op["access"].isna()
    named = op["name"].notna() | op["operator"].notna()
    size_ok = (op["cap"] >= cfg["osm_min_capacity"]) | (op["cap"].isna() & (op["area_m2"] >= cfg["osm_min_area_m2"]))
    not_pr = ~(op["park_ride"].fillna("no").isin(["yes", "bus", "tram", "train"]))
    rep["osm_parkingi_w_Krakowie"] = int(in_city.sum())
    rep["osm_po_filtrze_dostepu"] = int((in_city & acc_ok).sum())
    rep["osm_po_filtrze_wielkosci"] = int((in_city & acc_ok & size_ok).sum())
    rep["osm_po_filtrze_wielkosci_nazwane"] = int((in_city & acc_ok & size_ok & named).sum())
    sel = op[in_city & acc_ok & size_ok].copy()
    sel["named"] = named.loc[sel.index]
    # deduplikacja względem P+R (OSM często ma te same P+R) i między sobą
    pr_xy = np.array([[g.x, g.y] for g in prw.geometry])
    _, dpr = _nearest(np.column_stack([sel["rep_pt"].x, sel["rep_pt"].y]), pr_xy)
    rep["osm_odrzucone_jako_duplikat_PR"] = int((dpr <= cfg["dedup_distance_m"]).sum())
    sel = sel[dpr > cfg["dedup_distance_m"]]
    sel["is_pr_osm"] = ~not_pr.loc[sel.index]
    sel["cap_est"] = sel["cap"].fillna(sel["area_m2"] / 25.0)
    sel = sel.sort_values(["cap_est", "named", "osm_id"], ascending=[False, False, True])
    dj = gpd.sjoin(gpd.GeoDataFrame(sel[["rep_pt"]], geometry="rep_pt", crs=crs),
                   districts.to_crs(crs)[["district_id", "district", "geometry"]], how="left", predicate="within")
    sel["district_id"] = dj["district_id"].groupby(level=0).first()
    sel["district"] = dj["district"].groupby(level=0).first()
    chosen, per_d, kept_xy, chosen_ids = [], {}, [], set()

    def take(r) -> bool:
        p = r.rep_pt
        if r.osm_id in chosen_ids:
            return False
        if kept_xy and np.min(np.hypot(*(np.array(kept_xy) - [p.x, p.y]).T)) <= cfg["dedup_distance_m"]:
            return False
        per_d[r.district_id] = per_d.get(r.district_id, 0) + 1
        kept_xy.append([p.x, p.y])
        chosen.append(r)
        chosen_ids.add(r.osm_id)
        return True

    # przejście 1: największy kwalifikujący się parking w każdej dzielnicy (pokrycie przestrzenne)
    for _, grp in sel.groupby("district_id", sort=True):
        for r in grp.itertuples():
            if take(r):
                break
    rep["osm_wybrane_przejscie1_po_dzielnicach"] = len(chosen)
    # przejście 2: uzupełnienie według rankingu
    for r in sel.itertuples():
        if len(chosen) >= cfg["osm_max_extra"]:
            break
        if per_d.get(r.district_id, 0) >= cfg.get("osm_max_per_district", 2):
            continue
        take(r)
    n_rank = len(chosen)
    # przejście 3: lista dodatkowych dużych parkingów (np. z bazy Krakow_EV_plus) – z pominięciem limitów liczby
    # na dzielnicę i łącznie, ale z tymi samymi filtrami (miasto, dostęp, wielkość) i deduplikacją
    extra = [str(x) for x in cfg.get("extra_osm_ids", [])]
    by_id = {r.osm_id: r for r in sel.itertuples()}
    rep["osm_dodatkowe_z_listy"], rep["osm_dodatkowe_odrzucone"] = 0, {}
    for oid in extra:
        if oid in chosen_ids:
            rep["osm_dodatkowe_odrzucone"][oid] = "już wybrany"
        elif oid not in by_id:
            rep["osm_dodatkowe_odrzucone"][oid] = "nie spełnia filtrów (miasto/dostęp/wielkość) albo duplikat P+R"
        elif take(by_id[oid]):
            rep["osm_dodatkowe_z_listy"] += 1
        else:
            rep["osm_dodatkowe_odrzucone"][oid] = f"w promieniu {cfg['dedup_distance_m']} m od innego kandydata"
    rep["osm_wybrane"] = len(chosen)
    for k, r in enumerate(chosen):
        selection = ("ranking OSM (wielkość, limit na dzielnicę)" if k < n_rank
                     else "lista dodatkowa: Krakow_EV_plus filtr_583, ≥ 80 miejsc lub ≥ 2500 m²")
        if isinstance(r.name, str):
            nm = r.name
        elif isinstance(r.operator, str):
            nm = f"Parking ({r.operator})"
        else:
            nm = f"Parking {r.district} (OSM {r.osm_id}, bez nazwy)"
        rows.append({
            "cand_id": "OSM_" + str(r.osm_id), "name": nm, "kind": ("P+R (OSM, poza warstwą ZTP)" if r.is_pr_osm else f"parking publiczny (OSM, {r.parking or 'surface'})"),
            "geometry": r.rep_pt, "polygon": r.geometry if r.geometry.geom_type != "Point" else None,
            "capacity": r.cap if not np.isnan(r.cap) else round(r.cap_est),
            "capacity_source": "OSM" if not np.isnan(r.cap) else "szacunek z powierzchni (25 m²/miejsce)",
            "ev_spaces_ztp": np.nan,
            "source": f"OpenStreetMap {r.osm_id}", "source_url": f"https://www.openstreetmap.org/{ {'w': 'way', 'r': 'relation', 'n': 'node'}[r.osm_id[0]] }/{r.osm_id[1:]}",
            "source_date": osm_date,
            "verification": "techniczna (OSM: dostęp publiczny, wielkość, położenie w Krakowie, przypięcie do grafu); bez potwierdzenia zarządcy",
            "bip_stations": 0, "bip_points_inferred": np.nan, "bip_model": NO_DATA,
            "selection": selection,
        })
    cand = gpd.GeoDataFrame(rows, geometry="geometry", crs=crs)
    cand["x"] = cand.geometry.x
    cand["y"] = cand.geometry.y
    dj = gpd.sjoin(cand[["geometry"]], districts.to_crs(crs)[["district_id", "district", "geometry"]],
                   how="left", predicate="within")
    cand["district_id"] = dj["district_id"].groupby(level=0).first()
    cand["district"] = dj["district"].groupby(level=0).first()

    # ---------------------------------------------------------------- typ inwestycji
    bxy = np.column_stack([baseline["x"], baseline["y"]]) if len(baseline) else np.empty((0, 2))
    idx, d = _nearest(np.column_stack([cand["x"], cand["y"]]), bxy)
    near = d <= cfg["dedup_distance_m"]
    inv, dev, devsrc, near_uid = [], [], [], []
    for k, r in enumerate(cand.itertuples()):
        if r.bip_stations > 0:
            inv.append("rozbudowa")
            pts = "" if np.isnan(r.bip_points_inferred) else f", ok. {int(r.bip_points_inferred)} pkt (wniosek z modelu)"
            dev.append(f"{r.bip_stations} stacje/a {r.bip_model}{pts}")
            devsrc.append("BIP Kraków zid=592987 (OPZ, 2025-07)")
            near_uid.append(baseline.iloc[idx[k]]["station_uid"] if near[k] else NO_DATA)
        elif near[k]:
            b = baseline.iloc[idx[k]]
            inv.append("rozbudowa")
            npk = b["n_points_known"]
            dev.append(f"stacja {b['name'] if isinstance(b['name'], str) else ''} w odl. {d[k]:.0f} m"
                       + ("" if pd.isna(npk) else f", {int(npk)} pkt"))
            devsrc.append(str(b["source"]))
            near_uid.append(b["station_uid"])
        else:
            inv.append("nowa instalacja")
            dev.append(NO_DATA if r.kind.startswith("parking") else "brak w BIP i OSM")
            devsrc.append(NO_DATA)
            near_uid.append(NO_DATA)
    cand["investment_type"] = inv
    cand["existing_devices"] = dev
    cand["existing_devices_source"] = devsrc
    cand["baseline_station_nearby"] = near_uid
    rep["kandydaci_razem"] = len(cand)
    rep["kandydaci_rozbudowa"] = int((cand["investment_type"] == "rozbudowa").sum())
    return cand, rep
