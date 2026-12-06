const SearchComparison = (() => {
  let map;
  let marker;
  let chart;

  function init() {
    map = L.map("map-comparison", { zoomControl: false }).setView([19.076, 72.8777], 12);
    MapTiles.addLightMap(map);
    map.on("click", (e) => {
      document.getElementById("cmp-lat").value = e.latlng.lat.toFixed(5);
      document.getElementById("cmp-lng").value = e.latlng.lng.toFixed(5);
      setMarker(e.latlng.lat, e.latlng.lng);
    });
    setMarker(19.076, 72.8777);
    document.getElementById("btn-compare").addEventListener("click", run);
  }

  function setMarker(lat, lng) {
    if (marker) map.removeLayer(marker);
    marker = L.circleMarker([lat, lng], { radius: 8, color: "#2c84e0", fillColor: "#dceaf6", fillOpacity: 0.9 }).addTo(map);
  }

  function renderList(el, obj, extra) {
    el.innerHTML = "";
    Object.entries(obj).forEach(([k, v]) => {
      const li = document.createElement("li");
      li.innerHTML = `<span>${k}</span><strong>${v}</strong>`;
      el.appendChild(li);
    });
    (extra || []).forEach(([k, v]) => {
      const li = document.createElement("li");
      li.innerHTML = `<span>${k}</span><strong>${v}</strong>`;
      el.appendChild(li);
    });
  }

  function updateChart(bf, h3) {
    const ctx = document.getElementById("cmp-chart");
    const labels = ["Drivers examined", "Distance calcs", "Time (ms)"];
    const bfData = [bf.drivers_examined, bf.distance_calculations, bf.execution_time_ms];
    const h3Data = [h3.drivers_examined, h3.distance_calculations, h3.execution_time_ms];
    if (chart) chart.destroy();
    chart = new Chart(ctx, {
      type: "bar",
      data: {
        labels,
        datasets: [
          { label: "Brute force", data: bfData, backgroundColor: "#f7a501" },
          { label: "H3", data: h3Data, backgroundColor: "#2c84e0" },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { font: { family: "IBM Plex Sans", size: 11 } } } },
        scales: {
          x: { ticks: { font: { size: 10 } } },
          y: { beginAtZero: true, ticks: { font: { size: 10 } } },
        },
      },
    });
  }

  async function run() {
    const payload = {
      lat: parseFloat(document.getElementById("cmp-lat").value),
      lng: parseFloat(document.getElementById("cmp-lng").value),
      search_radius_km: parseFloat(document.getElementById("cmp-radius").value),
      h3_resolution: parseInt(document.getElementById("cmp-resolution").value, 10),
      k_ring: parseInt(document.getElementById("cmp-kring").value, 10),
      driver_count: parseInt(document.getElementById("cmp-drivers").value, 10),
    };
    const warn = document.getElementById("cmp-warning");
    warn.textContent = "Running…";
    try {
      const res = await API.comparisonRun(payload);
      renderList(document.getElementById("cmp-bf"), res.brute_force);
      renderList(document.getElementById("cmp-h3"), res.h3, [["Cell lookups", res.h3.cell_lookups]]);
      const summary = {
        "Calc reduction %": res.reduction_percent,
        Speedup: res.speedup != null ? `${res.speedup}×` : "n/a",
        "Candidates match": res.candidates_match ? "Yes" : "No",
      };
      renderList(document.getElementById("cmp-summary"), summary);
      updateChart(res.brute_force, res.h3);
      if (!res.candidates_match && res.missing_in_h3.length) {
        warn.textContent = `K-ring may be too small: ${res.missing_in_h3.length} matches only in brute force. Increase k-ring or resolution.`;
      } else if (!res.candidates_match) {
        warn.textContent = "Result sets differ — check k-ring coverage for this radius.";
      } else {
        warn.textContent = res.note;
      }
    } catch (e) {
      warn.textContent = "Comparison failed";
    }
  }

  return { init, invalidate: () => map && map.invalidateSize() };
})();