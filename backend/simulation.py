import asyncio
import random
import math
from typing import Optional, Callable, Awaitable, List
from dataclasses import dataclass, field

from driver_manager import DriverManager, DriverStatus
from h3_engine import lat_lng_to_cell
from land_mask import (
    MUMBAI_BOUNDS,
    is_on_land,
    random_land_point,
    random_land_target_near,
    clamp_step_to_land,
)

CITY_PRESETS = {
    "mumbai": MUMBAI_BOUNDS,
}


@dataclass
class SimulationConfig:
    city: str = "mumbai"
    driver_count: int = 500
    h3_resolution: int = 9
    k_ring: int = 1
    search_radius_km: float = 3.0
    update_interval_sec: float = 0.4
    movement_step_km: float = 0.02


@dataclass
class SimulationRuntime:
    running: bool = False
    tick: int = 0
    config: SimulationConfig = field(default_factory=SimulationConfig)
    task: Optional[asyncio.Task] = None


class SimulationService:
    def __init__(self, dm: DriverManager) -> None:
        self.dm = dm
        self.runtime = SimulationRuntime()
        self._on_batch: Optional[Callable[[List[dict]], Awaitable[None]]] = None
        self._on_metrics: Optional[Callable[[dict], Awaitable[None]]] = None

    def set_callbacks(
        self,
        on_batch: Callable[[List[dict]], Awaitable[None]],
        on_metrics: Callable[[dict], Awaitable[None]],
    ) -> None:
        self._on_batch = on_batch
        self._on_metrics = on_metrics

    def bounds(self) -> dict:
        return CITY_PRESETS.get(self.runtime.config.city, MUMBAI_BOUNDS)

    def generate_drivers(self) -> None:
        self.dm.clear()
        cfg = self.runtime.config
        self.dm.set_resolution(cfg.h3_resolution)
        b = self.bounds()
        for i in range(cfg.driver_count):
            lat, lng = random_land_point()
            d = self.dm.create_driver(f"DRV-{i+1:05d}", lat, lng, cfg.h3_resolution)
            tlat, tlng = random_land_target_near(lat, lng)
            d.target_lat = tlat
            d.target_lng = tlng

    async def start(self, config: Optional[SimulationConfig] = None) -> dict:
        if config:
            self.runtime.config = config
        if not self.dm.drivers:
            self.generate_drivers()
        else:
            self.dm.set_resolution(self.runtime.config.h3_resolution)
        if self.runtime.task and not self.runtime.task.done():
            self.runtime.running = True
            return self.status_dict()
        self.runtime.running = True
        self.runtime.task = asyncio.create_task(self._loop())
        return self.status_dict()

    async def pause(self) -> dict:
        self.runtime.running = False
        return self.status_dict()

    async def reset(self) -> dict:
        self.runtime.running = False
        if self.runtime.task:
            self.runtime.task.cancel()
            try:
                await self.runtime.task
            except asyncio.CancelledError:
                pass
            self.runtime.task = None
        self.runtime.tick = 0
        self.generate_drivers()
        return self.status_dict()

    def status_dict(self) -> dict:
        cfg = self.runtime.config
        available = sum(1 for d in self.dm.drivers.values() if d.status == DriverStatus.AVAILABLE)
        busy = sum(1 for d in self.dm.drivers.values() if d.status == DriverStatus.BUSY)
        offline = sum(1 for d in self.dm.drivers.values() if d.status == DriverStatus.OFFLINE)
        b = self.bounds()
        return {
            "running": self.runtime.running,
            "tick": self.runtime.tick,
            "driver_count": len(self.dm.drivers),
            "available": available,
            "busy": busy,
            "offline": offline,
            "config": {
                "city": cfg.city,
                "driver_count": cfg.driver_count,
                "h3_resolution": cfg.h3_resolution,
                "k_ring": cfg.k_ring,
                "search_radius_km": cfg.search_radius_km,
            },
            "bounds": b,
            "center": {
                "lat": (b["lat_min"] + b["lat_max"]) / 2,
                "lng": (b["lng_min"] + b["lng_max"]) / 2,
            },
        }

    async def _loop(self) -> None:
        cfg = self.runtime.config
        while True:
            if self.runtime.running:
                updates = self._tick_movement(cfg)
                self.runtime.tick += 1
                if updates and self._on_batch:
                    await self._on_batch(updates)
                if self._on_metrics and self.runtime.tick % 5 == 0:
                    await self._on_metrics(self.status_dict())
            await asyncio.sleep(cfg.update_interval_sec)

    def _tick_movement(self, cfg: SimulationConfig) -> List[dict]:
        step_deg = cfg.movement_step_km / 111.0
        updates: List[dict] = []
        sample = list(self.dm.drivers.values())
        if len(sample) > 400:
            sample = random.sample(sample, 400)
        for d in sample:
            if d.status == DriverStatus.OFFLINE and random.random() < 0.02:
                d.status = DriverStatus.AVAILABLE
            if d.status == DriverStatus.BUSY:
                if random.random() < 0.03:
                    d.status = DriverStatus.AVAILABLE
                else:
                    continue
            if d.target_lat is None or not is_on_land(d.target_lat, d.target_lng) or self._near(
                d.lat, d.lng, d.target_lat, d.target_lng, 0.0003
            ):
                d.target_lat, d.target_lng = random_land_target_near(d.lat, d.lng)
            new_lat, new_lng = self._step_toward(d.lat, d.lng, d.target_lat, d.target_lng, step_deg)
            new_lat, new_lng = clamp_step_to_land(d.lat, d.lng, new_lat, new_lng)
            if not is_on_land(d.lat, d.lng):
                new_lat, new_lng = random_land_point()
                d.target_lat, d.target_lng = random_land_target_near(new_lat, new_lng)
            old_cell = d.h3_cell
            updated = self.dm.update_location(d.driver_id, new_lat, new_lng, cfg.h3_resolution)
            if updated:
                updates.append(updated.to_public())
                if updated.h3_cell != old_cell:
                    pass
        return updates

    @staticmethod
    def _near(lat1: float, lng1: float, lat2: float, lng2: float, eps: float) -> bool:
        return abs(lat1 - lat2) < eps and abs(lng1 - lng2) < eps

    @staticmethod
    def _step_toward(lat: float, lng: float, tlat: float, tlng: float, step: float) -> tuple:
        dlat = tlat - lat
        dlng = tlng - lng
        dist = math.sqrt(dlat * dlat + dlng * dlng)
        if dist < step:
            return tlat, tlng
        r = step / dist
        return lat + dlat * r, lng + dlng * r