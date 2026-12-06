import math
import time
import random
from typing import List, Optional
from enum import Enum

from driver_manager import DriverManager, Driver, DriverStatus
from h3_engine import lat_lng_to_cell, grid_disk_cells


EARTH_RADIUS_KM = 6371.0
DEFAULT_AVG_SPEED_KMH = 28.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def eta_minutes(distance_km: float, speed_kmh: float = DEFAULT_AVG_SPEED_KMH) -> float:
    if speed_kmh <= 0:
        return 0.0
    return (distance_km / speed_kmh) * 60.0


class OfferMode(str, Enum):
    RANDOM = "random"
    ACCEPT = "accept"
    REJECT = "reject"


class RideState:
    def __init__(self) -> None:
        self.pickup_lat: Optional[float] = None
        self.pickup_lng: Optional[float] = None
        self.rider_cell: Optional[str] = None
        self.ranked_candidates: List[dict] = []
        self.search_result: Optional[dict] = None
        self.dispatch_index: int = 0
        self.dispatch_active: bool = False
        self.current_offer_driver_id: Optional[str] = None
        self.match_driver_id: Optional[str] = None
        self.dispatch_status: str = "idle"
        self.offer_mode: OfferMode = OfferMode.RANDOM
        self.pending_manual: bool = False

    def reset_ride(self) -> None:
        self.pickup_lat = None
        self.pickup_lng = None
        self.rider_cell = None
        self.ranked_candidates = []
        self.search_result = None
        self.dispatch_index = 0
        self.dispatch_active = False
        self.current_offer_driver_id = None
        self.match_driver_id = None
        self.dispatch_status = "idle"
        self.pending_manual = False


ride_state = RideState()


def brute_force_search(
    dm: DriverManager,
    lat: float,
    lng: float,
    radius_km: float,
) -> dict:
    t0 = time.perf_counter()
    examined = 0
    dist_calcs = 0
    candidates: List[dict] = []
    for d in dm.drivers.values():
        if d.status != DriverStatus.AVAILABLE:
            continue
        examined += 1
        dist_calcs += 1
        dist = haversine_km(lat, lng, d.lat, d.lng)
        if dist <= radius_km:
            candidates.append(_candidate_row(d, dist))
    candidates.sort(key=lambda x: x["distance_km"])
    elapsed_ms = (time.perf_counter() - t0) * 1000
    return {
        "algorithm": "brute_force",
        "total_drivers": len(dm.drivers),
        "drivers_examined": examined,
        "distance_calculations": dist_calcs,
        "matching_drivers": len(candidates),
        "execution_time_ms": elapsed_ms,
        "candidates": candidates,
    }


def h3_search(
    dm: DriverManager,
    lat: float,
    lng: float,
    radius_km: float,
    resolution: int,
    k_ring: int,
) -> dict:
    t0 = time.perf_counter()
    rider_cell = lat_lng_to_cell(lat, lng, resolution)
    cells = grid_disk_cells(rider_cell, k_ring)
    cell_lookups = len(cells)
    retrieved = dm.drivers_in_cells(cells)
    dist_calcs = 0
    filtered_busy = 0
    filtered_offline = 0
    filtered_radius = 0
    candidates: List[dict] = []
    for d in retrieved:
        if d.status == DriverStatus.BUSY:
            filtered_busy += 1
            continue
        if d.status == DriverStatus.OFFLINE:
            filtered_offline += 1
            continue
        dist_calcs += 1
        dist = haversine_km(lat, lng, d.lat, d.lng)
        if dist > radius_km:
            filtered_radius += 1
            continue
        candidates.append(_candidate_row(d, dist))
    candidates.sort(key=lambda x: x["distance_km"])
    elapsed_ms = (time.perf_counter() - t0) * 1000
    return {
        "algorithm": "h3",
        "rider_cell": rider_cell,
        "cells_searched": cells,
        "cell_lookups": cell_lookups,
        "total_drivers_retrieved": len(retrieved),
        "filtered_busy": filtered_busy,
        "filtered_offline": filtered_offline,
        "filtered_radius": filtered_radius,
        "drivers_examined": len(retrieved),
        "distance_calculations": dist_calcs,
        "matching_drivers": len(candidates),
        "execution_time_ms": elapsed_ms,
        "resolution": resolution,
        "k_ring": k_ring,
        "candidates": candidates,
        "total_drivers": len(dm.drivers),
    }


def _candidate_row(d: Driver, dist: float) -> dict:
    return {
        "driver_id": d.driver_id,
        "lat": d.lat,
        "lng": d.lng,
        "h3_cell": d.h3_cell,
        "status": d.status.value,
        "vehicle_type": d.vehicle_type,
        "distance_km": round(dist, 4),
        "eta_minutes": round(eta_minutes(dist), 2),
        "dispatch_status": "pending",
    }


def find_nearby_for_ride(
    dm: DriverManager,
    lat: float,
    lng: float,
    radius_km: float,
    resolution: int,
    k_ring: int,
) -> dict:
    result = h3_search(dm, lat, lng, radius_km, resolution, k_ring)
    ride_state.pickup_lat = lat
    ride_state.pickup_lng = lng
    ride_state.rider_cell = result["rider_cell"]
    ride_state.ranked_candidates = result["candidates"]
    ride_state.search_result = result
    ride_state.dispatch_index = 0
    ride_state.dispatch_active = False
    ride_state.current_offer_driver_id = None
    ride_state.match_driver_id = None
    ride_state.dispatch_status = "searched"
    return result


def start_dispatch(dm: DriverManager) -> dict:
    if not ride_state.ranked_candidates:
        return {"ok": False, "reason": "no_candidates"}
    ride_state.dispatch_active = True
    ride_state.dispatch_status = "offering"
    return {"ok": True, "candidate_count": len(ride_state.ranked_candidates)}


def _resolve_offer(dm: DriverManager, accept: bool) -> dict:
    did = ride_state.current_offer_driver_id
    if not did:
        return {"ok": False, "reason": "no_active_offer"}
    driver = dm.get(did)
    outcome = "accepted" if accept else "rejected"
    ride_state.current_offer_driver_id = None
    ride_state.pending_manual = False
    if accept and driver and driver.status == DriverStatus.AVAILABLE:
        dm.set_status(did, DriverStatus.BUSY)
        ride_state.match_driver_id = did
        ride_state.dispatch_active = False
        ride_state.dispatch_status = "matched"
        for c in ride_state.ranked_candidates:
            if c["driver_id"] == did:
                c["dispatch_status"] = "accepted"
        return {
            "ok": True,
            "outcome": outcome,
            "driver_id": did,
            "driver": driver.to_public(),
        }
    for c in ride_state.ranked_candidates:
        if c["driver_id"] == did:
            c["dispatch_status"] = "rejected" if not accept else "unavailable"
    ride_state.dispatch_index += 1
    return {
        "ok": True,
        "outcome": outcome,
        "driver_id": did,
        "continue_dispatch": ride_state.dispatch_active,
    }


def next_offer(dm: DriverManager, offer_mode: OfferMode) -> Optional[dict]:
    if ride_state.match_driver_id:
        return None
    while ride_state.dispatch_index < len(ride_state.ranked_candidates):
        cand = ride_state.ranked_candidates[ride_state.dispatch_index]
        did = cand["driver_id"]
        driver = dm.get(did)
        if not driver or driver.status != DriverStatus.AVAILABLE:
            cand["dispatch_status"] = "skipped"
            ride_state.dispatch_index += 1
            continue
        ride_state.current_offer_driver_id = did
        cand["dispatch_status"] = "offered"
        return {
            "driver_id": did,
            "distance_km": cand["distance_km"],
            "vehicle_type": cand["vehicle_type"],
            "eta_minutes": cand["eta_minutes"],
            "index": ride_state.dispatch_index,
        }
    ride_state.dispatch_active = False
    ride_state.dispatch_status = "no_accept"
    return None


def auto_respond(offer_mode: OfferMode) -> bool:
    if offer_mode == OfferMode.ACCEPT:
        return True
    if offer_mode == OfferMode.REJECT:
        return False
    return random.random() < 0.55


def offer_response(dm: DriverManager, accept: Optional[bool] = None) -> dict:
    if accept is None:
        accept = auto_respond(ride_state.offer_mode)
    result = _resolve_offer(dm, accept)
    if ride_state.dispatch_status == "matched":
        return result
    if ride_state.dispatch_active and ride_state.dispatch_index < len(ride_state.ranked_candidates):
        ride_state.dispatch_status = "offering"
    elif ride_state.dispatch_status != "matched":
        ride_state.dispatch_active = False
        if ride_state.dispatch_index >= len(ride_state.ranked_candidates):
            ride_state.dispatch_status = "no_accept"
    return result


def set_offer_mode(mode: str) -> None:
    ride_state.offer_mode = OfferMode(mode)


def dispatch_table() -> List[dict]:
    return list(ride_state.ranked_candidates)