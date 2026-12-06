import time
import random
from typing import Dict, List, Optional, Set
from dataclasses import dataclass
from enum import Enum

from h3_engine import lat_lng_to_cell


class DriverStatus(str, Enum):
    AVAILABLE = "available"
    BUSY = "busy"
    OFFLINE = "offline"


VEHICLE_TYPES = ("economy", "comfort", "xl", "premium")


@dataclass
class Driver:
    driver_id: str
    lat: float
    lng: float
    h3_cell: str
    status: DriverStatus
    vehicle_type: str
    last_update: float
    target_lat: Optional[float] = None
    target_lng: Optional[float] = None

    def to_public(self) -> dict:
        return {
            "driver_id": self.driver_id,
            "lat": self.lat,
            "lng": self.lng,
            "h3_cell": self.h3_cell,
            "status": self.status.value,
            "vehicle_type": self.vehicle_type,
            "last_update": self.last_update,
        }


class DriverManager:
    def __init__(self) -> None:
        self.drivers: Dict[str, Driver] = {}
        self.drivers_by_cell: Dict[str, Dict[str, Driver]] = {}
        self._resolution = 9

    def set_resolution(self, resolution: int) -> None:
        self._resolution = resolution
        self.reindex_all()

    def reindex_all(self) -> None:
        self.drivers_by_cell.clear()
        for d in self.drivers.values():
            d.h3_cell = lat_lng_to_cell(d.lat, d.lng, self._resolution)
            self._add_to_cell(d)

    def _add_to_cell(self, driver: Driver) -> None:
        bucket = self.drivers_by_cell.setdefault(driver.h3_cell, {})
        bucket[driver.driver_id] = driver

    def _remove_from_cell(self, driver: Driver) -> None:
        bucket = self.drivers_by_cell.get(driver.h3_cell)
        if bucket and driver.driver_id in bucket:
            del bucket[driver.driver_id]
            if not bucket:
                del self.drivers_by_cell[driver.h3_cell]

    def create_driver(
        self,
        driver_id: str,
        lat: float,
        lng: float,
        resolution: int,
        status: Optional[DriverStatus] = None,
    ) -> Driver:
        cell = lat_lng_to_cell(lat, lng, resolution)
        if status is None:
            roll = random.random()
            if roll < 0.72:
                status = DriverStatus.AVAILABLE
            elif roll < 0.92:
                status = DriverStatus.BUSY
            else:
                status = DriverStatus.OFFLINE
        d = Driver(
            driver_id=driver_id,
            lat=lat,
            lng=lng,
            h3_cell=cell,
            status=status,
            vehicle_type=random.choice(VEHICLE_TYPES),
            last_update=time.time(),
        )
        self.drivers[driver_id] = d
        self._add_to_cell(d)
        return d

    def clear(self) -> None:
        self.drivers.clear()
        self.drivers_by_cell.clear()

    def get(self, driver_id: str) -> Optional[Driver]:
        return self.drivers.get(driver_id)

    def set_status(self, driver_id: str, status: DriverStatus) -> Optional[Driver]:
        d = self.drivers.get(driver_id)
        if not d:
            return None
        d.status = status
        d.last_update = time.time()
        return d

    def update_location(self, driver_id: str, lat: float, lng: float, resolution: int) -> Optional[Driver]:
        d = self.drivers.get(driver_id)
        if not d:
            return None
        new_cell = lat_lng_to_cell(lat, lng, resolution)
        if new_cell != d.h3_cell:
            self._remove_from_cell(d)
            d.h3_cell = new_cell
            self._add_to_cell(d)
        d.lat = lat
        d.lng = lng
        d.last_update = time.time()
        return d

    def drivers_in_cells(self, cell_ids: List[str]) -> List[Driver]:
        result: List[Driver] = []
        seen: Set[str] = set()
        for cid in cell_ids:
            bucket = self.drivers_by_cell.get(cid, {})
            for did, driver in bucket.items():
                if did not in seen:
                    seen.add(did)
                    result.append(driver)
        return result

    def count_in_cell(self, cell_id: str) -> int:
        return len(self.drivers_by_cell.get(cell_id, {}))

    def count_in_cells(self, cell_ids: List[str]) -> int:
        seen: Set[str] = set()
        for cid in cell_ids:
            for did in self.drivers_by_cell.get(cid, {}):
                seen.add(did)
        return len(seen)

    def all_drivers_list(self) -> List[dict]:
        return [d.to_public() for d in self.drivers.values()]

    def snapshot_for_ws(self, limit: Optional[int] = None) -> List[dict]:
        items = list(self.drivers.values())
        if limit is not None and len(items) > limit:
            random.shuffle(items)
            items = items[:limit]
        return [d.to_public() for d in items]