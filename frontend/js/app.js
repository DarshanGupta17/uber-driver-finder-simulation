document.addEventListener("DOMContentLoaded", () => {
  WsHub.connect();
  LiveSim.init();
  H3Explorer.init();
  SearchComparison.init();

  const tabs = document.querySelectorAll(".pill-tab");
  const panels = {
    live: document.getElementById("panel-live"),
    explorer: document.getElementById("panel-explorer"),
    comparison: document.getElementById("panel-comparison"),
  };
  const headerActions = document.getElementById("live-header-actions");

  tabs.forEach((btn) => {
    btn.addEventListener("click", () => {
      const name = btn.dataset.tab;
      tabs.forEach((b) => {
        b.classList.toggle("active", b === btn);
        b.setAttribute("aria-selected", b === btn ? "true" : "false");
      });
      Object.entries(panels).forEach(([key, panel]) => {
        const on = key === name;
        panel.classList.toggle("active", on);
        panel.hidden = !on;
      });
      headerActions.style.visibility = name === "live" ? "visible" : "hidden";
      setTimeout(() => {
        if (name === "live") LiveSim.invalidate();
        if (name === "explorer") H3Explorer.invalidate();
        if (name === "comparison") SearchComparison.invalidate();
      }, 50);
    });
  });

  document.getElementById("btn-start").addEventListener("click", () => LiveSim.startSim());
  document.getElementById("btn-pause").addEventListener("click", () => LiveSim.pauseSim());
  document.getElementById("btn-reset-sim").addEventListener("click", () => LiveSim.resetSim());
});