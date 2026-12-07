"""Graf dróg przejezdnych, przypinanie obiektów i macierz odległości po drogach.

Graf jest skierowany (respektuje ``oneway``). Odległość *z komórki do stacji*:

    d(i, j) = snap(i) + sieć(węzeł_i -> węzeł_j) + snap(j)

gdzie ``snap`` to odległość w linii prostej do najbliższego węzła największej silnie
spójnej składowej grafu (dojście/dojazd lokalny). Obiekty dalej niż ``max_snap_m`` od grafu
są oznaczane jako nieprzypięte i nie mogą zostać objęte zasięgiem.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy import sparse
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree


@dataclass
class RoadGraph:
    node_ids: np.ndarray          # identyfikatory OSM węzłów (indeks -> id)
    xy: np.ndarray                # współrzędne metryczne (n, 2)
    csr: sparse.csr_matrix        # macierz sąsiedztwa (u -> v), wagi = długość [m]
    in_main: np.ndarray           # bool – węzeł należy do największej silnie spójnej składowej
    stats: dict

    @property
    def n(self) -> int:
        return len(self.node_ids)


def build_graph(nodes: pd.DataFrame, edges: pd.DataFrame, crs_work: str,
                respect_oneway: bool = True) -> RoadGraph:
    """Buduje skierowany graf z tabel węzłów (node_id, lon, lat) i odcinków (u, v, oneway)."""
    tr = Transformer.from_crs("EPSG:4326", crs_work, always_xy=True)
    x, y = tr.transform(nodes["lon"].to_numpy(), nodes["lat"].to_numpy())
    xy = np.column_stack([x, y])
    idx = pd.Series(np.arange(len(nodes)), index=nodes["node_id"].to_numpy())
    e = edges[edges["u"].isin(idx.index) & edges["v"].isin(idx.index)]
    u = idx.loc[e["u"].to_numpy()].to_numpy()
    v = idx.loc[e["v"].to_numpy()].to_numpy()
    length = np.hypot(xy[u, 0] - xy[v, 0], xy[u, 1] - xy[v, 1])
    ow = e["oneway"].to_numpy() if respect_oneway else np.zeros(len(e), dtype=int)
    # kierunek "do przodu" dla oneway in (0, 1), "wstecz" dla oneway in (0, -1)
    fwd = ow >= 0
    bwd = ow <= 0
    src = np.concatenate([u[fwd], v[bwd]])
    dst = np.concatenate([v[fwd], u[bwd]])
    w = np.concatenate([length[fwd], length[bwd]])
    w = np.maximum(w, 0.01)  # zerowe długości (zdublowane węzły) psułyby macierz rzadką
    n = len(nodes)
    # przy zdublowanych krawędziach zostaw minimalną długość (nie sumę)
    m = _min_duplicates(src, dst, w, n)
    ncomp, labels = connected_components(m, directed=True, connection="strong")
    main = np.bincount(labels).argmax()
    in_main = labels == main
    stats = {"wezly": int(n), "odcinki_skierowane": int(m.nnz), "skladowe_silnie_spojne": int(ncomp),
             "wezly_w_glownej_skladowej": int(in_main.sum()),
             "dlugosc_sieci_km": float(length.sum() / 1000.0)}
    return RoadGraph(node_ids=nodes["node_id"].to_numpy(), xy=xy, csr=m, in_main=in_main, stats=stats)


def _min_duplicates(src, dst, w, n) -> sparse.csr_matrix:
    df = pd.DataFrame({"s": src, "d": dst, "w": w}).groupby(["s", "d"], as_index=False)["w"].min()
    return sparse.csr_matrix((df["w"].to_numpy(), (df["s"].to_numpy(), df["d"].to_numpy())), shape=(n, n))


def snap_points(graph: RoadGraph, xy: np.ndarray, max_snap_m: float) -> pd.DataFrame:
    """Przypina punkty do najbliższego węzła głównej składowej grafu."""
    main_idx = np.flatnonzero(graph.in_main)
    tree = cKDTree(graph.xy[main_idx])
    dist, pos = tree.query(xy, k=1)
    node = main_idx[pos]
    return pd.DataFrame({"snap_node": node, "snap_dist_m": dist, "snapped": dist <= max_snap_m})


def snap_polygons(graph: RoadGraph, polys, max_snap_m: float, k: int = 64) -> pd.DataFrame:
    """Przypina obszar (np. parking) do węzła grafu najbliższego wielokątowi.

    Kandydaci: ``k`` najbliższych węzłów centroidu; wybierany węzeł o najmniejszej odległości
    od wielokąta (0, gdy węzeł leży wewnątrz, np. na alejce parkingowej), remis -> bliżej centroidu.
    Odległość "snap" liczona jest od węzła do wielokąta, bo parking jest osiągalny od jego krawędzi.
    """
    import shapely

    main_idx = np.flatnonzero(graph.in_main)
    tree = cKDTree(graph.xy[main_idx])
    rows = []
    for poly in polys:
        c = poly.centroid
        dc, pos = tree.query([c.x, c.y], k=min(k, len(main_idx)))
        cand = main_idx[np.atleast_1d(pos)]
        pts = shapely.points(graph.xy[cand])
        dpoly = shapely.distance(pts, poly)
        order = np.lexsort((np.atleast_1d(dc), dpoly))
        best = order[0]
        rows.append((cand[best], float(dpoly[best])))
    df = pd.DataFrame(rows, columns=["snap_node", "snap_dist_m"])
    df["snapped"] = df["snap_dist_m"] <= max_snap_m
    return df


def distance_table(graph: RoadGraph, cell_nodes: np.ndarray, cell_snap: np.ndarray,
                   cell_ok: np.ndarray, site_nodes: np.ndarray, site_snap: np.ndarray,
                   site_ok: np.ndarray, max_dist_m: float, chunk: int = 40) -> pd.DataFrame:
    """Rzadka tabela odległości (cell_idx, site_idx, dist_m) dla par z d <= max_dist_m.

    Dijkstra liczona jest na grafie transponowanym od węzłów stacji – daje odległość
    z każdego węzła DO stacji w grafie skierowanym.
    """
    gt = graph.csr.T.tocsr()
    out = []
    valid_sites = np.flatnonzero(site_ok)
    for start in range(0, len(valid_sites), chunk):
        sel = valid_sites[start:start + chunk]
        lim = max_dist_m - float(np.min(site_snap[sel]))
        D = dijkstra(gt, directed=True, indices=site_nodes[sel], limit=max(lim, 0.0))
        for r, j in enumerate(sel):
            d_nodes = D[r, cell_nodes] + cell_snap + site_snap[j]
            ok = cell_ok & np.isfinite(d_nodes) & (d_nodes <= max_dist_m)
            ii = np.flatnonzero(ok)
            if ii.size:
                out.append(pd.DataFrame({"cell_idx": ii.astype(np.int32),
                                         "site_idx": np.int32(j),
                                         "dist_m": d_nodes[ii].astype(np.float32)}))
    if not out:
        return pd.DataFrame({"cell_idx": pd.Series(dtype="int32"), "site_idx": pd.Series(dtype="int32"),
                             "dist_m": pd.Series(dtype="float32")})
    return pd.concat(out, ignore_index=True)
