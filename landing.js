const FEATURED_CITIES = ["Austin, TX", "Chicago, IL", "Denver, CO", "Seattle, WA"];

const SPARKLINE_PATHS = [
  "M2,20 L14,17 L26,18 L38,11 L50,8 L62,3",
  "M2,21 L14,19 L26,14 L38,15 L50,7 L62,4",
  "M2,19 L14,15 L26,16 L38,10 L50,6 L62,2",
];

const SPARKLINE_TRENDS = ["+142%", "+98%", "+176%"];

let landingState = {
  selected_location: "Austin, TX",
  ideas: [],
};

let visibleIdeaCount = 3;
let isLoadingMore = false;

function toggleLandingTheme() {
  const current = document.documentElement.getAttribute("data-theme") || "light";
  const next = current === "dark" ? "light" : "dark";
  const nextBg = next === "dark" ? "black" : "white";
  localStorage.setItem("patch_theme", next);
  localStorage.setItem("patch_bg", nextBg);
  document.documentElement.setAttribute("data-theme", next);
  document.documentElement.setAttribute("data-bg", nextBg);
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function renderIdeaCard(idea, idx) {
  return `
    <div class="preview-item">
      <div class="preview-item-text">
        <h4>${escapeHtml(idea.title)}</h4>
        <p>${escapeHtml(idea.category || "Local Business")} &bull; ${escapeHtml(idea.estimated_cost)}</p>
      </div>
      <div class="preview-sparkline" title="12-month local demand trend">
        <span class="spark-badge">${SPARKLINE_TRENDS[idx % SPARKLINE_TRENDS.length]}</span>
        <svg width="64" height="24" viewBox="0 0 64 24" fill="none">
          <path d="${SPARKLINE_PATHS[idx % SPARKLINE_PATHS.length]}" stroke="#10b981" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>
      </div>
    </div>
  `;
}

function renderPreviewFeed() {
  const feedEl = document.getElementById("landingPreviewFeed");
  const activeLoc = landingState.selected_location || "Austin, TX";
  const allIdeas = landingState.ideas || [];

  if (!allIdeas.length) {
    feedEl.innerHTML = `<div class="preview-item"><div class="preview-item-text"><h4>Ready to explore ${escapeHtml(activeLoc)}</h4><p>Click below to sync live local discussions and student-friendly business ideas.</p></div></div>`;
    return;
  }

  const slice = allIdeas.slice(0, visibleIdeaCount);
  feedEl.innerHTML = slice.map((idea, idx) => renderIdeaCard(idea, idx)).join("");
}

async function handleFeedScroll() {
  const feedEl = document.getElementById("landingPreviewFeed");
  if (!feedEl || isLoadingMore) return;

  const nearBottom = feedEl.scrollTop + feedEl.clientHeight >= feedEl.scrollHeight - 16;
  if (!nearBottom) return;

  const allIdeas = landingState.ideas || [];

  // Reveal next 3 buffered ideas if available
  if (visibleIdeaCount < allIdeas.length) {
    visibleIdeaCount += 3;
    renderPreviewFeed();
    return;
  }

  // Otherwise fetch additional ideas from the backend
  isLoadingMore = true;
  const loader = document.createElement("div");
  loader.className = "preview-item";
  loader.id = "feedScrollLoader";
  loader.innerHTML = `<div class="preview-item-text"><p>Loading more local ideas...</p></div>`;
  feedEl.appendChild(loader);

  try {
    const activeLoc = landingState.selected_location || "Austin, TX";
    const res = await fetch(`/api/state?location=${encodeURIComponent(activeLoc)}&offset=${allIdeas.length}`);
    if (res.ok) {
      const data = await res.json();
      const existingTitles = new Set(allIdeas.map((i) => i.title));
      const freshIdeas = (data.ideas || []).filter((i) => !existingTitles.has(i.title));
      if (freshIdeas.length) {
        landingState.ideas = [...allIdeas, ...freshIdeas];
        visibleIdeaCount += 3;
      }
    }
  } catch (e) {
    // Ignore transient network errors
  } finally {
    isLoadingMore = false;
    renderPreviewFeed();
  }
}

async function loadLandingCity(locationOverride = null) {
  visibleIdeaCount = 3;
  const savedLoc = locationOverride || localStorage.getItem("patch_selected_location") || "Austin, TX";
  const query = `?location=${encodeURIComponent(savedLoc)}`;

  try {
    const res = await fetch(`/api/state${query}`);
    if (res.ok) {
      landingState = await res.json();
      localStorage.setItem("patch_selected_location", landingState.selected_location);
    }
  } catch (e) {
    // Keep defaults on transient error
  }

  const activeLoc = landingState.selected_location || savedLoc;

  // Always keep the exact same 4 preset cities on the panel
  const chipsEl = document.getElementById("landingCityChips");
  chipsEl.innerHTML = FEATURED_CITIES
    .map(
      (loc) => `
        <button
          type="button"
          class="city-chip ${loc.toLowerCase() === activeLoc.toLowerCase() ? "active" : ""}"
          onclick="loadLandingCity('${escapeHtml(loc)}')"
        >${escapeHtml(loc)}</button>
      `
    )
    .join("");

  document.getElementById("enterCityBtn").textContent =
    `Explore ${activeLoc} Student Ideas →`;

  const feedEl = document.getElementById("landingPreviewFeed");
  feedEl.scrollTop = 0;
  renderPreviewFeed();
}

document.addEventListener("DOMContentLoaded", () => {
  const feedEl = document.getElementById("landingPreviewFeed");
  if (feedEl) {
    feedEl.addEventListener("scroll", handleFeedScroll);
  }
});

window.addEventListener("patch:globeCitySelected", (e) => {
  if (e.detail && e.detail.location) {
    loadLandingCity(e.detail.location);
  }
});

loadLandingCity();