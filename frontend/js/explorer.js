const H3Explorer = (() => {
  let map;
  let layer;
  let point = null;
  let lastData = null;

  function init() {
    map = L.map("map-explorer", { zoomControl: true }).setView([19.076, 72.8777], 12);
    MapTiles.addLightMap(map);
    layer = L.layerGroup().addTo(map);
    map.on("click", async (e) => {
      point = { lat: e.latlng.lat, lng: e.latlng.lng };
      await refresh();
    });

    document.getElementById("exp-resolution").addEventListener("input", (ev) => {
      document.getElementById("exp-res-val").textContent = ev.target.value;
      refresh();
    });
    ["exp-kring", "exp-grid", "exp-neighbors"].forEach((id) => {
      document.getElementById(id).addEventListener("change", () => refresh());
    });
  }

  async function refresh() {
    if (!point) return;
    const resolution = parseInt(document.getElementById("exp-resolution").value, 10);
    const k = parseInt(document.getElementById("exp-kring").value, 10);
    lastData = await API.h3Neighbors(point.lat, point.lng, resolution, k);
    document.getElementById("exp-lat").textContent = point.lat.toFixed(5);
    document.getElementById("exp-lng").textContent = point.lng.toFixed(5);
    document.getElementById("exp-res").textContent = resolution;
    document.getElementById("exp-cell").textContent = lastData.cell_id;
    document.getElementById("exp-center").textContent = `${lastData.center_lat.toFixed(5)}, ${lastData.center_lng.toFixed(5)}`;
    document.getElementById("exp-neighbor-count").textContent = lastData.neighbor_count;
    document.getElementById("exp-drivers-cell").textContent = lastData.drivers_in_cell;
    document.getElementById("exp-drivers-neigh").textContent = lastData.drivers_in_neighbors;
    const opts = {
      showGrid: document.getElementById("exp-grid").checked,
      showNeighbors: document.getElementById("exp-neighbors").checked,
    };
    H3Layers.drawExplorer(map, layer, lastData, opts);
  }

  return { init, invalidate: () => map && map.invalidateSize() };
})();