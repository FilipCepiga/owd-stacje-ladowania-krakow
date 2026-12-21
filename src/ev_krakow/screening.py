"""Screening elektroenergetyczny parkingów (karty parkingów) i skala nakładu.

Klasy informacji przyłączeniowej:

* **A** – potwierdzony limit dodatkowej mocy [kW] (np. z warunków przyłączenia / oświadczenia
  OSD). Twarde ograniczenie modelu: wariant o mocy > limitu jest niedopuszczalny.
* **B** – udokumentowana obecność infrastruktury w otoczeniu (istniejące przyłącze ładowarek wg
  BIP/EIPA, obiekt ``power=substation|transformer`` w OSM, przewód SN w GESUT – Geoportal/KIUT, transformator lub linia SN w BDOT10k) ORAZ – gdy
  dostępne są dane TAURON – wolna moc SN w najbliższym GPZ > 0. To wskaźnik zakresu robót, NIE dostępna moc.

Dodatkowo każda karta dostaje ``dist_sn_m`` – odległość parkingu od najbliższej udokumentowanej infrastruktury SN
(przewód SN w GESUT, stacja SN/nN w OSM, transformator lub linia SN w BDOT10k), obciętą do okna zapytania GESUT. Służy jako kryterium g4 metod
grupowych (ELECTRE III, RSM) – mniejsza odległość = krótsze przyłącze, nie większa moc.
* **C** – brak danych przyłączeniowych albo najbliższy GPZ bez wolnej mocy wg operatora. Niepewność
  obsługiwana scenariuszem (nakład, limit liczby lokalizacji C, wykluczenie). Brak danych NIE oznacza
  zerowej mocy.

Dostępna moc na parkingu nigdy nie jest wyznaczana z odległości do kabla, transformatora ani z mocy GPZ:
moc GPZ (MW, poziom 110 kV/SN) jest tylko filtrem „czy operator deklaruje jakąkolwiek wolną moc w tym węźle”.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import NO_DATA

CARD_COLUMNS = [
    "parking_id", "parking_name", "typ_inwestycji", "zrodlo_informacji", "data_informacji",
    "istniejace_urzadzenia", "zrodlo_urzadzen",
    "infrastruktura_typ", "infrastruktura_zrodlo", "infrastruktura_odleglosc_m",
    "gpz_nazwa", "gpz_odleglosc_m", "gpz_wolna_moc_sn_mw", "gpz_zrodlo",
    "potwierdzona_dodatkowa_moc_kw", "status_weryfikacji", "zalozenia", "uwagi",
]

TEMPLATE_ROW = {
    "parking_id": "np. PR_KURDWANOW",
    "parking_name": "nazwa parkingu",
    "typ_inwestycji": "nowa instalacja | rozbudowa",
    "zrodlo_informacji": "URL lub opis dokumentu",
    "data_informacji": "RRRR-MM-DD",
    "istniejace_urzadzenia": "np. 2 stacje (BIP) / " + NO_DATA,
    "zrodlo_urzadzen": "BIP / EIPA / obserwacja",
    "infrastruktura_typ": "np. stacja transformatorowa SN/nN; linia kablowa nN (GESUT) / " + NO_DATA,
    "infrastruktura_zrodlo": "GESUT WMS (QGIS) / OSM / dokumentacja",
    "infrastruktura_odleglosc_m": "liczba lub " + NO_DATA,
    "gpz_nazwa": "najbliższy GPZ wg mapy TAURON (automatycznie)",
    "gpz_odleglosc_m": "automatycznie",
    "gpz_wolna_moc_sn_mw": "automatycznie (MW, poziom GPZ – nie moc na parkingu)",
    "gpz_zrodlo": "automatycznie",
    "potwierdzona_dodatkowa_moc_kw": "liczba TYLKO z dokumentu OSD, inaczej " + NO_DATA,
    "status_weryfikacji": "niezweryfikowany | częściowo | potwierdzony",
    "zalozenia": "",
    "uwagi": "",
}


def write_template(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([TEMPLATE_ROW], columns=CARD_COLUMNS).to_csv(path, index=False)
    return path


def _num(v) -> float:
    """Wartość liczbowa albo NaN. Tekst 'brak danych'/pusty -> NaN (nie 0)."""
    if v is None:
        return np.nan
    if isinstance(v, (int, float, np.integer, np.floating)):
        return float(v)
    s = str(v).strip().replace(",", ".")
    if s == "" or s.lower() in (NO_DATA, "nan", "none", "brak", "n/d"):
        return np.nan
    try:
        return float(s)
    except ValueError:
        return np.nan


def load_cards(path: Path) -> pd.DataFrame:
    """Import kart sprawdzonych ręcznie. Wartości puste zamieniane na 'brak danych'."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in ["parking_id"] if c not in df.columns]
    if missing:
        raise ValueError(f"Karta parkingów: brak kolumn {missing}")
    for c in CARD_COLUMNS:
        if c not in df.columns:
            df[c] = NO_DATA
        df[c] = df[c].replace("", NO_DATA)
    df["potwierdzona_dodatkowa_moc_kw_num"] = df["potwierdzona_dodatkowa_moc_kw"].map(_num)
    df["infrastruktura_odleglosc_m_num"] = df["infrastruktura_odleglosc_m"].map(_num)
    neg = df["potwierdzona_dodatkowa_moc_kw_num"] < 0
    if neg.any():
        raise ValueError(f"Ujemna potwierdzona moc w kartach: {df.loc[neg, 'parking_id'].tolist()}")
    return df[CARD_COLUMNS + ["potwierdzona_dodatkowa_moc_kw_num", "infrastruktura_odleglosc_m_num"]]


def classify(confirmed_kw: float, infra_documented: bool) -> str:
    if confirmed_kw is not None and not (isinstance(confirmed_kw, float) and np.isnan(confirmed_kw)):
        return "A"
    if infra_documented:
        return "B"
    return "C"


def load_tauron_gpz(path: Path, crs: str) -> pd.DataFrame:
    """GPZ z mapy dostępnych mocy TAURON (wyszukiwarka, warstwa „Odbiorcy”) w CRS roboczym."""
    import json

    from pyproj import Transformer
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    g = pd.DataFrame([{"gpz_id": m["gpz_id"], "gpz_code": m.get("gpz_code"), "name": m["name"],
                       "group": m.get("group_name"), "mw": float(m["value_mw"]),
                       "lat": m["location"]["lat"], "lng": m["location"]["lng"]} for m in d["matches"]])
    t = Transformer.from_crs(4326, crs, always_xy=True)
    g["x"], g["y"] = t.transform(g["lng"].to_numpy(), g["lat"].to_numpy())
    g.attrs["source"] = (f"TAURON Dystrybucja – mapa dostępnych mocy (warstwa Odbiorcy, rok "
                         f"{d['query']['criteria']['year_from']}), pobrano {d['retrieved_utc'][:10]}")
    return g


def load_gpz_forecast(path: Path) -> pd.DataFrame | None:
    """Prognoza wolnej mocy SN dla odbiorców w GPZ Krakowa na lata 2026–2031 (portal TAURON, osobne zapytania
    na każdy rok; plik ``gpz.csv`` z paczki Krakow_EV_plus). Kolumny: gpz_id, MW_<rok>. Puste = brak wyniku."""
    if not Path(path).exists():
        return None
    f = pd.read_csv(path, encoding="utf-8-sig")
    f["gpz_id"] = f["gpz_id"].astype(int)
    return f


def gpz_for_year(gpz: pd.DataFrame, forecast: pd.DataFrame | None, year: int) -> pd.DataFrame:
    """GPZ z mocą na wybrany rok. GPZ spoza prognozy (poza granicą miasta, np. Korabniki) zachowują wartość
    z mapy na rok bazowy – oznaczone w ``mw_zrodlo``. Brak wartości w prognozie (Łęg 2026) -> wartość bazowa."""
    g = gpz.copy()
    g["mw_zrodlo"] = "mapa (rok bazowy)"
    col = f"MW_{year}"
    if forecast is None or col not in forecast.columns:
        return g
    fc = forecast.set_index("gpz_id")[col].dropna()
    ids = g["gpz_id"].astype(int)
    hit = ids.isin(fc.index)
    g.loc[hit, "mw"] = ids[hit].map(fc).astype(float).to_numpy()
    g.loc[hit, "mw_zrodlo"] = f"prognoza TAURON {year}"
    g.attrs = {**gpz.attrs, "source": f"{gpz.attrs.get('source', 'TAURON')}; moc na rok {year} (prognoza operatora)"}
    return g


def nearest_traffic(path: Path, candidates: pd.DataFrame, crs: str) -> pd.DataFrame | None:
    """Najbliższy punkt pomiaru ruchu (Strategiczna mapa hałasu Krakowa 2022, pomiary 2021) – informacja na karcie,
    NIE kryterium: punkty są rzadkie (mediana odległości od kandydata > 500 m) i mogą leżeć na innej drodze."""
    if not Path(path).exists():
        return None
    from pyproj import Transformer
    r = pd.read_csv(path, encoding="utf-8-sig")
    rx, ry = Transformer.from_crs(4326, crs, always_xy=True).transform(r["lon"].to_numpy(), r["lat"].to_numpy())
    d = np.hypot(candidates["x"].to_numpy()[:, None] - rx[None], candidates["y"].to_numpy()[:, None] - ry[None])
    k = d.argmin(axis=1)
    return pd.DataFrame({"parking_id": candidates["cand_id"].to_numpy(), "ruch_punkt": r["punkt"].to_numpy()[k],
                         "ruch_ulica": r["ulica"].to_numpy()[k], "ruch_poj_24h": r["poj_24h"].to_numpy()[k],
                         "ruch_odl_m": np.round(d.min(axis=1), 0)})


def build_screening(candidates: pd.DataFrame, power_osm: pd.DataFrame | None,
                    manual_cards: pd.DataFrame | None, radius_m: float,
                    gesut_note: str, gpz: pd.DataFrame | None = None,
                    gpz_min_mw: float = 0.0, energy: pd.DataFrame | None = None,
                    sn_window_m: float = 250.0, bdot: pd.DataFrame | None = None) -> pd.DataFrame:
    """Karty dla wszystkich kandydatów: automatyczne pola ze źródeł + nadpisanie kartami ręcznymi.

    ``candidates`` musi mieć kolumny: cand_id, name, x, y, investment_type, existing_devices,
    existing_devices_source. ``power_osm`` – obiekty power w CRS roboczym (kolumny x, y, power).
    ``energy`` – wskaźniki GESUT na parking z ``io_energy`` (kolumny cand_id, gesut_*), opcjonalnie.
    ``bdot`` – odległości od transformatora i linii SN wg BDOT10k (``io_energy.bdot_indicators``), opcjonalnie.
    """
    en = energy.set_index("cand_id") if energy is not None and len(energy) else None
    bd = bdot.set_index("cand_id") if bdot is not None and len(bdot) else None
    rows = []
    for c in candidates.itertuples():
        infra_type, infra_src, infra_d = NO_DATA, NO_DATA, np.nan
        documented = False
        if c.investment_type == "rozbudowa":
            documented = True
            infra_type = "istniejące przyłącze stacji ładowania"
            infra_src = c.existing_devices_source
            infra_d = 0.0
        elif power_osm is not None and len(power_osm):
            d = np.hypot(power_osm["x"].to_numpy() - c.x, power_osm["y"].to_numpy() - c.y)
            k = int(np.argmin(d))
            if d[k] <= radius_m:
                documented = True
                kind = power_osm.iloc[k]["power"]
                infra_type = {"transformer": "transformator (OSM)",
                              "substation": "stacja transformatorowa SN/nN (OSM)"}.get(kind, str(kind))
                infra_src = f"OpenStreetMap {power_osm.iloc[k]['osm_id']} (dane wolontariuszy)"
                infra_d = round(float(d[k]), 0)
        d_osm = np.nan
        if power_osm is not None and len(power_osm):
            d_osm = float(np.min(np.hypot(power_osm["x"].to_numpy() - c.x, power_osm["y"].to_numpy() - c.y)))
        g = en.loc[c.cand_id] if en is not None and c.cand_id in en.index else None
        d_sn_gesut = np.nan
        if g is not None and bool(g["gesut_odpowiedz"]):
            d_sn_gesut = float(g["gesut_dist_SN_m"]) if pd.notna(g["gesut_dist_SN_m"]) else sn_window_m
            if not documented and d_sn_gesut <= radius_m:
                documented = True
                infra_type = "przewód SN (GESUT)"
                infra_src = "GESUT – Geoportal KIUT / MSIP Kraków (GetFeatureInfo)"
                infra_d = round(d_sn_gesut, 0)
        b = bd.loc[c.cand_id] if bd is not None and c.cand_id in bd.index else None
        d_bt = float(b["bdot_d_trafo_m"]) if b is not None and pd.notna(b["bdot_d_trafo_m"]) else np.nan
        d_bl = float(b["bdot_d_SN_m"]) if b is not None and pd.notna(b["bdot_d_SN_m"]) else np.nan
        if not documented and not np.isnan(d_bt) and d_bt <= radius_m:
            documented = True
            infra_type, infra_d = "transformator (BDOT10k)", round(d_bt, 0)
            infra_src = f"BDOT10k OT_BUIT_P {b['bdot_id_trafo']} (GUGiK, Geoportal)"
        elif not documented and not np.isnan(d_bl) and d_bl <= radius_m:
            documented = True
            infra_type, infra_d = "linia napowietrzna SN (BDOT10k)", round(d_bl, 0)
            infra_src = f"BDOT10k OT_SULN_L {b['bdot_id_SN']} (GUGiK, Geoportal)"
        cand_d = [v for v in (d_osm, d_sn_gesut, d_bt, d_bl) if not np.isnan(v)]
        d_sn = min(cand_d) if cand_d else np.nan
        g_name, g_d, g_mw, g_src = NO_DATA, NO_DATA, np.nan, NO_DATA
        if gpz is not None and len(gpz):
            dg = np.hypot(gpz["x"].to_numpy() - c.x, gpz["y"].to_numpy() - c.y)
            k = int(np.argmin(dg))
            g_name = f"{gpz.iloc[k]['name']} ({gpz.iloc[k]['gpz_code']})"
            g_d, g_mw, g_src = f"{dg[k]:.0f}", float(gpz.iloc[k]["mw"]), gpz.attrs.get("source", "TAURON")
        rows.append({
            "parking_id": c.cand_id, "parking_name": c.name, "typ_inwestycji": c.investment_type,
            "gpz_nazwa": g_name, "gpz_odleglosc_m": g_d,
            "gpz_wolna_moc_sn_mw": NO_DATA if np.isnan(g_mw) else f"{g_mw:g}", "gpz_zrodlo": g_src,
            "gpz_mw": g_mw,
            "zrodlo_informacji": c.source, "data_informacji": c.source_date,
            "istniejace_urzadzenia": c.existing_devices, "zrodlo_urzadzen": c.existing_devices_source,
            "infrastruktura_typ": infra_type, "infrastruktura_zrodlo": infra_src,
            "infrastruktura_odleglosc_m": NO_DATA if np.isnan(infra_d) else f"{infra_d:.0f}",
            "potwierdzona_dodatkowa_moc_kw": NO_DATA,
            "status_weryfikacji": "automatyczny (źródła dokumentowe/OSM)",
            "zalozenia": "Brak danych przyłączeniowych nie oznacza zerowej mocy.",
            "uwagi": gesut_note,
            "gesut_przewody_SN": int(g["gesut_przewody_SN"]) if g is not None else np.nan,
            "gesut_przewody_nN": int(g["gesut_przewody_nN"]) if g is not None else np.nan,
            "gesut_szafy": int(g["gesut_szafy"]) if g is not None else np.nan,
            "gesut_dist_SN_m": d_sn_gesut,
            "bdot_dist_trafo_m": d_bt, "bdot_dist_SN_m": d_bl,
            "dist_sn_m": np.nan if np.isnan(d_sn) else round(min(float(d_sn), sn_window_m), 1),
            "infra_documented": documented,
            "card_origin": "automatyczna",
        })
    cards = pd.DataFrame(rows)
    if manual_cards is not None and len(manual_cards):
        m = manual_cards.set_index("parking_id")
        for i, r in cards.iterrows():
            if r["parking_id"] not in m.index:
                continue
            mr = m.loc[r["parking_id"]]
            for col in CARD_COLUMNS[1:]:
                val = mr[col]
                if val != NO_DATA:
                    cards.at[i, col] = val
            if mr["infrastruktura_typ"] != NO_DATA:
                cards.at[i, "infra_documented"] = True
            cards.at[i, "card_origin"] = "ręczna (data/raw/manual)"
    cards["confirmed_kw"] = cards["potwierdzona_dodatkowa_moc_kw"].map(_num)
    gpz_ok = ~(cards["gpz_mw"].notna() & (cards["gpz_mw"] <= gpz_min_mw))   # brak danych GPZ != brak mocy
    cards["gpz_bez_wolnej_mocy"] = ~gpz_ok
    cards["screening_class"] = [classify(k, d and ok) for k, d, ok in
                                zip(cards["confirmed_kw"], cards["infra_documented"], gpz_ok)]
    cards["ocena_oparta_na"] = cards["screening_class"].map({
        "A": "dane (potwierdzony limit mocy)",
        "B": "dane (udokumentowana infrastruktura, wolna moc w GPZ) – zakres robót nieznany",
        "C": "scenariusz (brak danych przyłączeniowych)"})
    cards.loc[cards["gpz_bez_wolnej_mocy"] & (cards["screening_class"] == "C"), "ocena_oparta_na"] = \
        "dane TAURON: najbliższy GPZ bez wolnej mocy SN – przyłączenie DC wymaga rozbudowy sieci"
    return cards


def effort_points(variant: dict, investment_type: str, screening_class: str,
                  scenario: dict, effort_cfg: dict) -> int:
    """Nakład w punktach = instalacja wariantu (+ rabat za rozbudowę) (+ składnik przyłączeniowy).

    Składnik przyłączeniowy dodawany tylko w scenariuszach ``use_connection_effort``.
    """
    pts = int(variant["effort_points"])
    if investment_type == "rozbudowa":
        pts += int(effort_cfg.get("extension_discount", 0))
    if scenario.get("use_connection_effort"):
        pts += int(effort_cfg["connection_by_class"][screening_class])
    return max(pts, 1)


def variant_allowed(variant: dict, confirmed_kw: float) -> bool:
    """Twardy limit: tylko gdy moc potwierdzona (klasa A). NaN (brak danych) nie blokuje."""
    if confirmed_kw is None or (isinstance(confirmed_kw, float) and np.isnan(confirmed_kw)):
        return True
    return float(variant["power_kw"]) <= float(confirmed_kw)
