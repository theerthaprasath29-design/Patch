/* 3D Anywhere-on-Earth Globe Picker for Patch (powered by globe.gl) */
(function () {
  const WORLD_CITIES = [
    { name: "Austin, TX", lat: 30.2672, lng: -97.7431, pop: 979882 },
    { name: "Chicago, IL", lat: 41.8781, lng: -87.6298, pop: 2665039 },
    { name: "Denver, CO", lat: 39.7392, lng: -104.9903, pop: 713252 },
    { name: "Seattle, WA", lat: 47.6062, lng: -122.3321, pop: 749256 },
    { name: "New York, NY", lat: 40.7128, lng: -74.006, pop: 8335897 },
    { name: "San Francisco, CA", lat: 37.7749, lng: -122.4194, pop: 808437 },
    { name: "Los Angeles, CA", lat: 34.0522, lng: -118.2437, pop: 3822238 },
    { name: "Boston, MA", lat: 42.3601, lng: -71.0589, pop: 650706 },
    { name: "Miami, FL", lat: 25.7617, lng: -80.1918, pop: 449514 },
    { name: "Atlanta, GA", lat: 33.749, lng: -84.388, pop: 499127 },
    { name: "Philadelphia, PA", lat: 39.9526, lng: -75.1652, pop: 1567258 },
    { name: "Pittsburgh, PA", lat: 40.4406, lng: -79.9959, pop: 302971 },
    { name: "Toronto, Canada", lat: 43.6532, lng: -79.3832, pop: 2794356 },
    { name: "Vancouver, Canada", lat: 49.2827, lng: -123.1207, pop: 662248 },
    { name: "Mexico City, Mexico", lat: 19.4326, lng: -99.1332, pop: 9209944 },
    { name: "Sao Paulo, Brazil", lat: -23.5505, lng: -46.6333, pop: 12325232 },
    { name: "Buenos Aires, Argentina", lat: -34.6037, lng: -58.3816, pop: 3120612 },
    { name: "London, UK", lat: 51.5072, lng: -0.1276, pop: 8982000 },
    { name: "Paris, France", lat: 48.8566, lng: 2.3522, pop: 2161000 },
    { name: "Berlin, Germany", lat: 52.52, lng: 13.405, pop: 3645000 },
    { name: "Madrid, Spain", lat: 40.4168, lng: -3.7038, pop: 3223000 },
    { name: "Rome, Italy", lat: 41.9028, lng: 12.4964, pop: 2873000 },
    { name: "Amsterdam, Netherlands", lat: 52.3676, lng: 4.9041, pop: 872680 },
    { name: "Stockholm, Sweden", lat: 59.3293, lng: 18.0686, pop: 975551 },
    { name: "Cairo, Egypt", lat: 30.0444, lng: 31.2357, pop: 10100000 },
    { name: "Lagos, Nigeria", lat: 6.5244, lng: 3.3792, pop: 15388000 },
    { name: "Nairobi, Kenya", lat: -1.2921, lng: 36.8219, pop: 4397073 },
    { name: "Dubai, UAE", lat: 25.2048, lng: 55.2708, pop: 3490000 },
    { name: "Mumbai, India", lat: 19.076, lng: 72.8777, pop: 12442373 },
    { name: "Bengaluru, India", lat: 12.9716, lng: 77.5946, pop: 8443675 },
    { name: "Singapore", lat: 1.3521, lng: 103.8198, pop: 5637000 },
    { name: "Tokyo, Japan", lat: 35.6762, lng: 139.6503, pop: 13960000 },
    { name: "Seoul, South Korea", lat: 37.5665, lng: 126.978, pop: 9776000 },
    { name: "Sydney, Australia", lat: -33.8688, lng: 151.2093, pop: 5312000 },
    { name: "Melbourne, Australia", lat: -37.8136, lng: 144.9631, pop: 5078000 },
  ];

  let globeInstance = null;
  let pendingLocation = "";
  let pendingCoords = { lat: 30.2672, lng: -97.7431 };
  let globeScriptPromise = null;
  let searchDebounce = null;
  let isGeocoding = false;

  function loadGlobeScript() {
    if (window.Globe) return Promise.resolve();
    if (globeScriptPromise) return globeScriptPromise;

    globeScriptPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://unpkg.com/globe.gl";
      script.async = true;
      script.onload = () => resolve();
      script.onerror = () => reject(new Error("Failed to load globe.gl"));
      document.head.appendChild(script);
    });
    return globeScriptPromise;
  }

  function injectStyles() {
    if (document.getElementById("patch-globe-styles")) return;
    const style = document.createElement("style");
    style.id = "patch-globe-styles";
    style.textContent = `
      .patch-globe-overlay {
        position: fixed;
        inset: 0;
        z-index: 9999;
        background: rgba(2, 6, 23, 0.80);
        backdrop-filter: blur(12px);
        -webkit-backdrop-filter: blur(12px);
        display: none;
        align-items: center;
        justify-content: center;
        padding: 20px;
      }
      .patch-globe-overlay.open {
        display: flex;
      }
      .patch-globe-modal {
        width: min(960px, 100%);
        border-radius: 22px;
        background: #050a18;
        color: #f8fafc;
        border: 1px solid rgba(255, 255, 255, 0.16);
        box-shadow: 0 24px 64px rgba(0, 0, 0, 0.65);
        overflow: hidden;
        display: flex;
        flex-direction: column;
      }
      .patch-globe-top {
        padding: 15px 20px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px;
        border-bottom: 1px solid rgba(255, 255, 255, 0.12);
        background: rgba(15, 23, 42, 0.96);
        position: relative;
        z-index: 20;
      }
      .patch-globe-top h3 {
        margin: 0;
        font-size: 1.05rem;
        font-weight: 700;
      }
      .patch-globe-top p {
        margin: 2px 0 0;
        font-size: 0.8rem;
        color: #94a3b8;
      }
      .patch-globe-search-wrap {
        position: relative;
        display: flex;
        gap: 8px;
        align-items: center;
        flex-wrap: wrap;
      }
      .patch-globe-input {
        background: rgba(30, 41, 59, 0.95);
        border: 1px solid rgba(255, 255, 255, 0.22);
        color: #f8fafc;
        border-radius: 10px;
        padding: 8px 12px;
        font-size: 0.88rem;
        width: 280px;
        max-width: 100%;
        outline: none;
      }
      .patch-globe-input:focus {
        border-color: #38bdf8;
      }
      .patch-globe-results {
        position: absolute;
        top: calc(100% + 6px);
        left: 0;
        width: min(380px, 90vw);
        background: #0f172a;
        border: 1px solid rgba(255, 255, 255, 0.18);
        border-radius: 12px;
        box-shadow: 0 16px 36px rgba(0, 0, 0, 0.65);
        overflow: hidden;
        display: none;
        z-index: 30;
      }
      .patch-globe-results.open {
        display: block;
      }
      .patch-globe-result-item {
        padding: 9px 13px;
        font-size: 0.84rem;
        color: #e2e8f0;
        cursor: pointer;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08);
      }
      .patch-globe-result-item:last-child {
        border-bottom: none;
      }
      .patch-globe-result-item:hover {
        background: rgba(56, 189, 248, 0.22);
        color: #ffffff;
      }
      .patch-globe-result-sub {
        display: block;
        font-size: 0.75rem;
        color: #94a3b8;
        margin-top: 2px;
      }
      .patch-globe-btn {
        cursor: pointer;
        border-radius: 10px;
        padding: 8px 13px;
        font-size: 0.85rem;
        font-weight: 600;
        border: 1px solid rgba(255, 255, 255, 0.18);
        background: rgba(30, 41, 59, 0.85);
        color: #f8fafc;
      }
      .patch-globe-btn:hover {
        background: rgba(51, 65, 85, 0.95);
      }
      .patch-globe-btn.primary {
        background: #38bdf8;
        color: #0f172a;
        border-color: #38bdf8;
      }
      .patch-globe-btn.primary:hover {
        background: #7dd3fc;
      }
      .patch-globe-btn:disabled {
        opacity: 0.55;
        cursor: wait;
      }
      .patch-globe-stage {
        position: relative;
        width: 100%;
        height: 490px;
        background: radial-gradient(circle at center, #0b1630 0%, #02050e 100%);
        overflow: hidden;
      }
      .patch-globe-canvas {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
      }
      .patch-globe-hint-pill {
        position: absolute;
        bottom: 14px;
        left: 14px;
        z-index: 12;
        padding: 6px 12px;
        border-radius: 999px;
        font-size: 0.77rem;
        font-weight: 600;
        background: rgba(15, 23, 42, 0.86);
        color: #f1f5f9;
        border: 1px solid rgba(255, 255, 255, 0.16);
        pointer-events: none;
      }
      .patch-globe-bottom {
        padding: 14px 20px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px;
        border-top: 1px solid rgba(255, 255, 255, 0.12);
        background: rgba(15, 23, 42, 0.96);
        position: relative;
        z-index: 20;
      }
      .patch-globe-status {
        font-size: 0.88rem;
        color: #cbd5e1;
      }
      .patch-globe-status strong {
        color: #38bdf8;
      }
      .patch-globe-coords {
        font-size: 0.78rem;
        color: #94a3b8;
        margin-left: 6px;
      }
    `;
    document.head.appendChild(style);
  }

  function ensureModal() {
    injectStyles();
    let overlay = document.getElementById("patchGlobeOverlay");
    if (overlay) return overlay;

    overlay = document.createElement("div");
    overlay.id = "patchGlobeOverlay";
    overlay.className = "patch-globe-overlay";
    overlay.innerHTML = `
      <div class="patch-globe-modal" role="dialog" aria-modal="true" aria-label="Choose any place on Earth">
        <div class="patch-globe-top">
          <div>
            <h3>Pick Any Place on Earth</h3>
            <p>Click any city label or anywhere on the globe, or search any town, neighborhood, or campus</p>
          </div>
          <div class="patch-globe-search-wrap">
            <input
              id="patchGlobeSearch"
              class="patch-globe-input"
              type="text"
              autocomplete="off"
              placeholder="Search any town, neighborhood, campus, zip..."
            />
            <div id="patchGlobeResults" class="patch-globe-results"></div>
            <button type="button" id="patchGlobeSearchBtn" class="patch-globe-btn">Search</button>
            <button type="button" id="patchGlobeCloseBtn" class="patch-globe-btn">&times; Close</button>
          </div>
        </div>
        <div class="patch-globe-stage">
          <div id="patchGlobeCanvas" class="patch-globe-canvas"></div>
          <div class="patch-globe-hint-pill">Drag to rotate &bull; Scroll to zoom &bull; Click any city or spot on Earth to pin</div>
        </div>
        <div class="patch-globe-bottom">
          <div id="patchGlobeStatus" class="patch-globe-status">
            Selected: <strong>${localStorage.getItem("patch_selected_location") || "Austin, TX"}</strong>
          </div>
          <div style="display:flex; gap:8px;">
            <button type="button" id="patchGlobeUseBtn" class="patch-globe-btn primary">Explore This Place &rarr;</button>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);

    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) closeModal();
    });
    document.getElementById("patchGlobeCloseBtn").addEventListener("click", closeModal);
    document.getElementById("patchGlobeUseBtn").addEventListener("click", confirmSelection);
    document.getElementById("patchGlobeSearchBtn").addEventListener("click", () => runPlaceSearch(true));

    const searchInput = document.getElementById("patchGlobeSearch");
    searchInput.addEventListener("input", () => {
      clearTimeout(searchDebounce);
      searchDebounce = setTimeout(() => runPlaceSearch(false), 320);
    });
    searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runPlaceSearch(true);
      }
    });

    return overlay;
  }

  function closeModal() {
    const overlay = document.getElementById("patchGlobeOverlay");
    if (overlay) overlay.classList.remove("open");
    const resultsEl = document.getElementById("patchGlobeResults");
    if (resultsEl) resultsEl.classList.remove("open");
  }

  function updatePinVisual(placeLabel, lat, lng, moveCamera = true) {
    pendingLocation = placeLabel;
    pendingCoords = { lat, lng };

    const statusEl = document.getElementById("patchGlobeStatus");
    if (statusEl) {
      statusEl.innerHTML = `Selected: <strong>${escapeHtml(placeLabel)}</strong> <span class="patch-globe-coords">(${lat.toFixed(4)}°, ${lng.toFixed(4)}°)</span>`;
    }

    if (globeInstance) {
      const pinData = [{ lat, lng, label: placeLabel }];
      globeInstance.pointsData(pinData).ringsData(pinData);
      if (moveCamera) {
        const currentAlt = globeInstance.pointOfView().altitude || 1.6;
        const targetAlt = Math.min(currentAlt, 0.85);
        globeInstance.pointOfView({ lat, lng, altitude: targetAlt }, 800);
      }
    }
  }

  function abbreviateUsState(stateName) {
    const map = {
      Alabama: "AL", Alaska: "AK", Arizona: "AZ", Arkansas: "AR", California: "CA",
      Colorado: "CO", Connecticut: "CT", Delaware: "DE", Florida: "FL", Georgia: "GA",
      Hawaii: "HI", Idaho: "ID", Illinois: "IL", Indiana: "IN", Iowa: "IA",
      Kansas: "KS", Kentucky: "KY", Louisiana: "LA", Maine: "ME", Maryland: "MD",
      Massachusetts: "MA", Michigan: "MI", Minnesota: "MN", Mississippi: "MS", Missouri: "MO",
      Montana: "MT", Nebraska: "NE", Nevada: "NV", "New Hampshire": "NH", "New Jersey": "NJ",
      "New Mexico": "NM", "New York": "NY", "North Carolina": "NC", "North Dakota": "ND",
      Ohio: "OH", Oklahoma: "OK", Oregon: "OR", Pennsylvania: "PA", "Rhode Island": "RI",
      "South Carolina": "SC", "South Dakota": "SD", Tennessee: "TN", Texas: "TX", Utah: "UT",
      Vermont: "VT", Virginia: "VA", Washington: "WA", "West Virginia": "WV",
      Wisconsin: "WI", Wyoming: "WY", "District of Columbia": "DC",
    };
    return map[stateName] || stateName;
  }

  function formatReverseAddress(addr, displayName, lat, lng) {
    if (!addr) {
      return displayName ? displayName.split(",").slice(0, 2).join(",").trim() : `Pin (${lat.toFixed(3)}, ${lng.toFixed(3)})`;
    }

    const locality =
      addr.neighbourhood ||
      addr.suburb ||
      addr.village ||
      addr.town ||
      addr.hamlet ||
      addr.city_district ||
      addr.city ||
      addr.municipality ||
      addr.county ||
      addr.state_district ||
      addr.island ||
      addr.archipelago ||
      addr.region;

    const parentCity = addr.city || addr.town || addr.county;
    const stateOrCountry =
      addr.country_code === "us" && addr.state
        ? abbreviateUsState(addr.state)
        : addr.state || addr.country;

    const parts = [];
    if (locality) parts.push(locality);
    if (parentCity && parentCity !== locality) parts.push(parentCity);
    if (stateOrCountry && stateOrCountry !== locality && stateOrCountry !== parentCity) {
      parts.push(stateOrCountry);
    }

    if (parts.length) {
      return parts.slice(0, 2).join(", ");
    }
    if (displayName) {
      return displayName.split(",").slice(0, 2).join(",").trim();
    }
    return `Pin (${lat.toFixed(3)}, ${lng.toFixed(3)})`;
  }

  async function reverseGeocodeAnyPlace(lat, lng, moveCamera = false) {
    isGeocoding = true;
    const useBtn = document.getElementById("patchGlobeUseBtn");
    if (useBtn) useBtn.disabled = true;

    const fallbackCoordLabel = `Pin (${lat.toFixed(2)}, ${lng.toFixed(2)})`;
    updatePinVisual(fallbackCoordLabel, lat, lng, moveCamera);
    const statusEl = document.getElementById("patchGlobeStatus");
    if (statusEl) {
      statusEl.innerHTML = `Finding place name at (${lat.toFixed(3)}°, ${lng.toFixed(3)}°)...`;
    }

    try {
      const osmUrl = `https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lng)}&zoom=14&addressdetails=1`;
      const res = await fetch(osmUrl, { headers: { "Accept-Language": "en" } });
      if (res.ok) {
        const data = await res.json();
        if (data && !data.error) {
          const label = formatReverseAddress(data.address, data.display_name, lat, lng);
          updatePinVisual(label, lat, lng, false);
          return;
        }
      }
    } catch (e) {
      // Fallback to BigDataCloud
    } finally {
      isGeocoding = false;
      if (useBtn) useBtn.disabled = false;
    }

    try {
      const bdcUrl = `https://api.bigdatacloud.net/data/reverse-geocode-client?latitude=${encodeURIComponent(lat)}&longitude=${encodeURIComponent(lng)}&localityLanguage=en`;
      const res = await fetch(bdcUrl);
      if (res.ok) {
        const data = await res.json();
        const place = data.locality || data.city || data.principalSubdivision || data.countryName;
        const region = data.countryCode === "US"
          ? data.principalSubdivisionCode?.replace("US-", "")
          : data.countryName;
        if (place && region && place !== region) {
          updatePinVisual(`${place}, ${region}`, lat, lng, false);
          return;
        }
        if (place) {
          updatePinVisual(place, lat, lng, false);
          return;
        }
      }
    } catch (e) {
      // Keep coordinate label
    }

    updatePinVisual(fallbackCoordLabel, lat, lng, false);
  }

  async function runPlaceSearch(selectTopImmediately = false) {
    const input = document.getElementById("patchGlobeSearch");
    const resultsEl = document.getElementById("patchGlobeResults");
    const q = input.value.trim();
    if (!q) {
      resultsEl.classList.remove("open");
      return;
    }

    try {
      const url = `https://nominatim.openstreetmap.org/search?format=jsonv2&addressdetails=1&limit=6&q=${encodeURIComponent(q)}`;
      const res = await fetch(url, { headers: { "Accept-Language": "en" } });
      if (!res.ok) return;
      const hits = await res.json();

      if (!hits || !hits.length) {
        resultsEl.innerHTML = `<div class="patch-globe-result-item">No places found for "${escapeHtml(q)}"</div>`;
        resultsEl.classList.add("open");
        return;
      }

      if (selectTopImmediately) {
        const top = hits[0];
        const lat = parseFloat(top.lat);
        const lng = parseFloat(top.lon);
        const shortLabel = formatReverseAddress(top.address, top.display_name, lat, lng);
        resultsEl.classList.remove("open");
        globeInstance.controls().autoRotate = false;
        updatePinVisual(shortLabel, lat, lng, true);
        return;
      }

      resultsEl.innerHTML = hits
        .map((hit, idx) => {
          const lat = parseFloat(hit.lat);
          const lng = parseFloat(hit.lon);
          const shortLabel = formatReverseAddress(hit.address, hit.display_name, lat, lng);
          return `
            <div class="patch-globe-result-item" data-idx="${idx}">
              <strong>${escapeHtml(shortLabel)}</strong>
              <span class="patch-globe-result-sub">${escapeHtml(hit.display_name)}</span>
            </div>
          `;
        })
        .join("");

      resultsEl.querySelectorAll(".patch-globe-result-item").forEach((el, idx) => {
        el.addEventListener("click", () => {
          const hit = hits[idx];
          const lat = parseFloat(hit.lat);
          const lng = parseFloat(hit.lon);
          const shortLabel = formatReverseAddress(hit.address, hit.display_name, lat, lng);
          input.value = shortLabel;
          resultsEl.classList.remove("open");
          globeInstance.controls().autoRotate = false;
          updatePinVisual(shortLabel, lat, lng, true);
        });
      });

      resultsEl.classList.add("open");
    } catch (e) {
      // Ignore transient search errors
    }
  }

  function confirmSelection() {
    if (isGeocoding) return;
    const chosen = (pendingLocation || localStorage.getItem("patch_selected_location") || "Austin, TX").trim();
    localStorage.setItem("patch_selected_location", chosen);
    closeModal();

    if (window.location.pathname === "/" || window.location.pathname === "/landing.html") {
      window.location.href = `/discover.html?location=${encodeURIComponent(chosen)}`;
      return;
    }

    window.dispatchEvent(new CustomEvent("patch:globeCitySelected", { detail: { location: chosen } }));
    window.postMessage({ type: "patch:locationChanged", location: chosen }, "*");
    const frame = document.getElementById("sidebarFrame");
    if (frame && frame.contentWindow) {
      frame.contentWindow.postMessage({ type: "patch:locationChanged", location: chosen }, "*");
    }
  }

  function escapeHtml(str) {
    return String(str)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  async function initGlobe() {
    const container = document.getElementById("patchGlobeCanvas");
    if (!container) return;

    if (globeInstance) {
      globeInstance.width(container.clientWidth).height(container.clientHeight);
      return;
    }

    container.innerHTML = `<div style="display:flex;align-items:center;justify-content:center;height:100%;color:#94a3b8;font-size:0.9rem;">Loading 3D Earth Globe...</div>`;
    await loadGlobeScript();
    container.innerHTML = "";

    const GlobeConstructor = window.Globe;
    globeInstance = GlobeConstructor()(container)
      .globeImageUrl("https://unpkg.com/three-globe/example/img/earth-blue-marble.jpg")
      .bumpImageUrl("https://unpkg.com/three-globe/example/img/earth-topology.png")
      .backgroundImageUrl("https://unpkg.com/three-globe/example/img/night-sky.png")
      .showAtmosphere(true)
      .atmosphereColor("#38bdf8")
      .atmosphereAltitude(0.18)
      .pointsData([])
      .pointLat((d) => d.lat)
      .pointLng((d) => d.lng)
      .pointColor(() => "#f43f5e")
      .pointAltitude(0.05)
      .pointRadius(0.32)
      .ringsData([])
      .ringLat((d) => d.lat)
      .ringLng((d) => d.lng)
      .ringColor(() => (t) => `rgba(244, 63, 94, ${1 - t})`)
      .ringMaxRadius(4)
      .ringPropagationSpeed(2.2)
      .ringRepeatPeriod(1100)
      .labelsData(WORLD_CITIES)
      .labelLat((d) => d.lat)
      .labelLng((d) => d.lng)
      .labelText((d) => d.name)
      .labelSize((d) => Math.max(0.85, Math.sqrt(d.pop) * 3.6e-4))
      .labelDotRadius((d) => Math.max(0.4, Math.sqrt(d.pop) * 2.4e-4))
      .labelColor(() => "rgba(255, 224, 115, 0.95)")
      .labelResolution(2)
      .onLabelClick((city) => {
        globeInstance.controls().autoRotate = false;
        updatePinVisual(city.name, city.lat, city.lng, false);
      })
      .onGlobeClick(({ lat, lng }) => {
        globeInstance.controls().autoRotate = false;
        reverseGeocodeAnyPlace(lat, lng, false);
      })
      .onZoom(({ altitude }) => {
        if (altitude < 1.9 && globeInstance.controls().autoRotate) {
          globeInstance.controls().autoRotate = false;
        }
      });

    fetch("https://raw.githubusercontent.com/vasturiano/globe.gl/master/example/datasets/ne_110m_admin_0_countries.geojson")
      .then((r) => (r.ok ? r.json() : null))
      .then((countries) => {
        if (countries && countries.features && globeInstance) {
          globeInstance
            .polygonsData(countries.features.filter((d) => d.properties.ISO_A2 !== "AQ"))
            .polygonCapColor(() => "rgba(0, 0, 0, 0)")
            .polygonSideColor(() => "rgba(0, 0, 0, 0)")
            .polygonStrokeColor(() => "rgba(255, 255, 255, 0.28)")
            .polygonAltitude(0.002);
        }
      })
      .catch(() => {});

    globeInstance.width(container.clientWidth).height(container.clientHeight);
    globeInstance.controls().autoRotate = true;
    globeInstance.controls().autoRotateSpeed = 0.35;
    globeInstance.controls().minDistance = 108;

    const currentSaved = localStorage.getItem("patch_selected_location") || "Austin, TX";
    const matchedCity = WORLD_CITIES.find((c) => c.name.toLowerCase() === currentSaved.toLowerCase());
    if (matchedCity) {
      updatePinVisual(matchedCity.name, matchedCity.lat, matchedCity.lng, true);
    } else {
      updatePinVisual(currentSaved, pendingCoords.lat, pendingCoords.lng, false);
    }

    window.addEventListener("resize", () => {
      if (globeInstance && container.clientWidth > 0) {
        globeInstance.width(container.clientWidth).height(container.clientHeight);
      }
    });
  }

  window.openPatchGlobePicker = async function () {
    const overlay = ensureModal();
    overlay.classList.add("open");
    pendingLocation = localStorage.getItem("patch_selected_location") || "Austin, TX";
    await initGlobe();
  };

  window.addEventListener("message", (event) => {
    if (event.data && event.data.type === "patch:openGlobe") {
      window.openPatchGlobePicker();
    }
  });
})();