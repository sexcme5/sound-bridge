(() => {
  const BOOT = window.__SOUNDBRIDGE_BOOT__ || {};
  const urlParams = new URLSearchParams(window.location.search);
  const INSTANCE_TOKEN = urlParams.get("instance") || urlParams.get("instanceId") || "demo-wix-site";
  const SHOPIFY_TOKEN = urlParams.get("shopify_token") || BOOT.shopify_token || "";
  const PLATFORM_HINT =
    urlParams.get("platform") ||
    BOOT.platform ||
    (SHOPIFY_TOKEN || (typeof window.shopify !== "undefined" && window.shopify) ? "shopify" : "wix");

  const state = {
    view: "overview",
    data: null,
    catalogFilter: "all",
    wizardStep: 1,
    wizardDraft: null,
    wizardQC: null,
    editingReleaseId: null,
  };

  async function apiHeaders(isJson = true) {
    const h = {};
    if (PLATFORM_HINT === "shopify") {
      let tok = "";
      if (window.shopify && typeof window.shopify.idToken === "function") {
        try {
          tok = await window.shopify.idToken();
        } catch {
          tok = "";
        }
      }
      tok = tok || SHOPIFY_TOKEN;
      if (tok) {
        h["Authorization"] = `Bearer ${tok}`;
      }
    } else if (SHOPIFY_TOKEN) {
      h["Authorization"] = `Bearer ${SHOPIFY_TOKEN}`;
    } else {
      h["X-Wix-Instance"] = INSTANCE_TOKEN;
    }
    if (isJson) h["Content-Type"] = "application/json";
    return h;
  }

  async function api(path, options = {}) {
    const baseHeaders = await apiHeaders(!(options.body instanceof FormData));
    const resp = await fetch(path, {
      ...options,
      headers: {
        ...baseHeaders,
        ...(options.headers || {}),
      },
    });
    const text = await resp.text();
    let json = {};
    try { json = text ? JSON.parse(text) : {}; } catch { json = { raw: text }; }
    if (!resp.ok) {
      throw new Error(json.error || `Request failed (${resp.status})`);
    }
    return json;
  }

  function toast(msg, type = "info") {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.className = `toast show ${type}`;
    clearTimeout(el._timer);
    el._timer = setTimeout(() => { el.className = "toast"; }, 3400);
  }

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function money(v) {
    return "$" + Number(v || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function num(v) {
    return Number(v || 0).toLocaleString("en-US");
  }

  function statusBadge(status) {
    const labels = {
      live: "Live on DSPs",
      delivered: "Delivered / Pre-Save",
      in_review: "In QC Review",
      draft: "Draft",
      rejected: "Revisions Needed",
      takedown: "Taken Down",
    };
    return `<span class="badge badge-${esc(status)}">${esc(labels[status] || status)}</span>`;
  }

  function defaultDraft() {
    const artists = state.data?.artists || [];
    const future = new Date(Date.now() + 21 * 86400000).toISOString().slice(0, 10);
    return {
      artist_id: artists[0]?.id || "",
      title: "",
      release_type: "single",
      genre: "Pop",
      record_label: state.data?.tenant?.site_name?.replace(" (Wix)", "") || "Independent",
      release_date: future,
      upc: "",
      explicit: false,
      territories: "Worldwide",
      cover_filename: "",
      cover_url: "",
      artwork_meta: {},
      dsps: ["spotify", "apple_music", "tiktok", "youtube_music", "amazon_music", "instagram"],
      tracks: [
        { title: "", isrc: "", explicit: false, audio_filename: "", audio_url: "", audio_meta: {} },
      ],
      splits: [
        {
          collaborator_name: artists[0]?.name || "Primary Artist",
          email: "artist@example.com",
          role: "Primary Artist",
          percentage: 100,
        },
      ],
      presave_enabled: true,
    };
  }

  async function refreshBootstrap() {
    state.data = await api("/api/bootstrap");
    updateSidebarChrome();
    render();
  }

  function updateSidebarChrome() {
    const d = state.data;
    if (!d) return;
    document.getElementById("navCatalogCount").textContent = d.releases.length;
    document.getElementById("navArtistCount").textContent = d.artists.length;
    const queueCount = d.releases.filter((r) => r.status === "in_review").length;
    const qBadge = document.getElementById("navQueueCount");
    qBadge.textContent = queueCount;
    qBadge.style.display = queueCount > 0 ? "inline-flex" : "none";

    document.getElementById("sidePlanBadge").textContent = d.current_plan.name;
    document.getElementById("sideAdapterText").textContent = `Delivery: ${d.tenant.dsp_adapter.toUpperCase()}`;
    const isShopify = d.wix_context?.platform === "shopify" || PLATFORM_HINT === "shopify";
    document.getElementById("sideInstanceText").textContent = isShopify
      ? `Shopify: ${d.wix_context.shop || d.tenant.site_name}`
      : `Instance: ${d.wix_context.instanceId}`;
    const brandSub = document.querySelector(".brand-sub");
    if (brandSub) brandSub.textContent = isShopify ? "Music Distribution for Shopify" : "Music Distribution for Wix";
  }

  function setView(view, opts = {}) {
    state.view = view;
    if (view === "wizard" && !opts.keepDraft) {
      state.editingReleaseId = null;
      state.wizardDraft = defaultDraft();
      state.wizardStep = 1;
      state.wizardQC = null;
    }
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === view);
    });
    render();
    if (view === "wizard") runLiveQC();
  }

  const TITLES = {
    overview: ["Overview", "Catalog performance, active DSP delivery, and quick actions"],
    catalog: ["Catalog & Releases", "Manage drafts, live releases, Smart Links, and DDEX ERN 4.3 exports"],
    wizard: ["Release Submission Wizard", "Upload lossless audio & 3000×3000 artwork with live DSP quality control"],
    artists: ["Artists Roster", "Manage solo artists or multi-artist record label rosters"],
    royalties: ["Royalties & Splits", "Track DSP streaming payouts, collaborator shares, and withdrawals"],
    queue: ["Concierge QC Review Queue", "Inspect assets, export DDEX XML, approve or request revisions"],
    settings: ["Plans, DSP Delivery & Wix Embed", "Configure pluggable DSP adapters, Wix billing tiers, and embeds"],
  };

  function render() {
    const isShopify = state.data?.wix_context?.platform === "shopify" || PLATFORM_HINT === "shopify";
    let [t, sub] = TITLES[state.view] || ["SoundBridge", ""];
    if (isShopify && state.view === "settings") {
      t = "Plans, DSP Delivery & Shopify Embed";
      sub = "Configure pluggable DSP adapters, Shopify billing tiers, and storefront embeds";
    }
    document.getElementById("pageTitle").textContent = t;
    document.getElementById("pageSubtitle").textContent = sub;

    const root = document.getElementById("viewRoot");
    if (!state.data) {
      root.innerHTML = `<div class="card">Loading...</div>`;
      return;
    }

    if (state.view === "overview") root.innerHTML = renderOverview();
    else if (state.view === "catalog") root.innerHTML = renderCatalog();
    else if (state.view === "wizard") root.innerHTML = renderWizard();
    else if (state.view === "artists") root.innerHTML = renderArtists();
    else if (state.view === "royalties") root.innerHTML = renderRoyalties();
    else if (state.view === "queue") root.innerHTML = renderQueue();
    else if (state.view === "settings") root.innerHTML = renderSettings();

    bindViewEvents();
  }

  // ---- VIEW 1: OVERVIEW ----
  function renderOverview() {
    const { releases, royalties, artists, presaves, tenant, current_plan } = state.data;
    const liveCount = releases.filter((r) => r.status === "live" || r.status === "delivered").length;
    const reviewCount = releases.filter((r) => r.status === "in_review").length;
    const totalPresaves = releases.reduce((acc, r) => acc + (r.presave_count || 0), 0);

    return `
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Total DSP Streams</div>
          <div class="kpi-value">${num(royalties.total_streams)}</div>
          <div class="kpi-hint">Across ${royalties.by_dsp.length} active store(s)</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Available Royalties</div>
          <div class="kpi-value">${money(royalties.available_balance_usd)}</div>
          <div class="kpi-hint">Lifetime net: ${money(royalties.total_net_usd)} (${current_plan.royalty_commission_pct}% fee)</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Active Releases</div>
          <div class="kpi-value">${liveCount}</div>
          <div class="kpi-hint">${reviewCount} in QC review · ${artists.length} roster artist(s)</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Fan Pre-Saves</div>
          <div class="kpi-value">${num(totalPresaves)}</div>
          <div class="kpi-hint">${presaves.length} captured emails via Wix Widget</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Recent Releases</h2>
            <p class="card-sub">Delivery Adapter: <strong>${esc(tenant.dsp_adapter.toUpperCase())}</strong> · Plan: <strong>${esc(current_plan.name)}</strong></p>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button class="btn btn-soft btn-sm" id="ovGoWidgetSettings">Customize Site Widget</button>
            <button class="btn btn-primary btn-sm" id="ovNewRelease">+ Submit New Release</button>
          </div>
        </div>
        ${renderReleaseTable(releases.slice(0, 6))}
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <h2 class="card-title">Top Streaming Stores</h2>
            <button class="btn btn-secondary btn-sm" data-jump="royalties">View Royalties</button>
          </div>
          ${renderDspBars(royalties.by_dsp)}
        </div>
        <div class="card">
          <div class="card-header">
            <h2 class="card-title">Recent Fan Pre-Saves</h2>
            <button class="btn btn-secondary btn-sm" data-jump="settings">All Pre-Saves</button>
          </div>
          ${
            presaves.length
              ? `<div class="table-wrap"><table>
                  <thead><tr><th>Fan</th><th>Release</th><th>DSP</th></tr></thead>
                  <tbody>
                    ${presaves.slice(0, 5).map((p) => `
                      <tr>
                        <td><strong>${esc(p.fan_name || "Fan")}</strong><br><span style="font-size:12px;color:var(--ink-muted)">${esc(p.fan_email)}</span></td>
                        <td>${esc(p.release_title)}</td>
                        <td><span class="badge badge-delivered">${esc(p.preferred_dsp.replace("_", " "))}</span></td>
                      </tr>
                    `).join("")}
                  </tbody>
                </table></div>`
              : `<div class="empty-state">No pre-saves yet. Embed the Smart Link widget on your Wix site to capture fans!</div>`
          }
        </div>
      </div>
    `;
  }

  function renderDspBars(byDsp) {
    if (!byDsp || !byDsp.length) return `<div class="empty-state">No streaming data yet.</div>`;
    const maxS = Math.max(...byDsp.map((d) => d.streams), 1);
    const dspMap = Object.fromEntries((state.data.dsps || []).map((d) => [d.id, d]));
    return byDsp.map((d) => {
      const meta = dspMap[d.dsp] || { name: d.dsp, color: "#116DFF" };
      const pct = Math.max(4, Math.round((d.streams / maxS) * 100));
      return `
        <div class="bar-row">
          <div class="bar-meta">
            <span>${esc(meta.name)}</span>
            <span>${num(d.streams)} streams · ${money(d.net_usd)}</span>
          </div>
          <div class="bar-track">
            <div class="bar-fill" style="width:${pct}%;background:${esc(meta.color)}"></div>
          </div>
        </div>
      `;
    }).join("");
  }

  function renderReleaseTable(releases) {
    if (!releases.length) {
      return `<div class="empty-state">No releases match this filter. Click <strong>+ New Release</strong> to create your first drop.</div>`;
    }
    return `
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Release</th>
              <th>Status</th>
              <th>Release Date</th>
              <th>QC Score</th>
              <th>Streams / Pre-Saves</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            ${releases.map((r) => {
              const score = r.qc_report?.score ?? "—";
              const scoreClass = score >= 90 ? "badge-live" : score >= 70 ? "badge-in_review" : "badge-rejected";
              const smartLinkUrl = `/smartlink/${encodeURIComponent(r.id)}?instance=${encodeURIComponent(INSTANCE_TOKEN)}`;
              return `
                <tr>
                  <td>
                    <div class="release-cell">
                      <img class="cover-thumb" src="${esc(r.cover_url || "/uploads/demo_cover_midnight.png")}" alt="" />
                      <div>
                        <div style="font-weight:700">${esc(r.title)}</div>
                        <div style="font-size:12px;color:var(--ink-muted)">
                          ${esc(r.artist_name)} · ${esc(r.release_type.toUpperCase())} · ${r.tracks.length} track(s)
                          ${r.upc ? ` · UPC ${esc(r.upc)}` : ""}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td>${statusBadge(r.status)}</td>
                  <td>${esc(r.release_date || "—")}</td>
                  <td><span class="badge ${scoreClass}">${score}% QC</span></td>
                  <td>
                    <div><strong>${num(r.total_streams)}</strong> streams</div>
                    <div style="font-size:12px;color:var(--ink-muted)">${num(r.presave_count)} pre-saves · ${num(r.smartlink_clicks)} clicks</div>
                  </td>
                  <td>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;">
                      <a class="btn btn-secondary btn-sm" href="${smartLinkUrl}" target="_blank">Smart Link</a>
                      <button class="btn btn-secondary btn-sm" data-action="feature-widget" data-id="${esc(r.id)}">Set Widget</button>
                      ${r.status === "draft" || r.status === "rejected"
                        ? `<button class="btn btn-secondary btn-sm" data-action="edit-release" data-id="${esc(r.id)}">Edit</button>
                           <button class="btn btn-primary btn-sm" data-action="submit-release" data-id="${esc(r.id)}">Deliver</button>`
                        : ""}
                      <button class="btn btn-soft btn-sm" data-action="ddex-export" data-id="${esc(r.id)}">DDEX XML</button>
                      ${r.status === "live" || r.status === "delivered"
                        ? `<button class="btn btn-danger btn-sm" data-action="takedown-release" data-id="${esc(r.id)}">Takedown</button>`
                        : ""}
                    </div>
                  </td>
                </tr>
              `;
            }).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  // ---- VIEW 2: CATALOG ----
  function renderCatalog() {
    const all = state.data.releases;
    const filtered = state.catalogFilter === "all" ? all : all.filter((r) => r.status === state.catalogFilter);
    const tabs = [
      ["all", "All"],
      ["live", "Live"],
      ["delivered", "Delivered / Pre-Save"],
      ["in_review", "In Review"],
      ["draft", "Drafts"],
      ["takedown", "Taken Down"],
    ];
    return `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Full Release Catalog</h2>
            <p class="card-sub">Every release includes automatic UPC/ISRC assignment, DDEX ERN 4.3 export, and an embeddable Smart Link.</p>
          </div>
          <button class="btn btn-primary btn-sm" data-jump="wizard">+ New Release</button>
        </div>
        <div class="filter-tabs">
          ${tabs.map(([k, label]) => `
            <button class="filter-tab ${state.catalogFilter === k ? "active" : ""}" data-cat-filter="${k}">
              ${label} (${k === "all" ? all.length : all.filter((r) => r.status === k).length})
            </button>
          `).join("")}
        </div>
        ${renderReleaseTable(filtered)}
      </div>
    `;
  }

  // ---- VIEW 3: RELEASE SUBMISSION WIZARD ----
  function renderWizard() {
    const d = state.wizardDraft || (state.wizardDraft = defaultDraft());
    const { artists, genres, dsps, adapters, tenant, wix_context } = state.data;
    const isSandbox = Boolean(wix_context?.sandbox);
    const step = state.wizardStep;

    const stepHtml = (() => {
      if (step === 1) {
        return `
          <div class="card">
            <h2 class="card-title" style="margin-bottom:14px;">1. Release Metadata</h2>
            <div class="form-grid">
              <div class="field">
                <label>Primary Artist *</label>
                ${
                  artists.length
                    ? `<select id="wizArtist">
                         ${artists.map((a) => `<option value="${esc(a.id)}" ${a.id === d.artist_id ? "selected" : ""}>${esc(a.name)}</option>`).join("")}
                       </select>`
                    : `<input type="text" id="wizArtistName" value="${esc(d.artist_name || "")}" placeholder="Enter your Artist / Band Name" />`
                }
              </div>
              <div class="field">
                <label>Release Format</label>
                <select id="wizType">
                  <option value="single" ${d.release_type === "single" ? "selected" : ""}>Single (1–3 tracks)</option>
                  <option value="ep" ${d.release_type === "ep" ? "selected" : ""}>EP (4–6 tracks)</option>
                  <option value="album" ${d.release_type === "album" ? "selected" : ""}>Album (7+ tracks)</option>
                </select>
              </div>
              <div class="field full">
                <label>Release Title *</label>
                <input type="text" id="wizTitle" value="${esc(d.title)}" placeholder="e.g., Starlight Boulevard" />
              </div>
              <div class="field">
                <label>Primary Genre</label>
                <select id="wizGenre">
                  ${genres.map((g) => `<option value="${esc(g)}" ${g === d.genre ? "selected" : ""}>${esc(g)}</option>`).join("")}
                </select>
              </div>
              <div class="field">
                <label>Release Date (YYYY-MM-DD) *</label>
                <input type="date" id="wizDate" value="${esc(d.release_date)}" />
              </div>
              <div class="field">
                <label>Record Label / Imprint</label>
                <input type="text" id="wizLabel" value="${esc(d.record_label)}" placeholder="Independent" />
              </div>
              <div class="field">
                <label>UPC / EAN Barcode (leave blank to auto-assign)</label>
                <input type="text" id="wizUpc" value="${esc(d.upc)}" placeholder="12–13 digits or auto" />
              </div>
              <div class="field">
                <label>Territories</label>
                <input type="text" id="wizTerritories" value="${esc(d.territories)}" placeholder="Worldwide" />
              </div>
              <div class="field" style="justify-content:flex-end;">
                <label style="display:flex;align-items:center;gap:8px;cursor:pointer;margin-top:20px;">
                  <input type="checkbox" id="wizExplicit" ${d.explicit ? "checked" : ""} />
                  Contains Explicit Lyrics (Parental Advisory)
                </label>
              </div>
            </div>
          </div>
        `;
      }
      if (step === 2) {
        const am = d.artwork_meta || {};
        return `
          <div class="card">
            <h2 class="card-title" style="margin-bottom:6px;">2. Cover Artwork (3000×3000 RGB PNG/JPEG)</h2>
            <p class="card-sub" style="margin-bottom:14px;">Our binary QC inspector verifies pixel dimensions, 1:1 square ratio, and RGB color mode.</p>
            <div class="upload-zone">
              <img class="cover-preview-lg" src="${esc(d.cover_url || "/uploads/demo_cover_midnight.png")}" alt="Cover preview" />
              <div style="flex:1;">
                <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:8px;">
                  <input type="file" id="wizCoverFile" accept="image/png,image/jpeg" />
                  ${isSandbox ? `<button class="btn btn-soft btn-sm" id="wizUseDemoCover">Use Verified 3000×3000 Demo Cover</button>` : ""}
                </div>
                <div style="font-size:12.5px;color:var(--ink-muted)">
                  ${
                    d.cover_filename
                      ? `Loaded: <strong>${esc(d.cover_filename)}</strong>${am.width ? ` · ${am.width}×${am.height}px ${esc(am.format || "")} (${esc(am.color_mode || "RGB")})` : ""}`
                      : "No artwork uploaded yet."
                  }
                </div>
              </div>
            </div>
          </div>

          <div class="card">
            <div class="card-header">
              <div>
                <h2 class="card-title">Audio Tracks (Lossless WAV / FLAC)</h2>
                <p class="card-sub">Upload 16-bit or 24-bit WAV/FLAC masters (≥44.1kHz). MP3 files will fail DSP QC.</p>
              </div>
              <button class="btn btn-soft btn-sm" id="wizAddTrack">+ Add Track</button>
            </div>
            ${d.tracks.map((tr, i) => `
              <div class="track-card">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
                  <strong>Track #${i + 1}</strong>
                  ${d.tracks.length > 1 ? `<button class="btn btn-danger btn-sm" data-del-track="${i}">Remove</button>` : ""}
                </div>
                <div class="form-grid">
                  <div class="field">
                    <label>Track Title *</label>
                    <input type="text" data-trk-field="title" data-trk-idx="${i}" value="${esc(tr.title)}" placeholder="Track title" />
                  </div>
                  <div class="field">
                    <label>ISRC (optional — auto-assigned on delivery)</label>
                    <input type="text" data-trk-field="isrc" data-trk-idx="${i}" value="${esc(tr.isrc)}" placeholder="US-SB1-26-00001" />
                  </div>
                  <div class="field full">
                    <label>Audio Master (WAV / FLAC)</label>
                    <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
                      <input type="file" data-trk-upload="${i}" accept=".wav,.flac,.mp3,audio/*" />
                      ${isSandbox ? `<button class="btn btn-secondary btn-sm" data-trk-demo="${i}">Attach Verified 44.1kHz WAV Demo</button>` : ""}
                    </div>
                    ${
                      tr.audio_filename
                        ? `<div style="margin-top:8px;font-size:12px;color:var(--ink-muted);">
                             File: <strong>${esc(tr.audio_filename)}</strong>
                             ${tr.audio_meta?.format ? ` · ${esc(tr.audio_meta.format)} ${tr.audio_meta.bit_depth}-bit / ${(tr.audio_meta.sample_rate / 1000).toFixed(1)}kHz` : ""}
                             ${tr.audio_url ? `<div style="margin-top:6px;"><audio controls src="${esc(tr.audio_url)}" style="height:32px;width:100%;max-width:340px;"></audio></div>` : ""}
                           </div>`
                        : ""
                    }
                  </div>
                </div>
              </div>
            `).join("")}
          </div>
        `;
      }
      if (step === 3) {
        const totalPct = d.splits.reduce((s, x) => s + Number(x.percentage || 0), 0);
        const pctOk = Math.abs(totalPct - 100) < 0.01;
        return `
          <div class="card">
            <h2 class="card-title" style="margin-bottom:6px;">3. Target Stores (DSPs)</h2>
            <p class="card-sub" style="margin-bottom:14px;">Select every streaming platform & social audio library for delivery.</p>
            <div class="dsp-grid">
              ${dsps.map((dsp) => {
                const selected = d.dsps.includes(dsp.id);
                return `
                  <label class="dsp-chip ${selected ? "selected" : ""}">
                    <input type="checkbox" data-dsp-toggle="${esc(dsp.id)}" ${selected ? "checked" : ""} />
                    <span class="dsp-dot" style="background:${esc(dsp.color)}"></span>
                    <span>${esc(dsp.name)}</span>
                  </label>
                `;
              }).join("")}
            </div>
          </div>

          <div class="card">
            <div class="card-header">
              <div>
                <h2 class="card-title">Royalty Splits</h2>
                <p class="card-sub">Collaborator splits must equal exactly 100%.</p>
              </div>
              <div style="display:flex;align-items:center;gap:10px;">
                <span class="badge ${pctOk ? "badge-live" : "badge-rejected"}">Total: ${totalPct}%</span>
                <button class="btn btn-soft btn-sm" id="wizAddSplit">+ Add Collaborator</button>
              </div>
            </div>
            ${d.splits.map((sp, i) => `
              <div class="split-row">
                <input type="text" placeholder="Collaborator name" data-spl-field="collaborator_name" data-spl-idx="${i}" value="${esc(sp.collaborator_name)}" />
                <input type="email" placeholder="email@domain.com" data-spl-field="email" data-spl-idx="${i}" value="${esc(sp.email)}" />
                <input type="text" placeholder="Role (Producer, Vocalist)" data-spl-field="role" data-spl-idx="${i}" value="${esc(sp.role)}" />
                <input type="number" min="0" max="100" step="1" data-spl-field="percentage" data-spl-idx="${i}" value="${esc(sp.percentage)}" />
                <button class="btn btn-danger btn-sm" data-del-split="${i}" title="Remove">×</button>
              </div>
            `).join("")}
          </div>
        `;
      }
      // Step 4: Final Review & Deliver
      return `
        <div class="card">
          <h2 class="card-title" style="margin-bottom:6px;">4. Final Review &amp; Submit for Distribution</h2>
          <p class="card-sub" style="margin-bottom:14px;">${isSandbox ? "Deliver immediately in Sandbox mode, route to your Concierge QC Queue, or dispatch via a connected white-label API." : "Once submitted, your release passes automated technical QC and enters our global DSP review &amp; distribution pipeline."}</p>
          ${isSandbox ? `
          <div class="field" style="margin-bottom:16px;">
            <label>DSP Delivery Adapter for this release</label>
            <select id="wizSubmitAdapter">
              ${adapters.map((ad) => `
                <option value="${esc(ad.id)}" ${ad.id === tenant.dsp_adapter ? "selected" : ""}>
                  ${esc(ad.name)} ${ad.configured ? "(Ready)" : "(API key required)"}
                </option>
              `).join("")}
            </select>
          </div>` : ""}
          <div style="background:#f8fafc;border:1px solid var(--border);border-radius:9px;padding:14px;margin-bottom:16px;">
            <strong>Release Summary</strong>
            <div style="margin-top:8px;display:grid;grid-template-columns:1fr 1fr;gap:8px;font-size:13px;">
              <div>Title: <strong>${esc(d.title || "Untitled")}</strong></div>
              <div>Format: <strong>${esc(d.release_type.toUpperCase())}</strong></div>
              <div>Release Date: <strong>${esc(d.release_date)}</strong></div>
              <div>Stores: <strong>${d.dsps.length} DSP(s)</strong></div>
              <div>Tracks: <strong>${d.tracks.length}</strong></div>
              <div>Royalty Splits: <strong>${d.splits.length} collaborator(s)</strong></div>
            </div>
          </div>
          <label style="display:flex;align-items:flex-start;gap:10px;padding:12px;border-radius:9px;background:#f0f6ff;border:1px solid #bfdbfe;margin-bottom:16px;font-size:12.5px;font-weight:500;cursor:pointer;">
            <input type="checkbox" id="wizAgreeTerms" style="margin-top:3px;" />
            <span>I confirm I own or hold written licenses for 100% of the audio masters, samples, and artwork, will not engage in artificial streaming, and agree to the <a href="/terms" target="_blank">Terms of Service</a> &amp; <a href="/privacy" target="_blank">Privacy Policy</a>.</span>
          </label>
          <div style="display:flex;gap:10px;flex-wrap:wrap;">
            <button class="btn btn-secondary" id="wizSaveDraft">Save as Draft</button>
            <button class="btn btn-primary" id="wizSubmitDeliver">Run QC &amp; Distribute Release →</button>
          </div>
        </div>
      `;
    })();

    const qc = state.wizardQC;
    return `
      <div class="stepper">
        ${[
          [1, "Release Details"],
          [2, "Artwork & Audio"],
          [3, "Stores & Splits"],
          [4, "Review & Deliver"],
        ].map(([n, lbl]) => `
          <button class="step-pill ${step === n ? "active" : ""}" data-wiz-step="${n}">
            <span class="step-num">${n}</span><span>${lbl}</span>
          </button>
        `).join("")}
      </div>

      <div class="wizard-layout">
        <div>
          ${stepHtml}
          <div style="display:flex;justify-content:space-between;margin-top:8px;">
            <button class="btn btn-secondary" id="wizPrev" ${step === 1 ? "disabled" : ""}>← Previous</button>
            ${step < 4 ? `<button class="btn btn-primary" id="wizNext">Continue →</button>` : ""}
          </div>
        </div>

        <aside class="card" style="position:sticky;top:76px;">
          <div class="card-header" style="margin-bottom:10px;">
            <h3 class="card-title">Live DSP QC Inspector</h3>
            <button class="btn btn-secondary btn-sm" id="wizRefreshQC">Re-check</button>
          </div>
          ${
            qc
              ? `<div class="qc-score-ring">
                   <div>
                     <div style="font-size:11.5px;color:var(--ink-muted);font-weight:700;">QC READINESS</div>
                     <div style="font-size:22px;font-weight:800;">${qc.score}%</div>
                   </div>
                   <span class="badge ${qc.passed ? "badge-live" : "badge-rejected"}">
                     ${qc.passed ? "Ready to Deliver" : `${qc.error_count} Blocker(s)`}
                   </span>
                 </div>
                 <div class="qc-list">
                   ${qc.checks.map((c) => `
                     <div class="qc-item ${esc(c.status)}">
                       <div class="qc-item-title">
                         <span>${esc(c.label)}</span>
                         <span>${c.status === "pass" ? "✓" : c.status === "warn" ? "!" : "✕"}</span>
                       </div>
                       <div style="margin-top:2px;color:var(--ink-muted)">${esc(c.detail)}</div>
                     </div>
                   `).join("")}
                 </div>`
              : `<div style="color:var(--ink-muted);font-size:13px;">Running DSP checks...</div>`
          }
        </aside>
      </div>
    `;
  }

  // ---- VIEW 4: ARTISTS ROSTER ----
  function renderArtists() {
    const { artists, genres, current_plan } = state.data;
    const hasDemo = artists.some((a) => a.name === "Maya Solis" || a.name === "Kairo & The Echoes");
    return `
      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">Artist Roster</h2>
              <p class="card-sub">${artists.length} of ${current_plan.max_artists} roster slots used (${esc(current_plan.name)})</p>
            </div>
            ${hasDemo ? `<button class="btn btn-secondary btn-sm" id="btnClearDemo">Clear Demo Artists</button>` : ""}
          </div>
          ${artists.map((a) => `
            <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 0;border-bottom:1px solid var(--border);">
              <div style="display:flex;align-items:center;gap:12px;">
                <div style="width:42px;height:42px;border-radius:50%;background:${esc(a.avatar_color)};color:#fff;display:grid;place-items:center;font-weight:800;">
                  ${esc(a.name.slice(0, 2).toUpperCase())}
                </div>
                <div>
                  <div style="font-weight:700">${esc(a.name)}</div>
                  <div style="font-size:12px;color:var(--ink-muted)">${esc(a.genre)} · ${a.release_count} release(s) ${a.instagram_handle ? `· ${esc(a.instagram_handle)}` : ""}</div>
                </div>
              </div>
              <button class="btn btn-danger btn-sm" data-del-artist="${esc(a.id)}">Remove</button>
            </div>
          `).join("") || `<div class="empty-state">No artists yet.</div>`}
        </div>

        <div class="card">
          <h2 class="card-title" style="margin-bottom:14px;">Add New Artist / Act</h2>
          <form id="addArtistForm" class="form-grid">
            <div class="field full">
              <label>Artist / Band Name *</label>
              <input type="text" name="name" required placeholder="e.g., Luna Vega" />
            </div>
            <div class="field">
              <label>Primary Genre</label>
              <select name="genre">
                ${genres.map((g) => `<option value="${esc(g)}">${esc(g)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Instagram Handle</label>
              <input type="text" name="instagram_handle" placeholder="@lunavegamusic" />
            </div>
            <div class="field full">
              <label>Spotify Artist Profile URL (optional)</label>
              <input type="text" name="spotify_url" placeholder="https://open.spotify.com/artist/..." />
            </div>
            <div class="field full">
              <label>Short Bio</label>
              <textarea name="bio" rows="2" placeholder="Artist press bio for EPKs and Smart Links"></textarea>
            </div>
            <div class="field full">
              <button type="submit" class="btn btn-primary">Add to Roster</button>
            </div>
          </form>
        </div>
      </div>
    `;
  }

  // ---- VIEW 5: ROYALTIES & SPLITS ----
  function renderRoyalties() {
    const { royalties, current_plan, wix_context } = state.data;
    const isSandbox = Boolean(wix_context?.sandbox);
    return `
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Lifetime Streams</div>
          <div class="kpi-value">${num(royalties.total_streams)}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Net Royalties Earned</div>
          <div class="kpi-value">${money(royalties.total_net_usd)}</div>
          <div class="kpi-hint">Gross ${money(royalties.total_gross_usd)} · Plan fee ${current_plan.royalty_commission_pct}%</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Total Paid Out</div>
          <div class="kpi-value">${money(royalties.total_paid_usd)}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Available to Withdraw</div>
          <div class="kpi-value" style="color:var(--success)">${money(royalties.available_balance_usd)}</div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">Collaborator Royalty Splits</h2>
              <p class="card-sub">Calculated automatically from each release's split sheet</p>
            </div>
            ${isSandbox ? `<button class="btn btn-soft btn-sm" id="btnSimulateRoyalties">+ Simulate Monthly Statement</button>` : ""}
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Collaborator</th><th>Role</th><th>Earned Share</th></tr></thead>
              <tbody>
                ${royalties.collaborator_earnings.map((c) => `
                  <tr>
                    <td><strong>${esc(c.collaborator_name)}</strong><br><span style="font-size:12px;color:var(--ink-muted)">${esc(c.email)}</span></td>
                    <td>${esc(c.role)}</td>
                    <td><strong>${money(c.earned_usd)}</strong></td>
                  </tr>
                `).join("") || `<tr><td colspan="3" class="empty-state">No split earnings yet.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <h2 class="card-title" style="margin-bottom:12px;">Request Royalty Payout</h2>
          <form id="payoutForm" class="form-grid">
            <div class="field">
              <label>Recipient Name</label>
              <input type="text" name="recipient_name" required value="${esc(state.data.artists[0]?.name || "Rights Holder")}" />
            </div>
            <div class="field">
              <label>Recipient Email</label>
              <input type="email" name="recipient_email" required value="payouts@novawave.io" />
            </div>
            <div class="field">
              <label>Amount (USD)</label>
              <input type="number" name="amount_usd" step="0.01" min="1" max="${royalties.available_balance_usd}" value="${Math.min(250, royalties.available_balance_usd).toFixed(2)}" required />
            </div>
            <div class="field">
              <label>Payout Method</label>
              <select name="method">
                <option>Bank Transfer (ACH)</option>
                <option>PayPal</option>
                <option>Wise / International Wire</option>
              </select>
            </div>
            <div class="field full">
              <button type="submit" class="btn btn-success" ${royalties.available_balance_usd <= 0 ? "disabled" : ""}>Initiate Payout</button>
            </div>
          </form>

          <h3 style="font-size:14px;margin:18px 0 8px;">Recent Payouts</h3>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Recipient</th><th>Method</th><th>Amount</th><th>Status</th></tr></thead>
              <tbody>
                ${royalties.payouts.map((p) => `
                  <tr>
                    <td>${esc(p.recipient_name)}</td>
                    <td>${esc(p.method)}</td>
                    <td><strong>${money(p.amount_usd)}</strong></td>
                    <td><span class="badge badge-${p.status === "paid" ? "live" : "in_review"}">${esc(p.status)}</span></td>
                  </tr>
                `).join("") || `<tr><td colspan="4" style="color:var(--ink-muted)">No payouts yet.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card">
        <h2 class="card-title" style="margin-bottom:12px;">DSP Royalty Statement Ledger</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Period</th><th>Release</th><th>DSP</th><th>Streams</th><th>Gross</th><th>Net</th></tr></thead>
            <tbody>
              ${royalties.entries.slice(0, 25).map((e) => `
                <tr>
                  <td>${esc(e.period)}</td>
                  <td><strong>${esc(e.release_title)}</strong> · ${esc(e.artist_name)}</td>
                  <td>${esc(e.dsp.replace("_", " "))}</td>
                  <td>${num(e.streams)}</td>
                  <td>${money(e.gross_usd)}</td>
                  <td><strong>${money(e.net_usd)}</strong></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  // ---- VIEW 6: CONCIERGE QC QUEUE ----
  function renderQueue() {
    const queued = state.data.releases.filter((r) => r.status === "in_review");
    return `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Pending Concierge QC &amp; Delivery Queue (${queued.length})</h2>
            <p class="card-sub">Review artist submissions, export DDEX ERN 4.3 XML packages for manual/label delivery, and approve or request revisions.</p>
          </div>
        </div>
        ${
          queued.length
            ? queued.map((r) => `
                <div class="track-card" style="background:#fff;padding:16px;">
                  <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap;">
                    <div class="release-cell">
                      <img class="cover-thumb" style="width:68px;height:68px;" src="${esc(r.cover_url || "/uploads/demo_cover_midnight.png")}" />
                      <div>
                        <div style="font-size:16px;font-weight:700">${esc(r.title)} ${statusBadge(r.status)}</div>
                        <div style="font-size:12.5px;color:var(--ink-muted)">
                          ${esc(r.artist_name)} · ${esc(r.genre)} · Drop: ${esc(r.release_date)} · ${r.tracks.length} track(s) · Target DSPs: ${r.dsps.length}
                        </div>
                        <div style="margin-top:6px;font-size:12px;">
                          QC Score: <strong>${r.qc_report?.score ?? 100}%</strong> · Artwork: ${r.artwork_meta?.width || "?"}×${r.artwork_meta?.height || "?"}px ${esc(r.artwork_meta?.format || "")}
                        </div>
                      </div>
                    </div>
                    <div style="display:flex;gap:8px;flex-wrap:wrap;">
                      <button class="btn btn-soft btn-sm" data-action="ddex-export" data-id="${esc(r.id)}">Download DDEX ERN 4.3 XML</button>
                      <button class="btn btn-success btn-sm" data-queue-approve="${esc(r.id)}">Approve &amp; Mark Live</button>
                      <button class="btn btn-danger btn-sm" data-queue-reject="${esc(r.id)}">Request Revisions</button>
                    </div>
                  </div>
                  ${r.tracks.map((tr) => `
                    <div style="margin-top:10px;padding-top:10px;border-top:1px solid var(--border);display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
                      <div style="font-size:12.5px;">
                        <strong>#${tr.track_number} ${esc(tr.title)}</strong>
                        <span style="color:var(--ink-muted)"> · ISRC ${esc(tr.isrc || "Auto")} · ${esc(tr.audio_meta?.format || "WAV")} ${tr.audio_meta?.bit_depth || 16}-bit/${((tr.audio_meta?.sample_rate || 44100) / 1000).toFixed(1)}kHz</span>
                      </div>
                      ${tr.audio_url ? `<audio controls src="${esc(tr.audio_url)}" style="height:30px;"></audio>` : ""}
                    </div>
                  `).join("")}
                </div>
              `).join("")
            : `<div class="empty-state">All caught up! Switch your delivery adapter to <strong>Concierge Queue</strong> in Settings and submit a release to see it appear here.</div>`
        }
      </div>
    `;
  }

  // ---- VIEW 7: SETTINGS, PLANS, ADAPTERS & WIX EMBED ----
  function renderSettings() {
    const { tenant, plans, adapters, public_base_url, presaves, wix_context } = state.data;
    const base = window.location.origin || public_base_url;
    const isSandbox = Boolean(wix_context?.sandbox);
    const activeAdapterObj = adapters.find((a) => a.id === tenant.dsp_adapter) || { name: tenant.dsp_adapter.toUpperCase() };
    return `
      ${
        isSandbox
          ? `<div class="card">
               <div class="card-header">
                 <div>
                   <h2 class="card-title">Pluggable DSP Delivery Backend (Sandbox Controls)</h2>
                   <p class="card-sub">Switch cleanly between instant Sandbox simulation, manual Concierge Queue, or white-label aggregator APIs.</p>
                 </div>
               </div>
               <div class="grid-2">
                 ${adapters.map((ad) => {
                   const active = tenant.dsp_adapter === ad.id;
                   return `
                     <div class="plan-card ${active ? "active" : ""}">
                       <div>
                         <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                           <strong>${esc(ad.name)}</strong>
                           <span class="badge ${ad.configured ? "badge-live" : "badge-in_review"}">${ad.configured ? "Ready" : "Needs API Key"}</span>
                         </div>
                         <p style="font-size:12.5px;color:var(--ink-muted);margin:8px 0 14px;">${esc(ad.description)}</p>
                       </div>
                       <button class="btn ${active ? "btn-primary" : "btn-secondary"} btn-sm" data-set-adapter="${esc(ad.id)}" ${active ? "disabled" : ""}>
                         ${active ? "Active Delivery Backend" : "Use This Adapter"}
                       </button>
                     </div>
                   `;
                 }).join("")}
               </div>
             </div>`
          : `<div class="card">
               <div class="card-header" style="margin-bottom:0;">
                 <div>
                   <h2 class="card-title">Global DSP Distribution Pipeline</h2>
                   <p class="card-sub">Active fulfillment mode: <strong>${esc(activeAdapterObj.name)}</strong> · Automated WAV/FLAC &amp; 3000×3000 QC enabled.</p>
                 </div>
                 <span class="badge badge-live">Live Production</span>
               </div>
             </div>`
      }

      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">${wix_context.platform === "shopify" ? "Shopify App Billing Plans" : "Wix App Market Billing Plans"}</h2>
            <p class="card-sub">${isSandbox ? `Active credits: <strong>${tenant.credits}</strong> · Sandbox plan switcher active.` : `Your subscription is managed securely through <strong>${wix_context.platform === "shopify" ? "Shopify Billing" : "Wix App Market Billing"}</strong>.`}</p>
          </div>
          ${isSandbox ? `<button class="btn btn-soft btn-sm" id="btnBuyCredit">+ Add 1 Release Credit ($19)</button>` : ""}
        </div>
        <div class="grid-3">
          ${plans.map((p) => {
            const active = tenant.plan_id === p.id;
            return `
              <div class="plan-card ${active ? "active" : ""}">
                <div>
                  <div style="display:flex;justify-content:space-between;align-items:center;">
                    <strong>${esc(p.name)}</strong>
                    ${active ? `<span class="badge badge-delivered">Current Plan</span>` : ""}
                  </div>
                  <div class="plan-price">${p.price_monthly === 0 ? "$0" : `$${p.price_monthly}`}<span style="font-size:13px;font-weight:500;color:var(--ink-muted)">/mo</span></div>
                  <p style="font-size:12.5px;color:var(--ink-muted);margin:0 0 12px;">${esc(p.description)}</p>
                  <ul style="padding-left:18px;margin:0 0 16px;font-size:12.5px;color:var(--ink);">
                    <li>Up to ${p.max_artists} artist(s)</li>
                    <li>${p.royalty_commission_pct === 0 ? "Keep 100% of royalties" : `${100 - p.royalty_commission_pct}% royalty share`}</li>
                    <li>${p.ddex_export ? "DDEX ERN 4.3 XML export" : "Standard delivery"}</li>
                    <li>Smart Link &amp; Pre-Save Widget</li>
                  </ul>
                </div>
                ${
                  wix_context.platform === "shopify" && !active && p.price_monthly > 0
                    ? `<button class="btn btn-primary btn-sm" data-shopify-upgrade="${esc(p.id)}">Upgrade via Shopify Billing</button>`
                    : isSandbox
                      ? `<button class="btn ${active ? "btn-secondary" : "btn-primary"} btn-sm" data-set-plan="${esc(p.id)}" ${active ? "disabled" : ""}>
                           ${active ? "Active Plan" : "Switch Plan (Sandbox)"}
                         </button>`
                      : `<button class="btn ${active ? "btn-secondary" : "btn-soft"} btn-sm" disabled>
                           ${active ? "Current Plan" : (wix_context.platform === "shopify" ? "Included" : "Upgrade in Wix Manage Apps")}
                         </button>`
                }
              </div>
            `;
          }).join("")}
        </div>
      </div>

      <div class="card">
        <h2 class="card-title" style="margin-bottom:6px;">${wix_context.platform === "shopify" ? "Shopify Storefront Liquid Embeds" : "Public Artist Portal &amp; Smart Link Embed Code"}</h2>
        <p class="card-sub" style="margin-bottom:12px;">${wix_context.platform === "shopify" ? "Paste either snippet into a Shopify <strong>Custom Liquid</strong> theme section or Page HTML (&lt;&gt;)." : "Paste this HTML code into any Wix Editor <strong>Embed Code</strong> element to launch your public Artist Portal on your site."}</p>
        <div class="code-box">&lt;!-- Public Artist Portal --&gt;
&lt;iframe src="${esc(base)}/portal?instance=${esc(wix_context.instanceId)}" width="100%" height="920" style="border:0;border-radius:14px;" allow="autoplay"&gt;&lt;/iframe&gt;

&lt;!-- Smart Link &amp; Pre-Save Player --&gt;
&lt;iframe src="${esc(base)}/widget?instance=${esc(wix_context.instanceId)}" width="100%" height="720" style="border:0;border-radius:16px;" allow="autoplay"&gt;&lt;/iframe&gt;</div>
      </div>

      <div class="card">
        <h2 class="card-title" style="margin-bottom:10px;">Captured Fan Pre-Saves (${presaves.length})</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Fan Name</th><th>Email</th><th>Release</th><th>Preferred DSP</th><th>Date</th></tr></thead>
            <tbody>
              ${presaves.map((p) => `
                <tr>
                  <td>${esc(p.fan_name || "—")}</td>
                  <td><strong>${esc(p.fan_email)}</strong></td>
                  <td>${esc(p.release_title)}</td>
                  <td><span class="badge badge-delivered">${esc(p.preferred_dsp)}</span></td>
                  <td>${esc(p.created_at.slice(0, 10))}</td>
                </tr>
              `).join("") || `<tr><td colspan="5" class="empty-state">No fan pre-saves recorded yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  // ---- LIVE QC HELPER ----
  async function runLiveQC() {
    if (!state.wizardDraft) return;
    try {
      const res = await api("/api/releases/qc-preview", {
        method: "POST",
        body: JSON.stringify(state.wizardDraft),
      });
      state.wizardQC = res.qc_report;
      if (state.view === "wizard") render();
    } catch (err) {
      console.error(err);
    }
  }

  function syncWizardInputsFromDOM() {
    const d = state.wizardDraft;
    if (!d) return;
    if (state.wizardStep === 1) {
      const g = (id) => document.getElementById(id);
      if (g("wizArtist")) d.artist_id = g("wizArtist").value;
      if (g("wizArtistName")) d.artist_name = g("wizArtistName").value;
      if (g("wizType")) d.release_type = g("wizType").value;
      if (g("wizTitle")) d.title = g("wizTitle").value;
      if (g("wizGenre")) d.genre = g("wizGenre").value;
      if (g("wizDate")) d.release_date = g("wizDate").value;
      if (g("wizLabel")) d.record_label = g("wizLabel").value;
      if (g("wizUpc")) d.upc = g("wizUpc").value;
      if (g("wizTerritories")) d.territories = g("wizTerritories").value;
      if (g("wizExplicit")) d.explicit = g("wizExplicit").checked;
    }
  }

  // ---- EVENT BINDING ----
  function bindViewEvents() {
    document.querySelectorAll("[data-jump]").forEach((el) => {
      el.onclick = () => setView(el.dataset.jump);
    });
    const ovNew = document.getElementById("ovNewRelease");
    if (ovNew) ovNew.onclick = () => setView("wizard");
    const ovWs = document.getElementById("ovGoWidgetSettings");
    if (ovWs) ovWs.onclick = () => window.open(`/widget-settings?instance=${encodeURIComponent(INSTANCE_TOKEN)}`, "_blank");

    // Catalog filters
    document.querySelectorAll("[data-cat-filter]").forEach((btn) => {
      btn.onclick = () => { state.catalogFilter = btn.dataset.catFilter; render(); };
    });

    // Release row actions
    document.querySelectorAll("[data-action]").forEach((btn) => {
      btn.onclick = async () => {
        const action = btn.dataset.action;
        const id = btn.dataset.id;
        try {
          if (action === "ddex-export") {
            window.open(`/api/releases/${encodeURIComponent(id)}/ddex?instance=${encodeURIComponent(INSTANCE_TOKEN)}`, "_blank");
            return;
          }
          if (action === "feature-widget") {
            await api("/api/widget-config", { method: "PUT", body: JSON.stringify({ release_id: id }) });
            toast("Smart Link Site Widget updated to feature this release!", "success");
            await refreshBootstrap();
            return;
          }
          if (action === "edit-release") {
            const rel = state.data.releases.find((r) => r.id === id);
            if (!rel) return;
            state.editingReleaseId = id;
            state.wizardDraft = JSON.parse(JSON.stringify(rel));
            state.wizardStep = 1;
            setView("wizard", { keepDraft: true });
            return;
          }
          if (action === "submit-release") {
            const res = await api(`/api/releases/${encodeURIComponent(id)}/submit`, { method: "POST", body: JSON.stringify({}) });
            toast(res.message || "Release submitted!", "success");
            await refreshBootstrap();
            return;
          }
          if (action === "takedown-release") {
            const res = await api(`/api/releases/${encodeURIComponent(id)}/takedown`, { method: "POST", body: JSON.stringify({ reason: "Artist dashboard takedown" }) });
            toast(res.message || "Takedown processed", "success");
            await refreshBootstrap();
          }
        } catch (err) {
          toast(err.message, "error");
        }
      };
    });

    // Wizard bindings
    if (state.view === "wizard") {
      document.querySelectorAll("[data-wiz-step]").forEach((b) => {
        b.onclick = () => { syncWizardInputsFromDOM(); state.wizardStep = Number(b.dataset.wizStep); render(); runLiveQC(); };
      });
      const prev = document.getElementById("wizPrev");
      if (prev) prev.onclick = () => { syncWizardInputsFromDOM(); state.wizardStep = Math.max(1, state.wizardStep - 1); render(); runLiveQC(); };
      const next = document.getElementById("wizNext");
      if (next) next.onclick = () => { syncWizardInputsFromDOM(); state.wizardStep = Math.min(4, state.wizardStep + 1); render(); runLiveQC(); };
      const refQc = document.getElementById("wizRefreshQC");
      if (refQc) refQc.onclick = () => { syncWizardInputsFromDOM(); runLiveQC(); };

      // Step 2 uploads
      const coverInput = document.getElementById("wizCoverFile");
      if (coverInput) {
        coverInput.onchange = async () => {
          const file = coverInput.files[0];
          if (!file) return;
          const fd = new FormData();
          fd.append("file", file);
          try {
            const res = await api("/api/uploads/artwork", { method: "POST", body: fd });
            state.wizardDraft.cover_filename = res.filename;
            state.wizardDraft.cover_url = res.url;
            state.wizardDraft.artwork_meta = res.meta;
            toast(`Artwork inspected: ${res.meta.width || "?"}×${res.meta.height || "?"}px ${res.meta.format || ""}`, "success");
            await runLiveQC();
          } catch (err) { toast(err.message, "error"); }
        };
      }
      const demoCoverBtn = document.getElementById("wizUseDemoCover");
      if (demoCoverBtn) {
        demoCoverBtn.onclick = () => {
          state.wizardDraft.cover_filename = "demo_cover_midnight.png";
          state.wizardDraft.cover_url = "/uploads/demo_cover_midnight.png";
          toast("Attached verified 3000×3000 RGB PNG cover.", "success");
          runLiveQC();
        };
      }

      const addTrackBtn = document.getElementById("wizAddTrack");
      if (addTrackBtn) {
        addTrackBtn.onclick = () => {
          state.wizardDraft.tracks.push({ title: "", isrc: "", explicit: false, audio_filename: "", audio_url: "", audio_meta: {} });
          render();
        };
      }
      document.querySelectorAll("[data-del-track]").forEach((b) => {
        b.onclick = () => { state.wizardDraft.tracks.splice(Number(b.dataset.delTrack), 1); render(); runLiveQC(); };
      });
      document.querySelectorAll("[data-trk-field]").forEach((inp) => {
        inp.oninput = () => {
          state.wizardDraft.tracks[Number(inp.dataset.trkIdx)][inp.dataset.trkField] = inp.value;
        };
      });
      document.querySelectorAll("[data-trk-upload]").forEach((inp) => {
        inp.onchange = async () => {
          const idx = Number(inp.dataset.trkUpload);
          const file = inp.files[0];
          if (!file) return;
          const fd = new FormData();
          fd.append("file", file);
          try {
            const res = await api("/api/uploads/audio", { method: "POST", body: fd });
            const tr = state.wizardDraft.tracks[idx];
            tr.audio_filename = res.filename;
            tr.audio_url = res.url;
            tr.audio_meta = res.meta;
            if (!tr.title) tr.title = file.name.replace(/\.[^.]+$/, "");
            toast(`Audio inspected: ${res.meta.format || "Audio"} (${res.meta.bit_depth || "?"}-bit)`, "success");
            await runLiveQC();
          } catch (err) { toast(err.message, "error"); }
        };
      });
      document.querySelectorAll("[data-trk-demo]").forEach((b) => {
        b.onclick = () => {
          const idx = Number(b.dataset.trkDemo);
          const tr = state.wizardDraft.tracks[idx];
          tr.audio_filename = "demo_neon_horizon.wav";
          tr.audio_url = "/uploads/demo_neon_horizon.wav";
          if (!tr.title) tr.title = state.wizardDraft.title || `Track ${idx + 1}`;
          toast("Attached verified 44.1kHz 16-bit stereo WAV master.", "success");
          runLiveQC();
        };
      });

      // Step 3 DSPs & Splits
      document.querySelectorAll("[data-dsp-toggle]").forEach((cb) => {
        cb.onchange = () => {
          const id = cb.dataset.dspToggle;
          const set = new Set(state.wizardDraft.dsps);
          if (cb.checked) set.add(id); else set.delete(id);
          state.wizardDraft.dsps = Array.from(set);
          render();
          runLiveQC();
        };
      });
      const addSpl = document.getElementById("wizAddSplit");
      if (addSpl) {
        addSpl.onclick = () => {
          state.wizardDraft.splits.push({ collaborator_name: "", email: "", role: "Producer", percentage: 0 });
          render();
        };
      }
      document.querySelectorAll("[data-del-split]").forEach((b) => {
        b.onclick = () => { state.wizardDraft.splits.splice(Number(b.dataset.delSplit), 1); render(); runLiveQC(); };
      });
      document.querySelectorAll("[data-spl-field]").forEach((inp) => {
        inp.oninput = () => {
          const idx = Number(inp.dataset.splIdx);
          const field = inp.dataset.splField;
          state.wizardDraft.splits[idx][field] = field === "percentage" ? Number(inp.value || 0) : inp.value;
        };
        inp.onblur = () => { render(); runLiveQC(); };
      });

      // Step 4 Save / Submit
      const saveDraftBtn = document.getElementById("wizSaveDraft");
      if (saveDraftBtn) {
        saveDraftBtn.onclick = async () => {
          try {
            const path = state.editingReleaseId ? `/api/releases/${encodeURIComponent(state.editingReleaseId)}` : "/api/releases";
            const method = state.editingReleaseId ? "PUT" : "POST";
            await api(path, { method, body: JSON.stringify(state.wizardDraft) });
            toast("Release saved to catalog as Draft!", "success");
            await refreshBootstrap();
            setView("catalog");
          } catch (err) { toast(err.message, "error"); }
        };
      }
      const deliverBtn = document.getElementById("wizSubmitDeliver");
      if (deliverBtn) {
        deliverBtn.onclick = async () => {
          const agree = document.getElementById("wizAgreeTerms");
          if (agree && !agree.checked) {
            toast("Please confirm rights ownership & agree to the Terms of Service first.", "error");
            return;
          }
          try {
            const chosenAdapter = document.getElementById("wizSubmitAdapter")?.value;
            const path = state.editingReleaseId ? `/api/releases/${encodeURIComponent(state.editingReleaseId)}` : "/api/releases";
            const method = state.editingReleaseId ? "PUT" : "POST";
            const saved = await api(path, { method, body: JSON.stringify(state.wizardDraft) });
            const relId = saved.release.id;
            const res = await api(`/api/releases/${encodeURIComponent(relId)}/submit`, {
              method: "POST",
              body: JSON.stringify({ adapter: chosenAdapter }),
            });
            toast(res.message || "Release distributed!", "success");
            await refreshBootstrap();
            setView(res.release.status === "in_review" ? "queue" : "catalog");
          } catch (err) {
            toast(err.message, "error");
            runLiveQC();
          }
        };
      }
    }

    // Artists form
    const clearDemoBtn = document.getElementById("btnClearDemo");
    if (clearDemoBtn) {
      clearDemoBtn.onclick = async () => {
        try {
          await api("/api/demo/clear", { method: "POST", body: "{}" });
          toast("Demo artists & sample releases cleared!", "success");
          await refreshBootstrap();
        } catch (err) { toast(err.message, "error"); }
      };
    }
    const artistForm = document.getElementById("addArtistForm");
    if (artistForm) {
      artistForm.onsubmit = async (e) => {
        e.preventDefault();
        const fd = new FormData(artistForm);
        const colors = ["#116DFF", "#7C3AED", "#0D9488", "#EA580C", "#DB2777"];
        const payload = Object.fromEntries(fd.entries());
        payload.avatar_color = colors[Math.floor(Math.random() * colors.length)];
        try {
          await api("/api/artists", { method: "POST", body: JSON.stringify(payload) });
          toast("Artist added to roster!", "success");
          await refreshBootstrap();
        } catch (err) { toast(err.message, "error"); }
      };
    }
    document.querySelectorAll("[data-del-artist]").forEach((b) => {
      b.onclick = async () => {
        try {
          await api(`/api/artists/${encodeURIComponent(b.dataset.delArtist)}`, { method: "DELETE" });
          toast("Artist removed.", "success");
          await refreshBootstrap();
        } catch (err) { toast(err.message, "error"); }
      };
    });

    // Royalties
    const simRoy = document.getElementById("btnSimulateRoyalties");
    if (simRoy) {
      simRoy.onclick = async () => {
        try {
          const res = await api("/api/royalties/simulate", { method: "POST", body: JSON.stringify({ period: "2026-12" }) });
          toast(`Added ${res.entries_added} DSP royalty statement entries!`, "success");
          await refreshBootstrap();
        } catch (err) { toast(err.message, "error"); }
      };
    }
    const payForm = document.getElementById("payoutForm");
    if (payForm) {
      payForm.onsubmit = async (e) => {
        e.preventDefault();
        const payload = Object.fromEntries(new FormData(payForm).entries());
        try {
          await api("/api/payouts", { method: "POST", body: JSON.stringify(payload) });
          toast("Payout request initiated!", "success");
          await refreshBootstrap();
        } catch (err) { toast(err.message, "error"); }
      };
    }

    // Concierge Queue actions
    document.querySelectorAll("[data-queue-approve]").forEach((b) => {
      b.onclick = async () => {
        try {
          await api(`/api/releases/${encodeURIComponent(b.dataset.queueApprove)}/review`, {
            method: "POST",
            body: JSON.stringify({ action: "approve", notes: "Passed Concierge QC & delivered to DSPs." }),
          });
          toast("Release approved and published live!", "success");
          await refreshBootstrap();
        } catch (err) { toast(err.message, "error"); }
      };
    });
    document.querySelectorAll("[data-queue-reject]").forEach((b) => {
      b.onclick = async () => {
        try {
          await api(`/api/releases/${encodeURIComponent(b.dataset.queueReject)}/review`, {
            method: "POST",
            body: JSON.stringify({ action: "reject", notes: "Please verify artwork margin and ISRC credits." }),
          });
          toast("Revision request sent to artist.", "success");
          await refreshBootstrap();
        } catch (err) { toast(err.message, "error"); }
      };
    });

    // Settings: adapters, plans, credits
    document.querySelectorAll("[data-set-adapter]").forEach((b) => {
      b.onclick = async () => {
        try {
          await api("/api/tenant", { method: "PATCH", body: JSON.stringify({ dsp_adapter: b.dataset.setAdapter }) });
          toast(`Active delivery backend set to ${b.dataset.setAdapter.toUpperCase()}`, "success");
          await refreshBootstrap();
        } catch (err) { toast(err.message, "error"); }
      };
    });
    document.querySelectorAll("[data-set-plan]").forEach((b) => {
      b.onclick = async () => {
        try {
          await api("/api/tenant", { method: "PATCH", body: JSON.stringify({ plan_id: b.dataset.setPlan }) });
          toast("Wix billing tier updated!", "success");
          await refreshBootstrap();
        } catch (err) { toast(err.message, "error"); }
      };
    });
    document.querySelectorAll("[data-shopify-upgrade]").forEach((b) => {
      b.onclick = async () => {
        try {
          const res = await api("/api/shopify/billing/subscribe", {
            method: "POST",
            body: JSON.stringify({ plan_id: b.dataset.shopifyUpgrade }),
          });
          if (res.confirmation_url) {
            window.open(res.confirmation_url, "_top");
          }
        } catch (err) { toast(err.message, "error"); }
      };
    });
    const buyCred = document.getElementById("btnBuyCredit");
    if (buyCred) {
      buyCred.onclick = async () => {
        try {
          await api("/api/tenant", { method: "PATCH", body: JSON.stringify({ add_credits: 1 }) });
          toast("+1 Release Credit added!", "success");
          await refreshBootstrap();
        } catch (err) { toast(err.message, "error"); }
      };
    }
  }

  // Sidebar nav listeners
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => setView(btn.dataset.view));
  });
  document.getElementById("topNewReleaseBtn").addEventListener("click", () => setView("wizard"));

  refreshBootstrap().catch((err) => {
    document.getElementById("viewRoot").innerHTML = `<div class="card">Error loading SoundBridge: ${esc(err.message)}</div>`;
  });
})();
