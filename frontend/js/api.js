const API = {
  async post(path, body) {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body ?? {}),
    });
    if (!res.ok) {
      const text = await res.text();
      throw new Error(text || res.statusText);
    }
    return res.json();
  },
  async get(path) {
    const res = await fetch(path);
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },
  simulationStart(payload) {
    return API.post("/api/simulation/start", payload);
  },
  simulationPause() {
    return API.post("/api/simulation/pause");
  },
  simulationReset() {
    return API.post("/api/simulation/reset");
  },
  simulationStatus() {
    return API.get("/api/simulation/status");
  },
  drivers(limit = 5000) {
    return API.get(`/api/drivers?limit=${limit}`);
  },
  rideRequest(lat, lng, resolution) {
    return API.post("/api/ride/request", { lat, lng, h3_resolution: resolution });
  },
  findDrivers(payload) {
    return API.post("/api/ride/find-drivers", payload);
  },
  dispatch(offerMode) {
    return API.post("/api/ride/dispatch", { offer_mode: offerMode });
  },
  offerResponse(accept) {
    return API.post("/api/ride/offer-response", { accept });
  },
  rideReset() {
    return API.post("/api/ride/reset");
  },
  h3Neighbors(lat, lng, resolution, k) {
    return API.get(
      `/api/h3/neighbors?lat=${lat}&lng=${lng}&resolution=${resolution}&k=${k}`
    );
  },
  comparisonRun(payload) {
    return API.post("/api/comparison/run", payload);
  },
};