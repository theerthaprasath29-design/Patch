/* Patch theme engine: light/dark toggle + gradient colour picker. Persists in localStorage, syncs across frames/tabs. */
(() => {
  const K = { theme: "patch_theme", g1: "patch_m3_g1", g2: "patch_m3_g2" };
  const DEFAULTS = { g1: "#6750a4", g2: "#7d5260" };
  const PRESETS = [
    { name: "Baseline", g1: "#6750a4", g2: "#7d5260" },
    { name: "Teal", g1: "#006a6a", g2: "#4a6267" },
    { name: "Ocean", g1: "#0b57d0", g2: "#00639b" },
    { name: "Forest", g1: "#2e7d32", g2: "#6b5e00" },
    { name: "Coral", g1: "#c0392b", g2: "#e68a00" },
    { name: "Orchid", g1: "#a8268f", g2: "#5e5cdc" },
  ];
  const root = document.documentElement;
  const hex = (v, d) => (/^#[0-9a-f]{6}$/i.test(v || "") ? v : d);

  function read() {
    let theme = localStorage.getItem(K.theme);
    if (theme !== "light" && theme !== "dark") {
      theme = window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    }
    return {
      theme,
      g1: hex(localStorage.getItem(K.g1), DEFAULTS.g1),
      g2: hex(localStorage.getItem(K.g2), DEFAULTS.g2),
    };
  }

  function apply() {
    const s = read();
    root.setAttribute("data-theme", s.theme);
    root.style.setProperty("--g1", s.g1);
    root.style.setProperty("--g2", s.g2);
    syncDock(s);
  }

  function set(patch) {
    for (const [k, v] of Object.entries(patch)) localStorage.setItem(K[k], v);
    apply();
  }

  const api = {
    get: read,
    set,
    toggle: () => set({ theme: read().theme === "dark" ? "light" : "dark" }),
    presets: PRESETS,
  };
  window.patchTheme = api;
  window.addEventListener("storage", (e) => {
    if (Object.values(K).includes(e.key)) apply();
  });

  // ---- Floating dock (top window only) ----
  let dock, panel;
  const SUN = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
  const MOON = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>';
  const PALETTE = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22a10 10 0 1 1 10-10c0 3-2 4-4 4h-2a2 2 0 0 0-1.5 3.3c.9 1 .2 2.7-1.2 2.7z"/><circle cx="7.5" cy="11" r="1"/><circle cx="12" cy="7" r="1"/><circle cx="16.5" cy="11" r="1"/></svg>';

  function syncDock(s) {
    if (!dock) return;
    dock.querySelector("#ptTheme").innerHTML = s.theme === "dark" ? SUN : MOON;
    dock.querySelector("#ptTheme").setAttribute("aria-label", s.theme === "dark" ? "Switch to light mode" : "Switch to dark mode");
    const a = panel.querySelector("#ptG1"), b = panel.querySelector("#ptG2");
    if (a && a.value !== s.g1) a.value = s.g1;
    if (b && b.value !== s.g2) b.value = s.g2;
    panel.querySelectorAll(".pt-preset").forEach((el) => {
      el.classList.toggle("on", el.dataset.g1 === s.g1 && el.dataset.g2 === s.g2);
    });
  }

  function buildDock() {
    if (window.self !== window.top || document.getElementById("patchDock")) return;
    dock = document.createElement("div");
    dock.id = "patchDock";
    dock.innerHTML = `
      <div id="ptPanel" hidden>
        <div class="pt-title">Color</div>
        <div class="pt-presets">${PRESETS.map((p) => `<button type="button" class="pt-preset" title="${p.name}" data-g1="${p.g1}" data-g2="${p.g2}" style="background:linear-gradient(135deg,${p.g1},${p.g2})"></button>`).join("")}</div>
        <div class="pt-row"><label for="ptG1">Start</label><input type="color" id="ptG1"></div>
        <div class="pt-row"><label for="ptG2">End</label><input type="color" id="ptG2"></div>
        <button type="button" id="ptReset" class="pt-reset">Reset</button>
      </div>
      <button type="button" id="ptPalette" aria-label="Theme colour" title="Theme colour">${PALETTE}</button>
      <button type="button" id="ptTheme"></button>`;
    document.body.appendChild(dock);
    panel = dock.querySelector("#ptPanel");
    dock.querySelector("#ptTheme").onclick = api.toggle;
    dock.querySelector("#ptPalette").onclick = () => { panel.hidden = !panel.hidden; };
    dock.querySelector("#ptReset").onclick = () => set({ g1: DEFAULTS.g1, g2: DEFAULTS.g2 });
    panel.querySelectorAll(".pt-preset").forEach((el) => {
      el.onclick = () => set({ g1: el.dataset.g1, g2: el.dataset.g2 });
    });
    panel.querySelector("#ptG1").oninput = (e) => set({ g1: e.target.value });
    panel.querySelector("#ptG2").oninput = (e) => set({ g2: e.target.value });
    document.addEventListener("click", (e) => { if (!dock.contains(e.target)) panel.hidden = true; });
    syncDock(read());
  }

  apply();
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", buildDock);
  else buildDock();
})();
