const LiveSim = (() => {
  let map;
  let driverLayer;
  let riderMarker;
  let radiusCircle;
  let h3Layer;
  let driverMarkers = new Map();
  let pickup = null;
  let searchResult = null;
  let candidateIds = new Set();
  let selectedDriverId = null;
  let matchedDriverId = null;
  let animTargets = new Map();
  let labelMinZoom = 0;

  const els = {};

  function driverIcon(driverId, kind) {
    const styles = {
      available: { dot: "#4d4f46", ring: "#bfc1b7" },
      busy: { dot: "#e0950c", ring: "#f7a501" },
      offline: { dot: "#b6b7af", ring: "#dcdfd2" },
      matched: { dot: "#15803d", ring: "#2c8c66" },
      candidate: { dot: "#7c44a6", ring: "#e7d8ee" },
    };
    const s = styles[kind] || styles.available;
    const shortId = driverId.replace("DRV-", "");
    return L.divIcon({
      className: "driver-pin-wrap",
      html: `<div class="driver-pin driver-pin--${kind}">
        <span class="driver-pin-dot" style="background:${s.dot};box-shadow:0 0 0 2px ${s.ring}"></span>
        <span class="driver-pin-label">${shortId}</span>
      </div>`,
      iconSize: [52, 28],
      iconAnchor: [26, 10],
    });
  }

  function iconKind(driverId, status) {
    if (matchedDriverId && driverId === matchedDriverId) return "matched";
    if (candidateIds.has(driverId) && (!matchedDriverId || candidateIds.size > 1)) return "candidate";
    if (status === "busy") return "busy";
    if (status === "offline") return "offline";
    return "available";
  }

  function riderIcon() {
    return L.divIcon({
      className: "rider-pin-wrap",
      html: `<div class="rider-pin"><span class="rider-pin-dot"></span><span class="rider-pin-label">Rider</span></div>`,
      iconSize: [48, 28],
      iconAnchor: [24, 10],
    });
  }

  function applyMarkerStyle(entry) {
    const kind = iconKind(entry.driverId, entry.status);
    entry.marker.setIcon(driverIcon(entry.driverId, kind));
    const el = entry.marker.getElement();
    if (!el) return;
    const showLabel = map.getZoom() >= labelMinZoom;
    el.classList.toggle("driver-pin-wrap--hide-label", !showLabel);
    const dim = candidateIds.size > 0 && !candidateIds.has(entry.driverId) && entry.driverId !== matchedDriverId;
    el.classList.toggle("driver-pin-wrap--dim", dim);
  }

  function refreshAllMarkerStyles() {
    driverMarkers.forEach((entry) => applyMarkerStyle(entry));
  }

  function init() {
    els.statusBadge = document.getElementById("sim-status-badge");
    els.mCells = document.getElementById("m-cells");
    els.mRetrieved = document.getElementById("m-retrieved");
    els.mCandidates = document.getElementById("m-candidates");
    els.mSearchMs = document.getElementById("m-search-ms");
    els.mAvailable = document.getElementById("m-available");
    els.mBusy = document.getElementById("m-busy");
    els.riderLat = document.getElementById("rider-lat");
    els.riderLng = document.getElementById("rider-lng");
    els.riderCell = document.getElementById("rider-cell");
    els.btnFind = document.getElementById("btn-find");
    els.btnDispatch = document.getElementById("btn-dispatch");
    els.btnAccept = document.getElementById("btn-accept");
    els.btnReject = document.getElementById("btn-reject");
    els.dispatchState = document.getElementById("dispatch-state");
    els.log = document.getElementById("activity-log");
    els.tableBody = document.querySelector("#candidates-table tbody");

    map = L.map("map-live", {
      zoomControl: true,
      attributionControl: true,
      preferCanvas: true,
    }).setView([19.076, 72.8777], 12);
    MapTiles.addLightMap(map);
    driverLayer = L.layerGroup().addTo(map);
    h3Layer = L.layerGroup().addTo(map);

    map.on("zoomend", refreshAllMarkerStyles);
    map.on("click", onMapClick);

    document.getElementById("btn-find").addEventListener("click", onFind);
    document.getElementById("btn-reset-ride").addEventListener("click", onResetRide);
    document.getElementById("btn-dispatch").addEventListener("click", onDispatch);
    document.getElementById("btn-accept").addEventListener("click", () => manualOffer(true));
    document.getElementById("btn-reject").addEventListener("click", () => manualOffer(false));

    WsHub.on("driver_update", onDriverBatch);
    WsHub.on("driver_status_update", onStatusUpdate);
    WsHub.on("simulation_metrics", onMetrics);
    WsHub.on("dispatch_offer", onDispatchOffer);
    WsHub.on("dispatch_result", onDispatchResult);

    requestAnimationFrame(tickAnimate);
    loadInitialDrivers();
  }

  async function loadInitialDrivers() {
    try {
      const data = await API.drivers(8000);
      ingestDrivers(data.drivers, true);
      const st = await API.simulationStatus();
      onMetrics(st);
    } catch (e) {
      logEntry("Failed to load drivers");
    }
  }

  function config() {
    return {
      driver_count: parseInt(document.getElementById("cfg-drivers").value, 10),
      h3_resolution: parseInt(document.getElementById("cfg-resolution").value, 10),
      k_ring: parseInt(document.getElementById("cfg-kring").value, 10),
      search_radius_km: parseFloat(document.getElementById("cfg-radius").value),
    };
  }

  function onMapClick(e) {
    setPickup(e.latlng.lat, e.latlng.lng);
  }

  async function setPickup(lat, lng) {
    pickup = { lat, lng };
    const res = parseInt(document.getElementById("cfg-resolution").value, 10);
    const rr = await API.rideRequest(lat, lng, res);
    els.riderLat.textContent = lat.toFixed(5);
    els.riderLng.textContent = lng.toFixed(5);
    els.riderCell.textContent = rr.h3_cell;
    els.btnFind.disabled = false;
    if (!riderMarker) {
      riderMarker = L.marker([lat, lng], { icon: riderIcon(), zIndexOffset: 1000 }).addTo(map);
    } else {
      riderMarker.setLatLng([lat, lng]);
    }
    logEntry(`Pickup set at ${lat.toFixed(4)}, ${lng.toFixed(4)}`);
  }

  async function onFind() {
    if (!pickup) return;
    const cfg = config();
    els.btnFind.disabled = true;
    try {
      searchResult = await API.findDrivers({
        lat: pickup.lat,
        lng: pickup.lng,
        search_radius_km: cfg.search_radius_km,
        h3_resolution: cfg.h3_resolution,
        k_ring: cfg.k_ring,
      });
      candidateIds = new Set(searchResult.candidates.map((c) => c.driver_id));
      matchedDriverId = null;
      updateMetrics(searchResult);
      renderTable(searchResult.candidates);
      paintH3(searchResult);
      paintRadius(cfg.search_radius_km);
      refreshAllMarkerStyles();
      els.btnDispatch.disabled = searchResult.candidates.length === 0;
      els.dispatchState.textContent = `${searchResult.matching_drivers} candidates within ${cfg.search_radius_km} km`;
      els.dispatchState.className = "banner banner-tip";
      logEntry(
        `H3 search: ${searchResult.cell_lookups} cells, ${searchResult.total_drivers_retrieved} retrieved, ${searchResult.execution_time_ms.toFixed(2)} ms`
      );
    } catch (e) {
      logEntry("Search failed");
    } finally {
      els.btnFind.disabled = false;
    }
  }

  function paintH3(result) {
    const show = document.getElementById("cfg-h3-grid").checked;
    const candCells = new Set();
    result.candidates.forEach((c) => candCells.add(c.h3_cell));
    H3Layers.drawCells(map, h3Layer, result.cell_boundaries, result.rider_cell, candCells, show);
  }

  function paintRadius(km) {
    if (!pickup) return;
    if (radiusCircle) map.removeLayer(radiusCircle);
    radiusCircle = L.circle([pickup.lat, pickup.lng], {
      radius: km * 1000,
      color: "#2c84e0",
      weight: 1,
      fill: false,
      dashArray: "4 4",
    }).addTo(map);
  }

  function updateMetrics(r) {
    els.mCells.textContent = r.cell_lookups ?? "—";
    els.mRetrieved.textContent = r.total_drivers_retrieved ?? "—";
    els.mCandidates.textContent = r.matching_drivers ?? "—";
    els.mSearchMs.textContent = r.execution_time_ms != null ? r.execution_time_ms.toFixed(2) : "—";
  }

  function onMetrics(m) {
    els.mAvailable.textContent = m.available ?? "—";
    els.mBusy.textContent = m.busy ?? "—";
    const badge = els.statusBadge;
    badge.textContent = m.running ? "Running" : "Paused";
    badge.classList.toggle("running", !!m.running);
  }

  function ingestDrivers(list, reset) {
    if (reset) {
      driverLayer.clearLayers();
      driverMarkers.clear();
      animTargets.clear();
    }
    list.forEach((d) => upsertDriver(d, reset));
    refreshAllMarkerStyles();
  }

  function upsertDriver(d, instant) {
    let entry = driverMarkers.get(d.driver_id);
    if (!entry) {
      const marker = L.marker([d.lat, d.lng], {
        icon: driverIcon(d.driver_id, iconKind(d.driver_id, d.status)),
      });
      marker.driverId = d.driver_id;
      marker.on("click", () => {
        selectedDriverId = d.driver_id;
        renderTable(searchResult ? searchResult.candidates : []);
        refreshAllMarkerStyles();
      });
      driverLayer.addLayer(marker);
      entry = { marker, status: d.status, driverId: d.driver_id };
      driverMarkers.set(d.driver_id, entry);
      if (!instant) animTargets.set(d.driver_id, { lat: d.lat, lng: d.lng, start: performance.now() });
      else marker.setLatLng([d.lat, d.lng]);
      applyMarkerStyle(entry);
      return;
    }
    entry.status = d.status;
    const ll = entry.marker.getLatLng();
    if (Math.abs(ll.lat - d.lat) > 1e-6 || Math.abs(ll.lng - d.lng) > 1e-6) {
      animTargets.set(d.driver_id, {
        from: { lat: ll.lat, lng: ll.lng },
        lat: d.lat,
        lng: d.lng,
        start: performance.now(),
      });
    }
    applyMarkerStyle(entry);
  }

  function tickAnimate() {
    const now = performance.now();
    const duration = 380;
    animTargets.forEach((t, id) => {
      const entry = driverMarkers.get(id);
      if (!entry) return;
      const p = Math.min(1, (now - t.start) / duration);
      const lat = t.from ? t.from.lat + (t.lat - t.from.lat) * p : t.lat;
      const lng = t.from ? t.from.lng + (t.lng - t.from.lng) * p : t.lng;
      entry.marker.setLatLng([lat, lng]);
      if (p >= 1) animTargets.delete(id);
    });
    requestAnimationFrame(tickAnimate);
  }

  function onDriverBatch(data) {
    if (data.reset) ingestDrivers(data.drivers, true);
    else ingestDrivers(data.drivers, false);
  }

  function onStatusUpdate(data) {
    const entry = driverMarkers.get(data.driver_id);
    if (entry) {
      entry.status = data.status;
      applyMarkerStyle(entry);
    }
  }

  function renderTable(candidates) {
    els.tableBody.innerHTML = "";
    (candidates || []).forEach((c) => {
      const tr = document.createElement("tr");
      if (matchedDriverId === c.driver_id || candidateIds.has(c.driver_id)) tr.classList.add("row-selected");
      if (candidateIds.size && !candidateIds.has(c.driver_id) && c.driver_id !== matchedDriverId)
        tr.classList.add("row-dim");
      tr.innerHTML = `
        <td>${c.driver_id}</td>
        <td>${c.distance_km}</td>
        <td>${c.vehicle_type}</td>
        <td>${c.status}</td>
        <td>${c.eta_minutes} min</td>
        <td>${c.dispatch_status}</td>`;
      els.tableBody.appendChild(tr);
    });
  }

  async function onDispatch() {
    const mode = document.getElementById("cfg-offer-mode").value;
    els.btnDispatch.disabled = true;
    try {
      await API.dispatch(mode);
      logEntry("Dispatch started");
    } catch (e) {
      logEntry("Dispatch failed");
      els.btnDispatch.disabled = false;
    }
  }

  function onDispatchOffer(offer) {
    els.btnAccept.disabled = false;
    els.btnReject.disabled = false;
    selectedDriverId = offer.driver_id;
    els.dispatchState.textContent = `Offer sent to ${offer.driver_id} (${offer.distance_km} km)`;
    els.dispatchState.className = "banner banner-warn";
    logEntry(`Offer → ${offer.driver_id}`);
    if (searchResult) {
      searchResult.candidates.forEach((c) => {
        if (c.driver_id === offer.driver_id) c.dispatch_status = "offered";
      });
      renderTable(searchResult.candidates);
    }
    refreshAllMarkerStyles();
  }

  function onDispatchResult(data) {
    els.btnAccept.disabled = true;
    els.btnReject.disabled = true;
    if (data.status === "matched") {
      matchedDriverId = data.match_driver_id;
      selectedDriverId = matchedDriverId;
      els.dispatchState.textContent = `Matched ${data.match_driver_id}`;
      els.dispatchState.className = "banner banner-success";
      logEntry(`Accepted by ${data.match_driver_id}`);
      refreshAllMarkerStyles();
      if (searchResult) renderTable(searchResult.candidates);
    } else if (data.status === "no_accept") {
      els.dispatchState.textContent = "No driver accepted";
      els.dispatchState.className = "banner banner-error";
      logEntry("No driver accepted");
      els.btnDispatch.disabled = false;
    } else {
      logEntry(`Offer outcome: ${data.outcome || data.status}`);
      if (searchResult) renderTable(searchResult.candidates);
      refreshAllMarkerStyles();
    }
  }

  async function manualOffer(accept) {
    try {
      await API.offerResponse(accept);
    } catch (e) {
      logEntry("No active offer");
    }
  }

  async function onResetRide() {
    await API.rideReset();
    pickup = null;
    searchResult = null;
    candidateIds.clear();
    matchedDriverId = null;
    selectedDriverId = null;
    h3Layer.clearLayers();
    if (radiusCircle) {
      map.removeLayer(radiusCircle);
      radiusCircle = null;
    }
    if (riderMarker) {
      map.removeLayer(riderMarker);
      riderMarker = null;
    }
    els.riderLat.textContent = "—";
    els.riderLng.textContent = "—";
    els.riderCell.textContent = "—";
    els.btnFind.disabled = true;
    els.btnDispatch.disabled = true;
    els.tableBody.innerHTML = "";
    els.dispatchState.textContent = "Select pickup and find drivers";
    els.dispatchState.className = "banner banner-tip";
    refreshAllMarkerStyles();
    logEntry("Ride reset");
  }

  function logEntry(text) {
    const li = document.createElement("li");
    li.textContent = `${new Date().toLocaleTimeString()} — ${text}`;
    els.log.prepend(li);
    while (els.log.children.length > 40) els.log.removeChild(els.log.lastChild);
  }

  async function startSim() {
    const cfg = config();
    const data = await API.simulationStart({ city: "mumbai", ...cfg });
    onMetrics(data);
    const drivers = await API.drivers(Math.min(cfg.driver_count, 10000));
    ingestDrivers(drivers.drivers, true);
    logEntry(`Simulation started (${cfg.driver_count} drivers)`);
  }

  async function pauseSim() {
    const data = await API.simulationPause();
    onMetrics(data);
    logEntry("Simulation paused");
  }

  async function resetSim() {
    await API.simulationReset();
    await loadInitialDrivers();
    await onResetRide();
    logEntry("Simulation reset");
  }

  return { init, startSim, pauseSim, resetSim, invalidate: () => map && map.invalidateSize() };
})();