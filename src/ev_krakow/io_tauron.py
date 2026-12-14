"""Mapa dostępnych mocy TAURON Dystrybucja (https://dostepnemoce.tauron-dystrybucja.pl/).

Źródło publiczne, bez logowania (robots.txt: Allow all). Pobieramy wyłącznie to, co mapa pokazuje po kliknięciu
punktu: najbliższy czynny GPZ i jego dostępną moc przyłączeniową na poziomie SN dla warstwy „Odbiorcy” [MW].

WAŻNE – interpretacja (zgodnie z zasadami projektu):
* to moc na poziomie GPZ (stacja 110 kV/SN), a nie moc dostępna w danym punkcie sieci nN przy parkingu;
* przypisanie parkingu do „najbliższego GPZ” wykonuje sama mapa Taurona (odległość w linii prostej) – faktyczny
  GPZ zasilający może być inny;
* dane mają wg operatora charakter orientacyjny; o przyłączeniu rozstrzygają warunki przyłączenia.
Dlatego wartości NIE są przeliczane na kW dostępne na parkingu – służą jako kryterium screeningowe na poziomie GPZ.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE = "https://dostepnemoce.tauron-dystrybucja.pl/wp-json/tauron-connector/v1"
UA = "ev-krakow-dss/0.1 (projekt akademicki; zapytania pojedyncze)"


def resolve(lat: float, lng: float, layer: str = "odbiorcy", session: requests.Session | None = None) -> dict:
    s = session or requests.Session()
    for attempt in range(4):
        try:
            r = s.post(f"{BASE}/gpz/resolve", json={"layer_type": layer, "clicked_point": {"lat": lat, "lng": lng}},
                       headers={"User-Agent": UA}, timeout=60)
        except requests.exceptions.Timeout:
            if attempt == 3:
                raise
            time.sleep(30 * (attempt + 1))
            continue
        if r.status_code != 429:
            break
        time.sleep(float(r.headers.get("Retry-After") or 30 * (attempt + 1)))   # limit serwera – czekamy, nie forsujemy
    r.raise_for_status()
    return r.json()


def fetch_points(points: dict[str, tuple[float, float]], out: Path, layer: str = "odbiorcy", pause_s: float = 6.0) -> Path:
    """points: id -> (lat, lng). Zapisuje surowe odpowiedzi z metadanymi pozyskania."""
    s = requests.Session()
    prev = json.loads(out.read_text(encoding="utf-8"))["points"] if out.exists() else {}
    res = {k: v for k, v in prev.items() if k in points}
    todo = [(k, v) for k, v in points.items() if k not in res]
    for i, (pid, (lat, lng)) in enumerate(todo):
        res[pid] = {"point": {"lat": lat, "lng": lng}, "response": resolve(lat, lng, layer, s)}
        _save(out, layer, res)
        if i < len(todo) - 1:
            time.sleep(pause_s)
    return _save(out, layer, res)


def _save(out: Path, layer: str, res: dict) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "source": "TAURON Dystrybucja – mapa dostępnych mocy przyłączeniowych",
        "url": "https://dostepnemoce.tauron-dystrybucja.pl/#mapa",
        "endpoint": f"{BASE}/gpz/resolve",
        "layer_type": layer,
        "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": "Moc SN na poziomie GPZ (MW), dane orientacyjne operatora; nie jest to moc dostępna w punkcie przyłączenia parkingu.",
        "points": res,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return out
