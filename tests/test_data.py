"""Testy importu, GIS, screeningu (brak danych != 0) i integracji pipeline DEMO."""
import json

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import Point, box

from ev_krakow import io_sources as src
from ev_krakow import network as net
from ev_krakow import screening as scr
from ev_krakow.config import NO_DATA
from ev_krakow.io_eipa import EipaSchemaError, import_eipa


# --------------------------------------------------------------------------- graf / przypięcie
def _line_graph():
    # węzły 0..3 w linii co 100 m (lon/lat w okolicy Krakowa), odcinek 2->3 jednokierunkowy
    from pyproj import Transformer
    tr = Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True)
    x0, y0 = 566000.0, 244000.0
    nodes = pd.DataFrame([(i, *tr.transform(x0 + 100 * i, y0)) for i in range(4)], columns=["node_id", "lon", "lat"])
    edges = pd.DataFrame([(0, 1, 1, "residential", 0), (1, 2, 1, "residential", 0), (2, 3, 2, "residential", 1)],
                         columns=["u", "v", "way_id", "highway", "oneway"])
    return net.build_graph(nodes, edges, "EPSG:2180"), x0, y0


def test_oneway_and_strong_component():
    g, _, _ = _line_graph()
    assert g.csr[2, 3] > 0 and g.csr[3, 2] == 0
    # węzeł 3 nie wraca do reszty -> poza główną silnie spójną składową
    assert g.in_main.tolist() == [True, True, True, False]


def test_snap_points_flags_far_objects():
    g, x0, y0 = _line_graph()
    s = net.snap_points(g, np.array([[x0 + 5, y0 + 3], [x0 + 100, y0 + 900]]), max_snap_m=400)
    assert s["snapped"].tolist() == [True, False]
    assert s["snap_node"].iloc[0] == 0


def test_snap_parking_polygon_to_node_inside_or_nearest_edge():
    g, x0, y0 = _line_graph()
    poly = box(x0 + 180, y0 - 20, x0 + 230, y0 + 20)       # zawiera węzeł 2
    s = net.snap_polygons(g, [poly], 400)
    assert s["snap_node"].iloc[0] == 2 and s["snap_dist_m"].iloc[0] == 0.0
    far = box(x0 + 40, y0 + 50, x0 + 60, y0 + 70)          # obok węzłów 0/1, odległość od krawędzi obrysu
    s2 = net.snap_polygons(g, [far], 400)
    assert s2["snap_dist_m"].iloc[0] == pytest.approx(np.hypot(40, 50), rel=0.01)


def test_distance_table_matches_networkx_and_respects_threshold():
    g, x0, y0 = _line_graph()
    cells = np.array([0, 1, 2])
    d = net.distance_table(g, cells, np.zeros(3), np.ones(3, bool), np.array([2]), np.array([10.0]),
                           np.array([True]), max_dist_m=150)
    G = nx.DiGraph()
    coo = g.csr.tocoo()
    G.add_weighted_edges_from(zip(coo.row, coo.col, coo.data))
    got = dict(zip(d["cell_idx"], d["dist_m"]))
    assert set(got) == {1, 2}                    # komórka 0: 200 + 10 > 150
    assert got[1] == pytest.approx(nx.shortest_path_length(G, 1, 2, weight="weight") + 10, abs=0.5)


# --------------------------------------------------------------------------- brak danych != 0
def test_gus_hidden_values_are_not_zero():
    g = gpd.GeoDataFrame({"code": ["a", "b", "c", "d"], "TOT": [5, None, -1, 0]},
                         geometry=[Point(0, 0)] * 4, crs="EPSG:3035")
    c, rep = src.clean_gus(g)
    assert c["pop_hidden"].tolist() == [False, True, True, False]
    assert np.isnan(c.loc[1, "pop"]) and np.isnan(c.loc[2, "pop"])
    assert c.loc[3, "pop"] == 0.0
    assert rep["komorki_ukryte_lub_puste"] == 2 and rep["komorki_zero"] == 1


def test_cards_no_data_is_nan_and_zero_is_hard_limit(tmp_path):
    p = tmp_path / "k.csv"
    pd.DataFrame([{"parking_id": "A", "potwierdzona_dodatkowa_moc_kw": NO_DATA},
                  {"parking_id": "B", "potwierdzona_dodatkowa_moc_kw": "0"},
                  {"parking_id": "C", "potwierdzona_dodatkowa_moc_kw": ""},
                  {"parking_id": "D", "potwierdzona_dodatkowa_moc_kw": "30"}]).to_csv(p, index=False)
    c = scr.load_cards(p).set_index("parking_id")
    assert np.isnan(c.loc["A", "potwierdzona_dodatkowa_moc_kw_num"])
    assert np.isnan(c.loc["C", "potwierdzona_dodatkowa_moc_kw_num"])
    assert c.loc["C", "potwierdzona_dodatkowa_moc_kw"] == NO_DATA
    assert c.loc["B", "potwierdzona_dodatkowa_moc_kw_num"] == 0.0
    v22, v44 = {"power_kw": 22}, {"power_kw": 44}   # sama reguła limitu – niezależna od typu ładowarki
    assert scr.variant_allowed(v22, np.nan)          # brak danych nie blokuje
    assert not scr.variant_allowed(v22, 0.0)         # potwierdzone 0 kW blokuje
    assert scr.variant_allowed(v22, 30.0) and not scr.variant_allowed(v44, 30.0)
    assert scr.classify(np.nan, False) == "C" and scr.classify(0.0, False) == "A" and scr.classify(np.nan, True) == "B"


def test_effort_points_depend_on_scenario():
    v = {"effort_points": 10}
    cfg = {"extension_discount": -3, "connection_by_class": {"A": 1, "B": 3, "C": 5}}
    assert scr.effort_points(v, "nowa instalacja", "C", {"use_connection_effort": False}, cfg) == 10
    assert scr.effort_points(v, "nowa instalacja", "C", {"use_connection_effort": True}, cfg) == 15
    assert scr.effort_points(v, "rozbudowa", "B", {"use_connection_effort": True}, cfg) == 10


def test_negative_confirmed_power_rejected(tmp_path):
    p = tmp_path / "k.csv"
    pd.DataFrame([{"parking_id": "A", "potwierdzona_dodatkowa_moc_kw": "-5"}]).to_csv(p, index=False)
    with pytest.raises(ValueError):
        scr.load_cards(p)


# --------------------------------------------------------------------------- EIPA
def _write_eipa(d, with_dynamic=True):
    def w(name, data):
        (d / name).write_text(json.dumps({"data": data, "generated": "2026-12-01T10:00:00+01:00"}), encoding="utf-8")
    w("pool.json", [{"id": 1, "name": "Baza", "latitude": 50.06, "longitude": 19.94, "operator_id": 7}])
    w("station.json", [{"id": 10, "pool_id": 1, "type": "E", "location": {"city": "Kraków"}},          # bez współrzędnych
                       {"id": 11, "pool_id": 1, "type": "E", "latitude": 50.07, "longitude": 19.95},
                       {"id": 12, "pool_id": 1, "type": "G", "latitude": 50.0, "longitude": 19.9}])
    w("point.json", [{"id": 100, "station_id": 10, "connectors": [{"power": 22}]},
                     {"id": 101, "station_id": 10, "connectors": [{"power": 11}]},
                     {"id": 102, "station_id": 11, "charging_solutions": [{"mode": 4, "power": 50}]},
                     {"id": 103, "station_id": 99}])
    if with_dynamic:
        w("dynamic.json", [{"point_id": 100, "status": {"availability": 1, "status": 1}},
                           {"point_id": 101, "status": {"availability": 0, "status": 0}}])


def test_eipa_import_stations_points_and_status(tmp_path):
    _write_eipa(tmp_path)
    imp = import_eipa(tmp_path)
    st = imp.stations.set_index("eipa_station_id")
    assert list(st.index) == [10, 11]                         # stacja gazowa pominięta
    assert st.loc[10, "n_points"] == 2 and st.loc[11, "n_points"] == 1
    assert st.loc[10, "lat"] == 50.06                         # współrzędne z bazy (pool)
    assert st.loc[10, "max_power_kw"] == 22
    assert st.loc[10, "n_available"] == 1 and st.loc[10, "n_status_known"] == 2
    assert imp.report["punkty_bez_stacji_E"] == 1


def test_eipa_missing_files_and_bad_schema(tmp_path):
    with pytest.raises(FileNotFoundError):
        import_eipa(tmp_path)
    _write_eipa(tmp_path)
    (tmp_path / "station.json").write_text(json.dumps([1, 2, 3]))
    with pytest.raises(EipaSchemaError):
        import_eipa(tmp_path)


def test_name_normalisation_joins_bip_and_ztp():
    assert src.norm_name("P+R Mały Płaszów") == src.norm_name("Mały Płaszów") == "maly plaszow"


# --------------------------------------------------------------------------- integracja DEMO
def test_demo_pipeline_end_to_end(tmp_demo_settings):
    from ev_krakow import optimize as op
    from ev_krakow.data import load_processed
    from ev_krakow.demo import run_demo

    man = run_demo(tmp_demo_settings)
    assert [e["etap"] for e in man["etapy"]] == list(range(1, 9))
    assert "DEMO" in man["etykieta"]
    P = load_processed(tmp_demo_settings)
    # komórka ukryta: NaN, nie zero, poza obliczeniami pokrycia
    hidden = P.cells[P.cells["pop_hidden"]]
    assert len(hidden) == 1 and hidden["pop"].isna().all()
    # każda komórka przypisana do dzielnicy
    assert P.cells["district_id"].notna().all()
    inst = P.instance(1500, "S1_naklad", ["dc50", "dc100"])
    # karta klasy A z 60 kW blokuje wariant DC 100 kW na tym parkingu
    a22 = [o for o in inst.options if o.cand_id == "DEMO_P03"]
    assert {o.variant for o in a22} == {"dc50"}
    # rozbudowa w węźle istniejącej stacji nie zmienia pokrycia
    j = inst.cand_ids.index("DEMO_P01")
    assert len(inst.cand_cover[j]) == 0
    # S3 wyklucza klasę C
    i3 = P.instance(1500, "S3_tylko_udokumentowane")
    assert all(o.cls != "C" for o in i3.options)
    s = op.solve_milp(inst, 3, 40)
    assert s.status == "optimal" and s.effort <= 40


def test_demo_experiments_exports_are_labelled(tmp_demo_settings):
    from ev_krakow.demo import run_demo
    from ev_krakow.experiments import run_experiments

    run_demo(tmp_demo_settings)
    summ = run_experiments(tmp_demo_settings, quick=True)
    assert summ["enumeracja_zgodna"]
    for f in tmp_demo_settings.exports_dir.glob("*.csv"):
        df = pd.read_csv(f)
        assert (df["zbior_danych"].str.startswith("DEMO")).all(), f.name
