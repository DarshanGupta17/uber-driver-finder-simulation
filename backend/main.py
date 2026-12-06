import asyncio
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from driver_manager import DriverManager, DriverStatus
from h3_engine import cell_info, boundary_for_leaflet, lat_lng_to_cell, grid_disk_cells
from matching_engine import (
    ride_state,
    find_nearby_for_ride,
    brute_force_search,
    h3_search,
    start_dispatch,
    next_offer,
    offer_response,
    set_offer_mode,
    dispatch_table,
    auto_respond,
)
from simulation import SimulationService, SimulationConfig
from websocket_manager import WebSocketManager

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

dm = DriverManager()
ws_manager = WebSocketManager()
sim = SimulationService(dm)
dispatch_task: Optional[asyncio.Task] = None
OFFER_TIMEOUT_SEC = 4.0


class StartSimulationBody(BaseModel):
    city: str = "mumbai"
    driver_count: int = Field(500, ge=100, le=10000)
    h3_resolution: int = Field(9, ge=0, le=15)
    k_ring: int = Field(1, ge=0, le=5)
    search_radius_km: float = Field(3.0, gt=0, le=50)


class RideRequestBody(BaseModel):
    lat: float
    lng: float
    h3_resolution: int = 9


class FindDriversBody(BaseModel):
    lat: float
    lng: float
    search_radius_km: float = 3.0
    h3_resolution: int = 9
    k_ring: int = 1


class DispatchBody(BaseModel):
    offer_mode: str = "random"


class OfferResponseBody(BaseModel):
    accept: bool


class ComparisonBody(BaseModel):
    lat: float
    lng: float
    search_radius_km: float = 3.0
    h3_resolution: int = 9
    k_ring: int = 1
    driver_count: int = Field(500, ge=100, le=10000)


app = FastAPI(title="Uber Driver Finder", version="1.0.0")


async def on_driver_batch(updates: list) -> None:
    await ws_manager.broadcast("driver_update", {"drivers": updates})


async def on_metrics(data: dict) -> None:
    await ws_manager.broadcast("simulation_metrics", data)


sim.set_callbacks(on_driver_batch, on_metrics)


async def cancel_dispatch_task() -> None:
    global dispatch_task
    if dispatch_task and not dispatch_task.done():
        dispatch_task.cancel()
        try:
            await dispatch_task
        except asyncio.CancelledError:
            pass
    dispatch_task = None


async def run_dispatch_sequence(offer_mode: str) -> None:
    set_offer_mode(offer_mode)
    try:
        while ride_state.dispatch_active and not ride_state.match_driver_id:
            offer = next_offer(dm, ride_state.offer_mode)
            if not offer:
                await ws_manager.broadcast(
                    "dispatch_result",
                    {"status": ride_state.dispatch_status, "match_driver_id": None},
                )
                break
            await ws_manager.broadcast("dispatch_offer", offer)
            waited = 0.0
            while waited < OFFER_TIMEOUT_SEC and ride_state.current_offer_driver_id == offer["driver_id"]:
                await asyncio.sleep(0.2)
                waited += 0.2
            if ride_state.match_driver_id:
                driver = dm.get(ride_state.match_driver_id)
                await ws_manager.broadcast(
                    "driver_status_update",
                    {"driver_id": ride_state.match_driver_id, "status": "busy"},
                )
                await ws_manager.broadcast(
                    "dispatch_result",
                    {
                        "status": "matched",
                        "match_driver_id": ride_state.match_driver_id,
                        "driver": driver.to_public() if driver else None,
                    },
                )
                break
            if ride_state.current_offer_driver_id == offer["driver_id"]:
                accept = auto_respond(ride_state.offer_mode)
                result = offer_response(dm, accept)
                if accept and ride_state.match_driver_id:
                    driver = dm.get(ride_state.match_driver_id)
                    await ws_manager.broadcast(
                        "driver_status_update",
                        {"driver_id": ride_state.match_driver_id, "status": "busy"},
                    )
                    await ws_manager.broadcast(
                        "dispatch_result",
                        {
                            "status": "matched",
                            "match_driver_id": ride_state.match_driver_id,
                            "driver": driver.to_public() if driver else None,
                        },
                    )
                    break
                await ws_manager.broadcast("dispatch_result", {"status": "offer_rejected", **result})
    except asyncio.CancelledError:
        raise


@app.on_event("startup")
async def startup() -> None:
    sim.generate_drivers()


@app.post("/api/simulation/start")
async def simulation_start(body: StartSimulationBody):
    cfg = SimulationConfig(
        city=body.city,
        driver_count=body.driver_count,
        h3_resolution=body.h3_resolution,
        k_ring=body.k_ring,
        search_radius_km=body.search_radius_km,
    )
    sim.runtime.config = cfg
    if not dm.drivers or len(dm.drivers) != body.driver_count:
        sim.generate_drivers()
    data = await sim.start(cfg)
    await ws_manager.broadcast("simulation_metrics", data)
    return data


@app.post("/api/simulation/pause")
async def simulation_pause():
    data = await sim.pause()
    await ws_manager.broadcast("simulation_metrics", data)
    return data


@app.post("/api/simulation/reset")
async def simulation_reset():
    await cancel_dispatch_task()
    ride_state.reset_ride()
    data = await sim.reset()
    await ws_manager.broadcast("simulation_metrics", data)
    snapshot = dm.snapshot_for_ws(500)
    await ws_manager.broadcast("driver_update", {"drivers": snapshot, "reset": True})
    return data


@app.get("/api/simulation/status")
async def simulation_status():
    return sim.status_dict()


@app.get("/api/drivers")
async def list_drivers(limit: int = 2000, offset: int = 0):
    all_d = dm.all_drivers_list()
    return {"total": len(all_d), "drivers": all_d[offset : offset + limit]}


@app.get("/api/drivers/{driver_id}")
async def get_driver(driver_id: str):
    d = dm.get(driver_id)
    if not d:
        raise HTTPException(404, "Driver not found")
    return d.to_public()


@app.post("/api/ride/request")
async def ride_request(body: RideRequestBody):
    cell = lat_lng_to_cell(body.lat, body.lng, body.h3_resolution)
    ride_state.pickup_lat = body.lat
    ride_state.pickup_lng = body.lng
    ride_state.rider_cell = cell
    return {
        "lat": body.lat,
        "lng": body.lng,
        "h3_cell": cell,
        "resolution": body.h3_resolution,
    }


@app.post("/api/ride/find-drivers")
async def ride_find_drivers(body: FindDriversBody):
    sim.runtime.config.h3_resolution = body.h3_resolution
    sim.runtime.config.k_ring = body.k_ring
    sim.runtime.config.search_radius_km = body.search_radius_km
    dm.set_resolution(body.h3_resolution)
    result = find_nearby_for_ride(
        dm, body.lat, body.lng, body.search_radius_km, body.h3_resolution, body.k_ring
    )
    boundaries = {cid: boundary_for_leaflet(cid) for cid in result["cells_searched"]}
    return {
        **result,
        "cell_boundaries": boundaries,
        "candidates": result["candidates"],
        "dispatch_table": dispatch_table(),
    }


@app.post("/api/ride/dispatch")
async def ride_dispatch(body: DispatchBody):
    global dispatch_task
    await cancel_dispatch_task()
    started = start_dispatch(dm)
    if not started.get("ok"):
        raise HTTPException(400, started.get("reason", "dispatch_failed"))
    set_offer_mode(body.offer_mode)
    if body.offer_mode in ("accept", "reject"):
        offer = next_offer(dm, ride_state.offer_mode)
        if not offer:
            return {"status": ride_state.dispatch_status, "offer": None}
        await ws_manager.broadcast("dispatch_offer", offer)
        accept = body.offer_mode == "accept"
        result = offer_response(dm, accept)
        if accept and ride_state.match_driver_id:
            driver = dm.get(ride_state.match_driver_id)
            await ws_manager.broadcast(
                "driver_status_update",
                {"driver_id": ride_state.match_driver_id, "status": "busy"},
            )
            await ws_manager.broadcast(
                "dispatch_result",
                {
                    "status": "matched",
                    "match_driver_id": ride_state.match_driver_id,
                    "driver": driver.to_public() if driver else None,
                },
            )
        else:
            await ws_manager.broadcast("dispatch_result", {"status": "offer_rejected", **result})
            while ride_state.dispatch_active and not ride_state.match_driver_id:
                offer = next_offer(dm, ride_state.offer_mode)
                if not offer:
                    break
                result = offer_response(dm, body.offer_mode == "accept")
                if ride_state.match_driver_id:
                    driver = dm.get(ride_state.match_driver_id)
                    await ws_manager.broadcast(
                        "driver_status_update",
                        {"driver_id": ride_state.match_driver_id, "status": "busy"},
                    )
                    await ws_manager.broadcast(
                        "dispatch_result",
                        {
                            "status": "matched",
                            "match_driver_id": ride_state.match_driver_id,
                            "driver": driver.to_public() if driver else None,
                        },
                    )
                    break
            if ride_state.dispatch_status == "no_accept":
                await ws_manager.broadcast("dispatch_result", {"status": "no_accept"})
        return {
            "status": ride_state.dispatch_status,
            "dispatch_table": dispatch_table(),
            "match_driver_id": ride_state.match_driver_id,
        }
    dispatch_task = asyncio.create_task(run_dispatch_sequence(body.offer_mode))
    return {
        "status": ride_state.dispatch_status,
        "dispatch_table": dispatch_table(),
        "async": True,
    }


@app.post("/api/ride/offer-response")
async def ride_offer_response(body: OfferResponseBody):
    if not ride_state.current_offer_driver_id:
        raise HTTPException(400, "No active offer")
    ride_state.pending_manual = False
    result = offer_response(dm, body.accept)
    if body.accept and ride_state.match_driver_id:
        await ws_manager.broadcast(
            "driver_status_update",
            {"driver_id": ride_state.match_driver_id, "status": "busy"},
        )
        driver = dm.get(ride_state.match_driver_id)
        await ws_manager.broadcast(
            "dispatch_result",
            {
                "status": "matched",
                "match_driver_id": ride_state.match_driver_id,
                "driver": driver.to_public() if driver else None,
            },
        )
    else:
        await ws_manager.broadcast("dispatch_result", {"status": "offer_rejected", **result})
        if ride_state.dispatch_active:
            global dispatch_task
            dispatch_task = asyncio.create_task(run_dispatch_sequence(ride_state.offer_mode.value))
    return {
        **result,
        "dispatch_status": ride_state.dispatch_status,
        "dispatch_table": dispatch_table(),
    }


@app.post("/api/ride/reset")
async def ride_reset():
    await cancel_dispatch_task()
    ride_state.reset_ride()
    return {"ok": True}


@app.get("/api/h3/cell")
async def h3_cell(lat: float, lng: float, resolution: int = 9):
    info = cell_info(lat, lng, resolution, 0)
    return {
        **info,
        "boundary": boundary_for_leaflet(info["cell_id"]),
    }


@app.get("/api/h3/neighbors")
async def h3_neighbors(lat: float, lng: float, resolution: int = 9, k: int = 1):
    info = cell_info(lat, lng, resolution, k)
    boundaries = {cid: boundary_for_leaflet(cid) for cid in info["disk_cells"]}
    driver_count_selected = dm.count_in_cell(info["cell_id"])
    driver_count_neighbors = dm.count_in_cells(info["neighbor_cells"])
    return {
        **info,
        "boundaries": boundaries,
        "drivers_in_cell": driver_count_selected,
        "drivers_in_neighbors": driver_count_neighbors,
    }


@app.get("/api/h3/boundary")
async def h3_boundary(cell_id: str):
    return {"cell_id": cell_id, "boundary": boundary_for_leaflet(cell_id)}


@app.post("/api/comparison/run")
async def comparison_run(body: ComparisonBody):
    if len(dm.drivers) != body.driver_count:
        sim.runtime.config.driver_count = body.driver_count
        sim.generate_drivers()
    dm.set_resolution(body.h3_resolution)
    bf = brute_force_search(dm, body.lat, body.lng, body.search_radius_km)
    h3r = h3_search(
        dm, body.lat, body.lng, body.search_radius_km, body.h3_resolution, body.k_ring
    )
    bf_ids = {c["driver_id"] for c in bf["candidates"]}
    h3_ids = {c["driver_id"] for c in h3r["candidates"]}
    missing_in_h3 = sorted(bf_ids - h3_ids)
    reduction = 0.0
    if bf["distance_calculations"] > 0:
        reduction = (1 - h3r["distance_calculations"] / bf["distance_calculations"]) * 100
    speedup = None
    if h3r["execution_time_ms"] > 0:
        speedup = bf["execution_time_ms"] / h3r["execution_time_ms"]
    return {
        "brute_force": {
            "total_drivers": bf["total_drivers"],
            "drivers_examined": bf["drivers_examined"],
            "distance_calculations": bf["distance_calculations"],
            "matching_drivers": bf["matching_drivers"],
            "execution_time_ms": round(bf["execution_time_ms"], 4),
        },
        "h3": {
            "total_drivers": h3r["total_drivers"],
            "drivers_examined": h3r["drivers_examined"],
            "distance_calculations": h3r["distance_calculations"],
            "matching_drivers": h3r["matching_drivers"],
            "execution_time_ms": round(h3r["execution_time_ms"], 4),
            "cell_lookups": h3r["cell_lookups"],
        },
        "reduction_percent": round(reduction, 2),
        "speedup": round(speedup, 3) if speedup is not None else None,
        "candidates_match": bf_ids == h3_ids,
        "missing_in_h3": missing_in_h3,
        "k_ring": body.k_ring,
        "resolution": body.h3_resolution,
        "radius_km": body.search_radius_km,
        "note": "Local simulation timings only — not production benchmarks.",
    }


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        await websocket.send_json(
            {
                "type": "simulation_metrics",
                "data": sim.status_dict(),
            }
        )
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
    except Exception:
        await ws_manager.disconnect(websocket)


@app.get("/")
async def index():
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")