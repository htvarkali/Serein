"""The sensor graph: who listens to whom.

Each point is a node. Each node gets edges FROM its k nearest neighbors (within
``max_km``). Edge features tell the model how far away the neighbor is and in
which direction, so combined with the wind it can learn "smoke at my upwind
neighbor now = smoke here soon".

Example: Sacramento's neighbors include Davis (~20 km W) and Roseville (~25 km NE).
With a NE wind, Roseville is upwind and should matter more.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from serein.data.firms import bearing_rad, haversine_km


@dataclass
class Graph:
    src: np.ndarray        # [E] neighbor index (message sender)
    dst: np.ndarray        # [E] receiving node
    dist_km: np.ndarray    # [E]
    bearing: np.ndarray    # [E] radians, direction from src to dst (0 = north)
    edge_attr: np.ndarray  # [E, 4] static edge features

    @property
    def n_edges(self) -> int:
        return len(self.src)


def build_knn_graph(lat, lon, k: int = 10, max_km: float = 300.0) -> Graph:
    if not isinstance(k, (int, np.integer)) or k < 0:
        raise ValueError("k must be a nonnegative integer")
    if not np.isfinite(max_km) or max_km <= 0:
        raise ValueError("max_km must be finite and positive")
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    if (lat.ndim != 1 or lon.shape != lat.shape
            or not np.isfinite(lat).all() or not np.isfinite(lon).all()
            or (np.abs(lat) > 90).any() or (np.abs(lon) > 180).any()):
        raise ValueError("Graph coordinates must be matching one-dimensional arrays of finite "
                         "latitudes in [-90, 90] and longitudes in [-180, 180]")
    xyz = np.stack([np.cos(np.radians(lat)) * np.cos(np.radians(lon)),
                    np.cos(np.radians(lat)) * np.sin(np.radians(lon)),
                    np.sin(np.radians(lat))], 1)
    tree = cKDTree(xyz)
    kk = max(1, min(k + 1, len(lat)))
    _, nbr = tree.query(xyz, k=kk)
    src, dst = [], []
    for i in range(len(lat)):
        # Drop i itself explicitly: with co-located monitors (distance 0 ties) the
        # tree may not return i first, and a self-edge would leak a node's own reading.
        for j in [j for j in np.atleast_1d(nbr[i]) if j != i][:k]:
            src.append(j)
            dst.append(i)
    src, dst = np.array(src, dtype=np.int64), np.array(dst, dtype=np.int64)
    d = haversine_km(lat[src], lon[src], lat[dst], lon[dst])
    keep = d <= max_km
    src, dst, d = src[keep], dst[keep], d[keep]
    b = bearing_rad(lat[src], lon[src], lat[dst], lon[dst])
    attr = np.stack([d / max_km, np.log1p(d) / np.log1p(max_km), np.sin(b), np.cos(b)], 1)
    return Graph(src, dst, d, b, attr.astype(np.float32))


def add_far_edges(g: Graph, lat, lon, sectors: int = 8, min_km: float = 150.0,
                  max_km: float = 800.0, norm_km: float = 300.0) -> Graph:
    """Message graph = ``g`` plus long-range edges (development option, B-16).

    The k-nearest graph reaches a median of about 70 km in the West, so two rounds of
    message passing see about 150 km, while smoke can travel 300-800 km in a day.
    For each node, the nearest monitor in each of ``sectors`` compass sectors (by
    direction from the node to the monitor) between ``min_km`` and ``max_km`` sends
    it an extra message. Edges already in ``g`` are not repeated. Edge features use
    the same formula as ``build_knn_graph`` with ``norm_km`` (the near graph's
    ``max_km``), so the near edges keep their features exactly.
    """
    if not isinstance(sectors, (int, np.integer)) or sectors < 1:
        raise ValueError("sectors must be a positive integer")
    if not (np.isfinite(min_km) and np.isfinite(max_km) and 0 <= min_km < max_km):
        raise ValueError("need finite 0 <= min_km < max_km")
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    n = len(lat)
    have = set(zip(g.src.tolist(), g.dst.tolist()))
    src, dst = [], []
    for i in range(n):
        d = haversine_km(lat, lon, np.full(n, lat[i]), np.full(n, lon[i]))
        # direction from node i to monitor j, 0 = north, clockwise
        b = np.mod(bearing_rad(np.full(n, lat[i]), np.full(n, lon[i]), lat, lon), 2 * np.pi)
        sec = np.minimum((b / (2 * np.pi) * sectors).astype(int), sectors - 1)
        ok = (d >= min_km) & (d <= max_km)
        ok[i] = False
        for s in range(sectors):
            cand = np.where(ok & (sec == s))[0]
            if len(cand):
                j = int(cand[np.argmin(d[cand])])
                if (j, i) not in have:
                    src.append(j)
                    dst.append(i)
    if not src:
        return g
    src, dst = np.array(src, dtype=np.int64), np.array(dst, dtype=np.int64)
    d = haversine_km(lat[src], lon[src], lat[dst], lon[dst])
    b = bearing_rad(lat[src], lon[src], lat[dst], lon[dst])
    attr = np.stack([d / norm_km, np.log1p(d) / np.log1p(norm_km), np.sin(b), np.cos(b)], 1)
    return Graph(np.concatenate([g.src, src]), np.concatenate([g.dst, dst]),
                 np.concatenate([g.dist_km, d]), np.concatenate([g.bearing, b]),
                 np.concatenate([g.edge_attr, attr.astype(np.float32)]))


def idw_neighbor_mean(values: np.ndarray, g: Graph, power: float = 1.0) -> np.ndarray:
    """Inverse-distance-weighted mean of neighbors' values (NaN-aware).

    values: [..., N] -> [..., N]
    """
    w = 1.0 / np.maximum(g.dist_km, 1.0) ** power
    v = values[..., g.src]
    ok = np.isfinite(v)
    num = np.zeros(values.shape, float)
    den = np.zeros(values.shape, float)
    np.add.at(num.T, g.dst, (np.where(ok, v, 0) * w).T)
    np.add.at(den.T, g.dst, (ok * w).T)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(den > 0, num / den, np.nan)
