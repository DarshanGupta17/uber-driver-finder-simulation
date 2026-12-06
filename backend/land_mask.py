import random
from typing import List, Tuple

LAND_RECTS: List[Tuple[float, float, float, float]] = [
    (18.915, 19.045, 72.832, 72.872),
    (19.035, 19.125, 72.828, 72.868),
    (19.075, 19.175, 72.838, 72.905),
    (19.135, 19.255, 72.875, 72.965),
    (19.175, 19.268, 72.955, 73.008),
    (18.945, 19.095, 72.895, 72.985),
    (18.975, 19.135, 72.975, 73.015),
    (19.015, 19.215, 72.855, 72.935),
]

MUMBAI_BOUNDS = {
    "lat_min": 18.91,
    "lat_max": 19.27,
    "lng_min": 72.82,
    "lng_max": 73.02,
}


def is_on_land(lat: float, lng: float) -> bool:
    for lat_min, lat_max, lng_min, lng_max in LAND_RECTS:
        if lat_min <= lat <= lat_max and lng_min <= lng <= lng_max:
            return True
    return False


def random_land_point(max_attempts: int = 200) -> Tuple[float, float]:
    for _ in range(max_attempts):
        lat = random.uniform(MUMBAI_BOUNDS["lat_min"], MUMBAI_BOUNDS["lat_max"])
        lng = random.uniform(MUMBAI_BOUNDS["lng_min"], MUMBAI_BOUNDS["lng_max"])
        if is_on_land(lat, lng):
            return lat, lng
    rect = random.choice(LAND_RECTS)
    lat_min, lat_max, lng_min, lng_max = rect
    return (
        random.uniform(lat_min, lat_max),
        random.uniform(lng_min, lng_max),
    )


def random_land_target_near(lat: float, lng: float, delta: float = 0.018) -> Tuple[float, float]:
    for _ in range(80):
        tlat = lat + random.uniform(-delta, delta)
        tlng = lng + random.uniform(-delta, delta)
        if is_on_land(tlat, tlng):
            return tlat, tlng
    return random_land_point()


def clamp_step_to_land(
    lat: float,
    lng: float,
    new_lat: float,
    new_lng: float,
) -> Tuple[float, float]:
    if is_on_land(new_lat, new_lng):
        return new_lat, new_lng
    if is_on_land(lat, new_lng):
        return lat, new_lng
    if is_on_land(new_lat, lng):
        return new_lat, lng
    return lat, lng