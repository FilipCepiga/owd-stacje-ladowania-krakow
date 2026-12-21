"""Zbieranie danych o infrastrukturze energetycznej Krakowa (CLI: ``ev-krakow collect-energy``).

Dwa publiczne źródła, bez logowania, pobierane automatycznie i zapisywane w ``data/raw/energy/``:

1. **OpenStreetMap – Overpass API** (https://overpass-api.de): obiekty ``power=*`` w granicach Krakowa
   z buforem (stacje SN/nN i GPZ, transformatory, linie WN/SN, kable, elektrownie). Jedno zapytanie.
   Licencja ODbL, dane wolontariuszy – kompletność nieznana.
2. **GESUT – Geoportal / Krajowa Integracja Uzbrojenia Terenu (KIUT, GUGiK)**; dla Krakowa KIUT przekierowuje do
   usługi miejskiej MSIP (``geodezja.eco.um.krakow.pl/cgi-bin/krakow-gesut``). Usługa WMS nie renderuje obrazów
   dla zapytań zewnętrznych, ale odpowiada na ``GetFeatureInfo``. Parametr MapServera ``RADIUS=bbox`` zwraca
   wszystkie obiekty w oknie zapytania: jedno zapytanie (< 1 s) daje inwentarz sieci elektroenergetycznej
   w kwadracie ±``radius`` m wokół parkingu (przewody z etykietą napięcia eN/eS/eW, szafy, stacje ładowania).
   Geometria: tylko prostokąt otaczający obiektu (GML ``boundedBy``) – odległości liczone do prostokąta, więc
   są oszacowaniem z dołu (dla krótkich odcinków przewodów różnica jest mała).

Interpretacja (zgodnie z zasadami projektu): obecność przewodu SN w pobliżu parkingu oznacza krótszy zakres robót
przyłączeniowych, NIE dostępną moc. Moc dla stacji DC rozstrzygają warunki przyłączenia operatora (TAURON).
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

UA = "ev-krakow-dss/0.1 (projekt akademicki AGH; zapytania pojedyncze)"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
KIUT_URL = "https://integracja.gugik.gov.pl/cgi-bin/KrajowaIntegracjaUzbrojeniaTerenu"
GESUT_KRAKOW_URL = "https://geodezja.eco.um.krakow.pl/cgi-bin/krakow-gesut"
GESUT_LAYERS = ["siec_elektroenergetyczna_l", "siec_elektroenergetyczna_p", "siec_elektroenergetyczna_s"]

OVERPASS_QUERY = """[out:json][timeout:180][bbox:{bbox}];
(
  nwr["power"~"^(substation|transformer|plant|switchgear)$"];
  way["power"~"^(line|minor_line|cable)$"];
);
out center tags;"""


# --------------------------------------------------------------------------- HTTP
def _get(session: requests.Session, url: str, *, params=None, data=None, timeout=120, tries=4) -> requests.Response:
    for attempt in range(tries):
        try:
            r = (session.post(url, data=data, headers={"User-Agent": UA}, timeout=timeout) if data is not None
                 else session.get(url, params=params, headers={"User-Agent": UA}, timeout=timeout))
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            if attempt == tries - 1:
                raise
            time.sleep(10 * (attempt + 1))
            continue
        if r.status_code in (429, 502, 503, 504) and attempt < tries - 1:
            time.sleep(float(r.headers.get("Retry-After") or 15 * (attempt + 1)))
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"nie udało się pobrać {url}")


# --------------------------------------------------------------------------- OSM / Overpass
def fetch_overpass(bbox_wgs84: tuple[float, float, float, float], session: requests.Session | None = None) -> dict:
    """bbox_wgs84 = (min_lon, min_lat, max_lon, max_lat) – granica Krakowa z buforem."""
    s = session or requests.Session()
    w, so, e, n = bbox_wgs84
    q = OVERPASS_QUERY.format(bbox=f"{so:.5f},{w:.5f},{n:.5f},{e:.5f}")
    r = _get(s, OVERPASS_URL, data={"data": q}, timeout=180)
    d = r.json()
    return {"query": q, "url": OVERPASS_URL, "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "osm_base": d.get("osm3s", {}).get("timestamp_osm_base"), "elements": d.get("elements", [])}


def overpass_to_frame(raw: dict) -> pd.DataFrame:
    """Elementy Overpass -> tabela punktów (dla dróg/relacji: środek ``center``) w WGS84."""
    rows = []
    for e in raw["elements"]:
        lat, lon = (e.get("lat"), e.get("lon")) if e["type"] == "node" else \
            (e.get("center", {}).get("lat"), e.get("center", {}).get("lon"))
        if lat is None:
            continue
        t = e.get("tags", {})
        rows.append({"osm_id": f"{e['type'][0]}{e['id']}", "power": t.get("power"), "substation": t.get("substation"),
                     "voltage": t.get("voltage"), "operator": t.get("operator"), "name": t.get("name"),
                     "ref": t.get("ref"), "lat": lat, "lon": lon})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- GESUT (Geoportal / MSIP)
_FEAT = re.compile(r"<(siec_elektroenergetyczna_[lps])_feature>(.*?)</\1_feature>", re.S)


def _tag(block: str, name: str) -> str:
    m = re.search(rf"<{name}>([^<]*)</{name}>", block)
    return m.group(1).strip() if m else ""


def voltage_level(label: str) -> str:
    """Etykieta GESUT przewodu elektroenergetycznego -> poziom napięcia (eN = nN, eS = SN, eW = WN)."""
    lab = label.replace("proj.", "").strip()
    if lab.startswith("eW"):
        return "WN"
    if lab.startswith("eS"):
        return "SN"
    if lab.startswith("eN"):
        return "nN"
    return "nieokreślone"


def parse_gesut_gml(xml: str) -> list[dict]:
    out = []
    for layer, b in _FEAT.findall(xml):
        c = _tag(b, "gml:coordinates").replace(" ", ",").split(",")
        if len(c) != 4:
            continue
        x0, y0, x1, y1 = map(float, c)
        lab = _tag(b, "etykieta")
        out.append({"warstwa": layer, "kod": _tag(b, "kod_obiektu"), "obiekt": _tag(b, "nazwa_obiektu"),
                    "etykieta": lab, "napiecie": voltage_level(lab) if _tag(b, "kod_obiektu") == "SUEP" else "",
                    "status": _tag(b, "status"), "projektowany": lab.startswith("proj."),
                    "id_iip": _tag(b, "id_iip"), "xmin": x0, "ymin": y0, "xmax": x1, "ymax": y1})
    return out


def fetch_gesut_box(x: float, y: float, radius_m: float, session: requests.Session | None = None,
                    url: str = GESUT_KRAKOW_URL) -> list[dict]:
    """Wszystkie obiekty sieci elektroenergetycznej GESUT w kwadracie ±radius_m wokół (x, y) [EPSG:2180]."""
    s = session or requests.Session()
    px = int(2 * radius_m)   # 1 m/piksel – w zakresie skal, w których warstwy są widoczne
    lay = ",".join(GESUT_LAYERS)
    params = {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetFeatureInfo", "LAYERS": lay, "QUERY_LAYERS": lay,
              "STYLES": "", "SRS": "EPSG:2180",
              "BBOX": f"{x - radius_m:.1f},{y - radius_m:.1f},{x + radius_m:.1f},{y + radius_m:.1f}",
              "WIDTH": px, "HEIGHT": px, "X": px // 2, "Y": px // 2,
              "INFO_FORMAT": "application/vnd.ogc.gml", "FEATURE_COUNT": 20000, "RADIUS": "bbox"}
    r = _get(s, url, params=params, timeout=120)
    return parse_gesut_gml(r.content.decode("utf-8", errors="replace"))


def box_distance(px: float, py: float, f: pd.DataFrame) -> np.ndarray:
    dx = np.maximum.reduce([f["xmin"].to_numpy() - px, np.zeros(len(f)), px - f["xmax"].to_numpy()])
    dy = np.maximum.reduce([f["ymin"].to_numpy() - py, np.zeros(len(f)), py - f["ymax"].to_numpy()])
    return np.hypot(dx, dy)


def gesut_features_for_site(x: float, y: float, feats: pd.DataFrame, radius_m: float) -> dict:
    """Wskaźniki dla jednego parkingu z inwentarza GESUT (tylko obiekty istniejące)."""
    out = {"gesut_obiekty": 0, "gesut_przewody_SN": 0, "gesut_przewody_nN": 0, "gesut_szafy": 0,
           "gesut_stacje_ladowania": 0, "gesut_dist_SN_m": np.nan, "gesut_dist_nN_m": np.nan,
           "gesut_dist_szafa_m": np.nan}
    if feats is None or not len(feats):
        return out
    f = feats[(feats["status"] == "istniejacy") & ~feats["projektowany"]].copy()
    f["d"] = box_distance(x, y, f)
    f = f[f["d"] <= radius_m]
    out["gesut_obiekty"] = len(f)
    sn = f[(f["kod"] == "SUEP") & f["napiecie"].isin(["SN", "WN"])]
    nn = f[(f["kod"] == "SUEP") & (f["napiecie"] == "nN")]
    sz = f[f["kod"] == "SUES"]
    out.update({"gesut_przewody_SN": len(sn), "gesut_przewody_nN": len(nn), "gesut_szafy": len(sz),
                "gesut_stacje_ladowania": int((f["kod"] == "SUEL").sum()),
                "gesut_dist_SN_m": float(sn["d"].min()) if len(sn) else np.nan,
                "gesut_dist_nN_m": float(nn["d"].min()) if len(nn) else np.nan,
                "gesut_dist_szafa_m": float(sz["d"].min()) if len(sz) else np.nan})
    return out


# --------------------------------------------------------------------------- agent zbierający
def collect(raw_dir: Path, candidates: pd.DataFrame, bbox_wgs84: tuple, radius_m: float = 250,
            skip_osm: bool = False, skip_gesut: bool = False, pause_s: float = 0.5, log=print) -> dict:
    """Pobiera oba źródła i zapisuje: ``osm_power_overpass.json`` (surowa odpowiedź), ``gesut_kandydaci.csv.gz``
    (inwentarz obiektów wokół parkingów), ``energia_kandydaci.csv`` (wskaźniki na parking) i ``manifest.json``.
    ``candidates``: kolumny cand_id, name, x, y (EPSG:2180)."""
    out = Path(raw_dir) / "energy"
    out.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    man = {"utworzono_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "zrodla": {}}
    if not skip_osm:
        log("Overpass API: obiekty power=* w Krakowie + bufor ...")
        raw = fetch_overpass(bbox_wgs84, s)
        (out / "osm_power_overpass.json").write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        df = overpass_to_frame(raw)
        man["zrodla"]["osm_overpass"] = {
            "url": OVERPASS_URL, "bbox_wgs84": [round(v, 5) for v in bbox_wgs84], "pobrano_utc": raw["retrieved_utc"], "stan_osm": raw["osm_base"],
            "obiekty": len(df), "wg_typu": df["power"].value_counts().to_dict(),
            "licencja": "ODbL 1.0 – © współtwórcy OpenStreetMap"}
        log(f"  {len(df)} obiektów: {df['power'].value_counts().to_dict()}")
    if not skip_gesut:
        log(f"GESUT (Geoportal KIUT -> MSIP Kraków): {len(candidates)} parkingów, okno ±{radius_m:g} m ...")
        rows, t0 = [], time.time()
        for i, c in enumerate(candidates.itertuples(), 1):
            try:
                feats = fetch_gesut_box(c.x, c.y, radius_m, s)
            except Exception as e:   # pojedynczy błąd nie przerywa zbierania – brak danych != brak sieci
                log(f"  [{i}] {c.cand_id}: błąd {e}")
                continue
            for f in feats:
                rows.append({"cand_id": c.cand_id, **f})
            log(f"  [{i}/{len(candidates)}] {c.cand_id}: {len(feats)} obiektów")
            time.sleep(pause_s)
        inv = pd.DataFrame(rows)
        inv.to_csv(out / "gesut_kandydaci.csv.gz", index=False)
        ind = gesut_indicators(candidates, inv, radius_m)
        ind.to_csv(out / "energia_kandydaci.csv", index=False)
        man["zrodla"]["gesut"] = {
            "url": GESUT_KRAKOW_URL, "przez": KIUT_URL, "metoda": "WMS GetFeatureInfo, RADIUS=bbox (MapServer)",
            "warstwy": GESUT_LAYERS, "okno_m": radius_m, "parkingi": len(candidates),
            "parkingi_z_odpowiedzia": int(inv["cand_id"].nunique()) if len(inv) else 0,
            "obiekty": len(inv), "czas_s": round(time.time() - t0, 1),
            "uwagi": "geometria = prostokąt otaczający; status 'istniejacy'; etykiety eN/eS/eW = nN/SN/WN"}
    prev = out / "manifest.json"
    if prev.exists():   # zachowaj opis źródła, którego tym razem nie pobierano
        old = json.loads(prev.read_text(encoding="utf-8")).get("zrodla", {})
        man["zrodla"] = {**old, **man["zrodla"]}
    prev.write_text(json.dumps(man, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return man


def gesut_indicators(candidates: pd.DataFrame, inv: pd.DataFrame, radius_m: float) -> pd.DataFrame:
    rows = []
    for c in candidates.itertuples():
        f = inv[inv["cand_id"] == c.cand_id] if len(inv) else None
        rows.append({"cand_id": c.cand_id, "gesut_odpowiedz": f is not None and len(f) > 0,
                     **gesut_features_for_site(c.x, c.y, f, radius_m)})
    return pd.DataFrame(rows)


def load_overpass_power(path: Path, crs: str) -> pd.DataFrame | None:
    """Plik z ``collect`` -> obiekty punktowe (x, y w CRS roboczym) w formacie zgodnym z ``io_osm`` (power)."""
    if not Path(path).exists():
        return None
    from pyproj import Transformer
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    df = overpass_to_frame(raw)
    t = Transformer.from_crs(4326, crs, always_xy=True)
    df["x"], df["y"] = t.transform(df["lon"].to_numpy(), df["lat"].to_numpy())
    df.attrs["source"] = f"OSM Overpass API, stan {raw.get('osm_base')}, pobrano {raw['retrieved_utc'][:10]}"
    return df


def load_energy_indicators(path: Path) -> pd.DataFrame | None:
    return pd.read_csv(path) if Path(path).exists() else None


# --------------------------------------------------------------------------- BDOT10k (Geoportal, GUGiK)
BDOT_URL = "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/GeoParquet/"


def bdot_indicators(path: Path, candidates: pd.DataFrame) -> pd.DataFrame | None:
    """Odległości kandydatów od obiektów BDOT10k (paczka ``data/raw/bdot10k/Krakow_EV.gpkg`` z ``przygotuj.py``):
    OT_BUIT_P transformator (punkty) i OT_SULN_L linia elektroenergetyczna SN (tylko linie napowietrzne –
    BDOT10k nie zawiera kabli podziemnych). Zespoły transformatorów (OT_BUIT_A, w praktyce GPZ) pomijamy:
    bliskość GPZ nie informuje o przyłączeniu w sieci rozdzielczej. ``candidates``: cand_id, x, y (EPSG:2180)."""
    if not Path(path).exists():
        return None
    import geopandas as gpd
    t = gpd.read_file(path, layer="transformatory")
    lines = gpd.read_file(path, layer="linie")
    sn = lines[lines["klasa"] == "SN"].reset_index(drop=True)
    assert t.crs.to_epsg() == 2180 and sn.crs.to_epsg() == 2180, "BDOT10k: oczekiwano EPSG:2180"
    pts = gpd.GeoSeries(gpd.points_from_xy(candidates["x"], candidates["y"]), crs=2180)
    out = pd.DataFrame({"cand_id": candidates["cand_id"].to_numpy()})
    for name, layer in (("trafo", t), ("SN", sn)):
        (i_pt, i_obj), d = layer.sindex.nearest(pts, return_all=False, return_distance=True)
        dist = np.full(len(pts), np.nan)
        ids = np.full(len(pts), None, dtype=object)
        dist[i_pt] = d
        ids[i_pt] = layer["LOKALNYID"].to_numpy()[i_obj]
        out[f"bdot_d_{name}_m"] = np.round(dist, 1)
        out[f"bdot_id_{name}"] = ids
    out.attrs["source"] = (f"BDOT10k (GUGiK, Geoportal, schemat 2021, GeoParquet, TERYT 1261): {len(t)} transformatorów, "
                           f"{len(sn)} odcinków linii SN; {BDOT_URL}")
    return out
