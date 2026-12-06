const H3Layers = (() => {
  const styles = {
    rider: { color: "#2c84e0", weight: 2, fillColor: "#dceaf6", fillOpacity: 0.45 },
    neighbor: { color: "#7c44a6", weight: 1, fillColor: "#e7d8ee", fillOpacity: 0.35 },
    candidate: { color: "#2c8c66", weight: 2, fillColor: "#d9eddf", fillOpacity: 0.5 },
    grid: { color: "#bfc1b7", weight: 1, fillColor: "#e5e7e0", fillOpacity: 0.15 },
    selected: { color: "#7c44a6", weight: 2, fillColor: "#e7d8ee", fillOpacity: 0.55 },
  };

  function drawCells(map, layerGroup, boundaries, riderCell, candidateCells, showGrid) {
    layerGroup.clearLayers();
    if (!showGrid || !boundaries) return;
    Object.entries(boundaries).forEach(([cellId, latlngs]) => {
      let style = styles.neighbor;
      if (cellId === riderCell) style = styles.rider;
      if (candidateCells && candidateCells.has(cellId)) style = styles.candidate;
      const poly = L.polygon(latlngs, style);
      poly.bindPopup(`<code style="font-size:11px">${cellId}</code>`);
      layerGroup.addLayer(poly);
    });
  }

  function drawExplorer(map, layerGroup, data, options) {
    layerGroup.clearLayers();
    if (!data || !options.showGrid) return;
    const riderCell = data.cell_id;
    Object.entries(data.boundaries || {}).forEach(([cellId, latlngs]) => {
      let style = styles.grid;
      if (cellId === riderCell) style = styles.selected;
      else if (options.showNeighbors && data.neighbor_cells.includes(cellId)) style = styles.neighbor;
      else if (!options.showNeighbors && cellId !== riderCell) return;
      const poly = L.polygon(latlngs, style);
      poly.bindPopup(`<code style="font-size:11px">${cellId}</code>`);
      layerGroup.addLayer(poly);
    });
  }

  return { drawCells, drawExplorer, styles };
})();