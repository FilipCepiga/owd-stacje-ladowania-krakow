"""Ekstrakcja danych z pliku OSM PBF (Geofabrik) przy pomocy pyosmium.

Z jednego przebiegu po pliku wyciągane są:
* drogi przejezdne (węzły + odcinki) w prostokącie obszaru analizy,
* stacje ładowania ``amenity=charging_station``,
* parkingi ``amenity=parking`` (obszary i punkty) oraz wjazdy ``amenity=parking_entrance``,
* obiekty elektroenergetyczne ``power=substation|transformer`` (dane wolontariuszy OSM –
  wskaźnik obecności infrastruktury, nie informacja o dostępnej mocy).

Dane OSM: © współtwórcy OpenStreetMap, licencja ODbL 1.0.
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import wkb
from shapely.geometry import Point

OSM_ATTRIBUTION = "© współtwórcy OpenStreetMap (ODbL)"

_KEEP_TAGS = {
    "charging": ["name", "operator", "network", "capacity", "access", "fee", "motorcar",
                 "socket:type2", "socket:type2_combo", "socket:chademo", "socket:tesla_supercharger",
                 "socket:type2_cable", "amperage", "voltage", "output", "opening_hours",
                 "addr:street", "addr:housenumber", "addr:city", "ref:EU:EVSE", "ref"],
    "parking": ["name", "operator", "capacity", "access", "fee", "parking", "park_ride",
                "capacity:charging", "addr:street", "addr:city", "ref"],
    "power": ["power", "voltage", "operator", "ref", "substation", "name"],
}


def _in_bbox(lon: float, lat: float, bbox: tuple[float, float, float, float]) -> bool:
    return bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]


def extract_osm(pbf: Path, bbox_wgs84: tuple[float, float, float, float],
                drivable: list[str], excluded_access: list[str],
                excluded_service: list[str]) -> dict[str, pd.DataFrame | gpd.GeoDataFrame]:
    """Zwraca słownik tabel. ``bbox_wgs84`` = (minx, miny, maxx, maxy)."""
    import osmium

    drivable_set = set(drivable)
    wkbf = osmium.geom.WKBFactory()

    node_rows: dict[int, tuple[float, float]] = {}
    edges: list[tuple[int, int, int, str, int]] = []  # u, v, way_id, highway, oneway(-1/0/1)
    charging: list[dict] = []
    parking: list[dict] = []
    entrances: list[dict] = []
    power: list[dict] = []

    fp = (osmium.FileProcessor(str(pbf))
          .with_locations()
          .with_areas()
          .with_filter(osmium.filter.KeyFilter("highway", "amenity", "power")))

    for o in fp:
        tags = o.tags
        if o.is_area():
            amen = tags.get("amenity")
            pw = tags.get("power")
            if amen not in ("parking", "charging_station") and pw not in ("substation", "transformer"):
                continue
            try:
                geom = wkb.loads(wkbf.create_multipolygon(o), hex=True)
            except Exception:  # noqa: BLE001 – uszkodzone multipoligony pomijamy
                continue
            c = geom.representative_point()
            if not _in_bbox(c.x, c.y, bbox_wgs84):
                continue
            osm_id = f"{'w' if o.from_way() else 'r'}{o.orig_id()}"
            if amen == "parking":
                parking.append({"osm_id": osm_id, "geometry": geom,
                                **{k: tags.get(k) for k in _KEEP_TAGS["parking"]}})
            elif amen == "charging_station":
                charging.append({"osm_id": osm_id, "geometry": c,
                                 **{k: tags.get(k) for k in _KEEP_TAGS["charging"]}})
            else:
                power.append({"osm_id": osm_id, "geometry": c,
                              **{k: tags.get(k) for k in _KEEP_TAGS["power"]}})
            continue

        if o.is_node():
            lon, lat = o.location.lon, o.location.lat
            if not _in_bbox(lon, lat, bbox_wgs84):
                continue
            amen = tags.get("amenity")
            osm_id = f"n{o.id}"
            if amen == "charging_station":
                charging.append({"osm_id": osm_id, "geometry": Point(lon, lat),
                                 **{k: tags.get(k) for k in _KEEP_TAGS["charging"]}})
            elif amen == "parking":
                parking.append({"osm_id": osm_id, "geometry": Point(lon, lat),
                                **{k: tags.get(k) for k in _KEEP_TAGS["parking"]}})
            elif amen == "parking_entrance":
                entrances.append({"osm_id": osm_id, "geometry": Point(lon, lat),
                                  "name": tags.get("name"), "access": tags.get("access")})
            elif tags.get("power") in ("substation", "transformer"):
                power.append({"osm_id": osm_id, "geometry": Point(lon, lat),
                              **{k: tags.get(k) for k in _KEEP_TAGS["power"]}})
            continue

        if o.is_way():
            hw = tags.get("highway")
            if hw not in drivable_set:
                continue
            if tags.get("access") in excluded_access or tags.get("motor_vehicle") in excluded_access \
                    or tags.get("motorcar") in excluded_access:
                continue
            if hw == "service" and tags.get("service") in excluded_service:
                continue
            if tags.get("area") == "yes":
                continue
            nds = [(n.ref, n.lon, n.lat) for n in o.nodes if n.location.valid()]
            if len(nds) < 2:
                continue
            if not any(_in_bbox(lon, lat, bbox_wgs84) for _, lon, lat in nds):
                continue
            ow = tags.get("oneway")
            junction = tags.get("junction")
            if ow in ("yes", "true", "1") or (ow is None and (junction in ("roundabout", "circular")
                                                               or hw in ("motorway",))):
                oneway = 1
            elif ow == "-1":
                oneway = -1
            else:
                oneway = 0
            for ref, lon, lat in nds:
                node_rows[ref] = (lon, lat)
            for (a, _, _), (b, _, _) in zip(nds[:-1], nds[1:]):
                edges.append((a, b, o.id, hw, oneway))

    nodes = pd.DataFrame.from_dict(node_rows, orient="index", columns=["lon", "lat"])
    nodes.index.name = "node_id"
    nodes = nodes.reset_index()
    edges_df = pd.DataFrame(edges, columns=["u", "v", "way_id", "highway", "oneway"])

    def gdf(rows: list[dict]) -> gpd.GeoDataFrame:
        if not rows:
            return gpd.GeoDataFrame({"osm_id": []}, geometry=[], crs="EPSG:4326")
        return gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")

    return {
        "road_nodes": nodes,
        "road_edges": edges_df,
        "charging": gdf(charging),
        "parking": gdf(parking),
        "parking_entrances": gdf(entrances),
        "power": gdf(power),
    }


def parse_capacity(value) -> float:
    """Liczba z tagu ``capacity`` lub NaN (brak danych != 0)."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return np.nan
    try:
        return float(str(value).split(";")[0].strip())
    except ValueError:
        return np.nan
