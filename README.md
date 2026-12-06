# Uber Driver Finder

An interactive, locally runnable simulation that shows how a ride-hailing platform can use [Uber H3](https://github.com/uber/h3) hexagonal indexing to find nearby drivers quickly.

This is an educational simulation. It does not connect to Uber, and its timings are local measurements, not production benchmarks.

## Run it

You only need [Docker](https://www.docker.com/) with Docker Compose. No local Python, Node.js or API keys are required.

```bash
docker compose up --build
```

Then open:

- App: http://localhost:8000
- API docs (Swagger): http://localhost:8000/docs

To stop it, press `Ctrl+C` or run `docker compose down`.

The compose file mounts `backend/` and `frontend/` as volumes. Frontend changes show up after a browser refresh. Backend changes need a container restart (`docker compose restart`).

### Run without Docker (optional)

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

## What's included

### Live Simulation tab

- Simulated drivers across Mumbai (500, 1,000, 5,000 or 10,000), kept on land and moving gradually.
- Start, Pause and Reset controls, with live position updates over a WebSocket.
- Click the map to place a rider pickup. The panel shows its coordinates and H3 cell.
- **Find Nearby Drivers** runs the real H3 search:
  1. Convert the pickup to an H3 cell (`latlng_to_cell`).
  2. Get surrounding cells (`grid_disk`) for the chosen k-ring.
  3. Read drivers only from those cells in the in-memory `drivers_by_cell` index.
  4. Drop busy and offline drivers.
  5. Compute Haversine distance, filter by search radius and rank by distance.
- The searched hexagons, the search radius and the candidate drivers are highlighted on the map.
- **Dispatch engine:** offers the ride to candidates in ranked order. They accept, reject or time out (random, always accept or always reject), and you can also accept or reject by hand. The driver who accepts becomes Busy and turns green on the map.
- Metrics, a ranked candidate table with simulated ETAs and an activity log.

### H3 Explorer tab

- Click anywhere to see the H3 cell, its real boundary, the cell ID and its centre.
- Resolution slider (0–15), k-ring selector (0–3), and toggles for the grid and neighbours.
- Driver counts for the selected cell and its neighbouring cells.

### Search Comparison tab

- Runs brute-force search and H3 search on the same driver dataset and pickup.
- Reports drivers examined, distance calculations, matches and execution time (`time.perf_counter()`).
- Shows the reduction in distance calculations, the speedup and a Chart.js bar chart.
- Warns you when the k-ring is too small for the radius and H3 search misses drivers that brute force finds.

## Tech stack

- **Backend:** Python, FastAPI, `h3` (official Python bindings), WebSockets, Pydantic
- **Frontend:** HTML, CSS, vanilla JavaScript, Leaflet, OpenStreetMap tiles, Chart.js
- **Infrastructure:** one Docker container, run through Docker Compose

All data is kept in memory. There is no database.

## Project structure

```text
uber-driver/
├── backend/
│   ├── main.py               FastAPI app, REST endpoints, WebSocket, static files
│   ├── simulation.py         Driver generation, movement loop, start/pause/reset
│   ├── driver_manager.py     Driver storage, statuses, drivers_by_cell H3 index
│   ├── h3_engine.py          H3 cell, neighbour and boundary helpers
│   ├── matching_engine.py    H3 and brute-force search, Haversine, dispatch state
│   ├── websocket_manager.py  Client connections and broadcasts
│   ├── land_mask.py          Keeps simulated drivers on land around Mumbai
│   └── requirements.txt
├── frontend/
│   ├── index.html
│   ├── css/styles.css
│   └── js/                   app, api, ws, mapTiles, h3layers, live, explorer, comparison
├── Dockerfile
└── docker-compose.yml
```

## API overview

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/simulation/start` | Start or resume the simulation with a configuration |
| POST | `/api/simulation/pause` | Pause driver movement |
| POST | `/api/simulation/reset` | Regenerate drivers and clear ride state |
| GET | `/api/simulation/status` | Running state and driver counts |
| GET | `/api/drivers` | List drivers (`limit`, `offset`) |
| GET | `/api/drivers/{driver_id}` | Single driver details |
| POST | `/api/ride/request` | Set the pickup and get its H3 cell |
| POST | `/api/ride/find-drivers` | Run the H3 nearby-driver search |
| POST | `/api/ride/dispatch` | Start dispatch (`offer_mode`: random, accept or reject) |
| POST | `/api/ride/offer-response` | Manually accept or reject the active offer |
| POST | `/api/ride/reset` | Clear the ride without resetting the simulation |
| GET | `/api/h3/cell` | H3 cell for a lat/lng and resolution |
| GET | `/api/h3/neighbors` | `grid_disk` cells, boundaries and driver counts |
| GET | `/api/h3/boundary` | Boundary for a cell ID |
| POST | `/api/comparison/run` | Brute force vs H3 comparison |
| WS | `/ws` | Real-time events |

The full request and response schemas are at http://localhost:8000/docs.

### WebSocket events

Every message has the form `{ "type": "...", "data": { ... } }`:

- `driver_update`: batched position changes (only the drivers that moved)
- `driver_status_update`: a driver's status changed, for example to busy after accepting
- `dispatch_offer`: a ride offer was sent to a driver
- `dispatch_result`: an offer was rejected, a driver matched, or no driver accepted
- `simulation_metrics`: running state and available/busy/offline counts

## Notes

- Map tiles come from OpenStreetMap and are styled lighter so driver markers stand out. Please follow the [OSM tile usage policy](https://operations.osmfoundation.org/policies/tiles/) and keep usage local and light.
- ETAs are straight-line distance divided by an average speed. They are not road travel times.
- H3 search returns the same drivers as brute force only when the searched cells fully cover the search radius. A higher resolution or a small k-ring can miss drivers, and the Comparison tab flags when that happens.
