(function () {
  if (window.__patchFeaturesLoaded) return;
  window.__patchFeaturesLoaded = true;

  const style = document.createElement("style");
  style.textContent = `
    .patch-feat-bar {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 12px;
      padding-top: 10px;
      border-top: 1px solid var(--glass-border-outer, rgba(148,163,184,0.22));
    }
    .patch-feat-btn {
      font-size: 0.8rem !important;
      padding: 6px 11px !important;
      border-radius: 9px !important;
      font-weight: 600 !important;
    }
    .patch-calc-panel {
      margin-top: 10px;
      padding: 12px 14px;
      border-radius: 12px;
      background: var(--glass-bg-strong, rgba(255,255,255,0.65));
      border: 1px solid var(--glass-border, rgba(148,163,184,0.28));
      font-size: 0.82rem;
    }
    .patch-calc-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 6px;
    }
    .patch-calc-result {
      margin-top: 8px;
      padding-top: 8px;
      border-top: 1px dashed rgba(148,163,184,0.35);
      display: flex;
      justify-content: space-between;
      font-weight: 700;
      color: var(--accent, #4f46e5);
    }
    .patch-modal-backdrop {
      position: fixed;
      inset: 0;
      z-index: 9999;
      background: rgba(15, 23, 42, 0.55);
      backdrop-filter: blur(6px);
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 20px;
    }
    .patch-modal-card {
      width: 100%;
      max-width: 620px;
      max-height: 86vh;
      overflow-y: auto;
      border-radius: 20px;
      padding: 24px;
      background: var(--bg, #ffffff);
      color: var(--text, #0f172a);
      border: 1px solid var(--glass-border, rgba(148,163,184,0.3));
      box-shadow: 0 24px 60px rgba(0,0,0,0.25);
    }
    .patch-flyer-box {
      padding: 16px;
      border-radius: 14px;
      border: 2px dashed var(--accent, #4f46e5);
      background: var(--accent-soft, rgba(79,70,229,0.06));
      margin: 12px 0;
    }
    .patch-fab-row {
      position: fixed;
      bottom: 20px;
      right: 20px;
      z-index: 90;
      display: flex;
      gap: 8px;
    }
  `;
  document.head.appendChild(style);

  function parseStartupCost(costText) {
    const nums = (costText || "").match(/\d+/g);
    if (!nums || !nums.length) return 25;
    return parseInt(nums[0], 10);
  }

  function enhanceIdeaCards() {
    const candidates = document.querySelectorAll(".idea-card, [data-idea-id], article, .card");
    candidates.forEach((card) => {
      if (card.dataset.patchEnhanced) return;
      const heading = card.querySelector("h3, h4");
      if (!heading) return;
      const text = card.textContent || "";
      // Only attach to cards that look like business ideas (have cost/summary/save buttons)
      if (!/\$|cost|weekend|hour|save|bookmark|helpful/i.test(text)) return;
      if (card.closest(".patch-modal-card")) return;

      card.dataset.patchEnhanced = "1";
      const title = heading.textContent.trim();
      const paragraphs = Array.from(card.querySelectorAll("p")).map((p) => p.textContent.trim()).filter(Boolean);
      const summary = paragraphs[0] || title;
      const costMatch = text.match(/\$\d+(?:[–-]\$\d+)?/);
      const estimatedCost = costMatch ? costMatch[0] : "$25";
      const baseCostNum = parseStartupCost(estimatedCost);
      const locationEl = document.querySelector("#locationSelect, [data-selected-location]");
      const location = (locationEl && locationEl.value) || localStorage.getItem("patch_location") || "Austin, TX";

      const bar = document.createElement("div");
      bar.className = "patch-feat-bar";

      const launchBtn = document.createElement("button");
      launchBtn.type = "button";
      launchBtn.className = "primary patch-feat-btn";
      launchBtn.textContent = "Launch This Weekend";
      launchBtn.onclick = () => openLaunchKitModal({ title, summary, estimatedCost, location });

      const calcBtn = document.createElement("button");
      calcBtn.type = "button";
      calcBtn.className = "patch-feat-btn";
      calcBtn.textContent = "Profit & Hours Calculator";

      const teamBtn = document.createElement("button");
      teamBtn.type = "button";
      teamBtn.className = "patch-feat-btn";
      teamBtn.textContent = "Find a Co-Founder";
      teamBtn.onclick = () => openCofounderModal(location, title);

      bar.appendChild(launchBtn);
      bar.appendChild(calcBtn);
      bar.appendChild(teamBtn);

      const calcPanel = document.createElement("div");
      calcPanel.className = "patch-calc-panel";
      calcPanel.style.display = "none";
      calcPanel.innerHTML = `
        <div class="patch-calc-row">
          <label>Price per customer: <strong>$<span class="p-price">25</span></strong></label>
          <input type="range" class="r-price" min="10" max="100" step="5" value="25" />
        </div>
        <div class="patch-calc-row">
          <label>Customers per weekend: <strong><span class="p-cust">4</span></strong></label>
          <input type="range" class="r-cust" min="1" max="15" step="1" value="4" />
        </div>
        <div class="patch-calc-result">
          <span>Est. Monthly Profit: $<span class="p-profit">375</span></span>
          <span>~<span class="p-hours">4</span> hrs / week</span>
        </div>
      `;

      const rPrice = calcPanel.querySelector(".r-price");
      const rCust = calcPanel.querySelector(".r-cust");
      function recalc() {
        const price = Number(rPrice.value);
        const cust = Number(rCust.value);
        const monthlyRev = price * cust * 4;
        const monthlyProfit = Math.max(0, monthlyRev - baseCostNum);
        calcPanel.querySelector(".p-price").textContent = price;
        calcPanel.querySelector(".p-cust").textContent = cust;
        calcPanel.querySelector(".p-profit").textContent = monthlyProfit;
        calcPanel.querySelector(".p-hours").textContent = Math.max(1, Math.round(cust * 1.25));
      }
      rPrice.addEventListener("input", recalc);
      rCust.addEventListener("input", recalc);
      recalc();

      calcBtn.onclick = () => {
        calcPanel.style.display = calcPanel.style.display === "none" ? "block" : "none";
      };

      card.appendChild(bar);
      card.appendChild(calcPanel);
    });
  }

  async function openLaunchKitModal({ title, summary, estimatedCost, location }) {
    const res = await fetch("/api/launch-kit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, summary, estimated_cost: estimatedCost, location }),
    });
    const data = await res.json();

    const backdrop = document.createElement("div");
    backdrop.className = "patch-modal-backdrop";
    backdrop.onclick = (e) => { if (e.target === backdrop) backdrop.remove(); };

    backdrop.innerHTML = `
      <div class="patch-modal-card">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:10px;">
          <h2 style="margin:0; font-size:1.25rem;">First $100 Weekend Launch Kit</h2>
          <button type="button" onclick="this.closest('.patch-modal-backdrop').remove()">Close</button>
        </div>
        <p style="color:var(--muted); font-size:0.88rem; margin:6px 0 14px;">${data.title} &bull; ${data.location}</p>

        <h3 style="margin:0 0 6px; font-size:0.98rem;">1. Printable Porch Flyer Copy</h3>
        <div class="patch-flyer-box" id="printableFlyerBox">
          <div style="font-weight:800; font-size:1.05rem; margin-bottom:4px;">${data.flyer.headline}</div>
          <div style="font-size:0.86rem; font-weight:600; margin-bottom:8px;">${data.flyer.subheadline}</div>
          <ul style="margin:0 0 8px; padding-left:18px; font-size:0.85rem;">
            ${data.flyer.bullets.map((b) => `<li>${b}</li>`).join("")}
          </ul>
          <div style="font-weight:700; font-size:0.88rem;">${data.flyer.call_to_action}</div>
        </div>
        <button type="button" onclick="window.print()" style="margin-bottom:14px;">Print Flyer</button>

        <h3 style="margin:0 0 6px; font-size:0.98rem;">2. 3-Sentence Neighbor / Nextdoor Text</h3>
        <textarea readonly style="width:100%; min-height:78px; border-radius:10px; padding:10px; font-family:inherit; font-size:0.85rem; margin-bottom:8px;">${data.neighbor_message}</textarea>
        <button type="button" onclick="navigator.clipboard.writeText(this.previousElementSibling.value); this.textContent='Copied!'">Copy Message</button>

        <h3 style="margin:16px 0 8px; font-size:0.98rem;">3. First 5 Customers Checklist</h3>
        <div style="display:flex; flex-direction:column; gap:8px;">
          ${data.checklist.map((c) => `
            <label style="display:flex; gap:9px; align-items:flex-start; font-size:0.85rem;">
              <input type="checkbox" style="margin-top:3px;" />
              <span><strong>${c.step}:</strong> ${c.detail}</span>
            </label>
          `).join("")}
        </div>
      </div>
    `;
    document.body.appendChild(backdrop);
  }

  async function openCofounderModal(location, defaultIdeaTitle = "") {
    const res = await fetch(`/api/cofounders?location=${encodeURIComponent(location)}`);
    const data = await res.json();

    const backdrop = document.createElement("div");
    backdrop.className = "patch-modal-backdrop";
    backdrop.onclick = (e) => { if (e.target === backdrop) backdrop.remove(); };

    const renderPosts = (posts) => posts.length
      ? posts.map((p) => `
          <div style="padding:12px 14px; border-radius:12px; border:1px solid rgba(148,163,184,0.3); margin-bottom:10px;">
            <div style="display:flex; justify-content:space-between; font-size:0.86rem;">
              <strong>${p.author_name}</strong>
              <span style="color:var(--muted);">${p.location}</span>
            </div>
            <div style="font-weight:700; font-size:0.92rem; margin:3px 0;">${p.idea_title}</div>
            <p style="margin:4px 0 8px; font-size:0.84rem; color:var(--muted);">${p.note}</p>
            <div style="font-size:0.78rem;">
              <strong>Has:</strong> ${(p.skills || []).join(", ") || "Enthusiasm"} &nbsp;|&nbsp;
              <strong>Needs:</strong> ${(p.looking_for || []).join(", ") || "Co-founder"}
            </div>
          </div>
        `).join("")
      : `<p style="color:var(--muted); font-size:0.86rem;">No co-founder posts in ${location} yet—post yours below!</p>`;

    backdrop.innerHTML = `
      <div class="patch-modal-card">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <h2 style="margin:0; font-size:1.25rem;">Find a Student Co-Founder (${location})</h2>
          <button type="button" onclick="this.closest('.patch-modal-backdrop').remove()">Close</button>
        </div>
        <p style="color:var(--muted); font-size:0.86rem; margin:4px 0 14px;">Match skills with classmates or nearby teens building on the same local idea.</p>

        <div id="cfPostsList">${renderPosts(data.posts || [])}</div>

        <form id="cfNewForm" style="margin-top:14px; padding-top:14px; border-top:1px solid rgba(148,163,184,0.3); display:flex; flex-direction:column; gap:8px;">
          <strong style="font-size:0.92rem;">Post Your Skill-Match Listing</strong>
          <input name="author_name" required placeholder="Your Name & Grade (e.g., Alex K., 11th Grade)" style="padding:8px 10px; border-radius:9px; border:1px solid rgba(148,163,184,0.4);" />
          <input name="idea_title" required value="${defaultIdeaTitle.replace(/"/g, "&quot;")}" placeholder="Idea you want to build" style="padding:8px 10px; border-radius:9px; border:1px solid rgba(148,163,184,0.4);" />
          <input name="skills" placeholder="Your skills (comma-separated, e.g., Video editing, Has a bike)" style="padding:8px 10px; border-radius:9px; border:1px solid rgba(148,163,184,0.4);" />
          <input name="looking_for" placeholder="Looking for (comma-separated, e.g., Graphic design, Flyer help)" style="padding:8px 10px; border-radius:9px; border:1px solid rgba(148,163,184,0.4);" />
          <textarea name="note" required placeholder="How do you want to split the work?" style="padding:8px 10px; border-radius:9px; border:1px solid rgba(148,163,184,0.4); min-height:64px;"></textarea>
          <button type="submit" class="primary">Post Co-Founder Listing</button>
        </form>
      </div>
    `;

    backdrop.querySelector("#cfNewForm").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const payload = {
        location,
        author_name: fd.get("author_name"),
        idea_title: fd.get("idea_title"),
        skills: String(fd.get("skills") || "").split(",").map((s) => s.trim()).filter(Boolean),
        looking_for: String(fd.get("looking_for") || "").split(",").map((s) => s.trim()).filter(Boolean),
        note: fd.get("note"),
      };
      const postRes = await fetch("/api/cofounders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (postRes.ok) {
        const refreshed = await fetch(`/api/cofounders?location=${encodeURIComponent(location)}`).then((r) => r.json());
        backdrop.querySelector("#cfPostsList").innerHTML = renderPosts(refreshed.posts || []);
        e.target.reset();
      }
    };

    document.body.appendChild(backdrop);
  }

  function addFloatingQuickNav() {
    if (document.querySelector(".patch-fab-row")) return;
    const row = document.createElement("div");
    row.className = "patch-fab-row";
    const location = localStorage.getItem("patch_location") || "Austin, TX";

    const cfBtn = document.createElement("button");
    cfBtn.type = "button";
    cfBtn.textContent = "Co-Founders";
    cfBtn.onclick = () => openCofounderModal(location);

    const profLink = document.createElement("a");
    profLink.href = "/profile.html";
    profLink.style.textDecoration = "none";
    profLink.innerHTML = `<button type="button" class="primary">Profile &amp; Achievements</button>`;

    row.appendChild(cfBtn);
    row.appendChild(profLink);
    document.body.appendChild(row);
  }

  window.addEventListener("DOMContentLoaded", () => {
    enhanceIdeaCards();
    addFloatingQuickNav();
    const observer = new MutationObserver(() => enhanceIdeaCards());
    observer.observe(document.body, { childList: true, subtree: true });
  });
})();