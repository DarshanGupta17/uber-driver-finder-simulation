import h3
from typing import List, Tuple, Optional


def lat_lng_to_cell(lat: float, lng: float, resolution: int) -> str:
    return h3.latlng_to_cell(lat, lng, resolution)


def cell_to_lat_lng(cell_id: str) -> Tuple[float, float]:
    return h3.cell_to_latlng(cell_id)


def grid_disk_cells(cell_id: str, k: int) -> List[str]:
    return list(h3.grid_disk(cell_id, k))


def cell_boundary(cell_id: str) -> List[Tuple[float, float]]:
    return list(h3.cell_to_boundary(cell_id))


def boundary_for_leaflet(cell_id: str) -> List[List[float]]:
    return [[lat, lng] for lat, lng in h3.cell_to_boundary(cell_id)]


def neighbors_only(cell_id: str, k: int) -> List[str]:
    disk = set(h3.grid_disk(cell_id, k))
    disk.discard(cell_id)
    return list(disk)


def cell_info(lat: float, lng: float, resolution: int, k: int) -> dict:
    cell = lat_lng_to_cell(lat, lng, resolution)
    center = cell_to_lat_lng(cell)
    disk = grid_disk_cells(cell, k)
    neigh = neighbors_only(cell, k)
    return {
        "lat": lat,
        "lng": lng,
        "resolution": resolution,
        "cell_id": cell,
        "center_lat": center[0],
        "center_lng": center[1],
        "k_ring": k,
        "neighbor_count": len(neigh),
        "disk_cells": disk,
        "neighbor_cells": neigh,
    }