(() => {
  const params = new URLSearchParams(window.location.search);
  const instance = params.get("instance") || params.get("instanceId") || "demo-wix-site";
  let releaseParam = params.get("release") || "";
  const pathMatch = window.location.pathname.match(/^\/smartlink\/([^/]+)/);
  if (pathMatch) releaseParam = decodeURIComponent(pathMatch[1]);

  let currentData = null;
  let audioEl = null;
  let countdownTimer = null;

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function loadWidget(overrideConfig = null) {
    const q = new URLSearchParams({ instance });
    if (overrideConfig?.release_id || releaseParam) {
      q.set("release", overrideConfig?.release_id || releaseParam);
    }
    const resp = await fetch(`/api/public/widget?${q.toString()}`);
    currentData = await resp.json();
    if (overrideConfig) {
      currentData.config = { ...currentData.config, ...overrideConfig };
    }
    renderWidget();
  }

  function renderWidget() {
    const root = document.getElementById("widgetRoot");
    if (!currentData || !currentData.release) {
      root.innerHTML = `<div class="smart-card"><div class="card-body">No published release found yet. Create and distribute a release in SoundBridge Dashboard.</div></div>`;
      return;
    }

    const cfg = currentData.config || {};
    const rel = currentData.release;
    const dsps = currentData.dsps || [];
    const dspMap = Object.fromEntries(dsps.map((d) => [d.id, d]));

    document.body.className = `theme-${cfg.theme || "dark"}`;
    document.documentElement.style.setProperty("--accent", cfg.accent_color || "#7C3AED");

    const releaseDateMs = new Date(`${(rel.release_date || "").slice(0, 10)}T00:00:00Z`).getTime();
    const isUpcoming = !Number.isNaN(releaseDateMs) && releaseDateMs > Date.now();
    const firstTrack = (rel.tracks || [])[0];
    const links = rel.dsp_links || {};
    const dspEntries = Object.keys(links).length
      ? Object.entries(links)
      : (rel.dsps || ["spotify", "apple_music"]).map((id) => [id, "#"]);

    root.innerHTML = `
      <div class="smart-card ${cfg.layout === "wide" ? "layout-wide" : ""}">
        <div class="cover-hero">
          <img src="${esc(rel.cover_url || "/uploads/demo_cover_midnight.png")}" alt="${esc(rel.title)}" />
          <div class="cover-pill">${isUpcoming ? "Upcoming Pre-Save" : esc(rel.release_type.toUpperCase())}</div>
        </div>
        <div class="card-body">
          <h1 class="rel-title">${esc(rel.title)}</h1>
          <div class="rel-artist">${esc(rel.artist_name)} · ${esc(rel.genre)}</div>
          <div class="cta-caption">${esc(cfg.cta_text || "Listen & Pre-Save Now")}</div>

          ${
            cfg.show_countdown && isUpcoming
              ? `<div class="countdown-box" id="countdownBox">
                   <div class="cd-cell"><div class="cd-num" id="cdDays">00</div><div class="cd-lbl">Days</div></div>
                   <div class="cd-cell"><div class="cd-num" id="cdHours">00</div><div class="cd-lbl">Hours</div></div>
                   <div class="cd-cell"><div class="cd-num" id="cdMins">00</div><div class="cd-lbl">Mins</div></div>
                   <div class="cd-cell"><div class="cd-num" id="cdSecs">00</div><div class="cd-lbl">Secs</div></div>
                 </div>`
              : ""
          }

          ${
            cfg.show_audio_preview && firstTrack?.audio_url
              ? `<div class="preview-bar">
                   <button class="play-btn" id="playPreviewBtn" aria-label="Play audio preview">▶</button>
                   <div class="preview-meta">
                     <div class="preview-title">Preview: ${esc(firstTrack.title || rel.title)}</div>
                     <div class="preview-sub" id="previewStatus">Lossless master preview · Tap to listen</div>
                   </div>
                 </div>`
              : ""
          }

          <div class="dsp-list">
            ${dspEntries.map(([dspId, url]) => {
              const meta = dspMap[dspId] || { name: dspId, color: "#116DFF" };
              return `
                <a class="dsp-btn" href="${esc(url)}" target="_blank" rel="noopener" data-dsp-click="${esc(dspId)}">
                  <span class="dsp-left">
                    <span class="dsp-dot" style="background:${esc(meta.color)}"></span>
                    <span>${esc(meta.name)}</span>
                  </span>
                  <span class="dsp-go">${isUpcoming ? "Pre-Save" : "Play"}</span>
                </a>
              `;
            }).join("")}
          </div>

          ${
            cfg.show_presave_form
              ? `<div class="presave-box">
                   <div class="presave-title">${isUpcoming ? "Pre-Save & Get Notified on Release Day" : "Join Artist Drop Alerts"}</div>
                   <form class="presave-form" id="presaveForm">
                     <input type="text" name="fan_name" placeholder="Your name (optional)" />
                     <input type="email" name="fan_email" required placeholder="Your email address" />
                     <select name="preferred_dsp">
                       <option value="spotify">Spotify</option>
                       <option value="apple_music">Apple Music</option>
                       <option value="amazon_music">Amazon Music</option>
                       <option value="deezer">Deezer</option>
                     </select>
                     <button type="submit" class="presave-submit">${isUpcoming ? "Lock In Pre-Save" : "Notify Me on Next Drop"}</button>
                   </form>
                   <div class="presave-msg" id="presaveMsg"></div>
                 </div>`
              : ""
          }

          <div class="powered">Powered by SoundBridge · Music Distribution for Wix</div>
        </div>
      </div>
    `;

    // Bind audio preview
    const playBtn = document.getElementById("playPreviewBtn");
    if (playBtn && firstTrack?.audio_url) {
      if (audioEl) { audioEl.pause(); audioEl = null; }
      audioEl = new Audio(firstTrack.audio_url);
      audioEl.onended = () => {
        playBtn.textContent = "▶";
        const st = document.getElementById("previewStatus");
        if (st) st.textContent = "Preview finished · Tap to replay";
      };
      playBtn.onclick = () => {
        const st = document.getElementById("previewStatus");
        if (audioEl.paused) {
          audioEl.play().catch(() => {});
          playBtn.textContent = "⏸";
          if (st) st.textContent = "Playing preview...";
        } else {
          audioEl.pause();
          playBtn.textContent = "▶";
          if (st) st.textContent = "Paused";
        }
      };
    }

    // Bind DSP click analytics
    document.querySelectorAll("[data-dsp-click]").forEach((a) => {
      a.addEventListener("click", () => {
        fetch("/api/public/click", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ release_id: rel.id, dsp: a.dataset.dspClick }),
        }).catch(() => {});
      });
    });

    // Bind Pre-Save submission
    const psForm = document.getElementById("presaveForm");
    if (psForm) {
      psForm.onsubmit = async (e) => {
        e.preventDefault();
        const fd = new FormData(psForm);
        const msg = document.getElementById("presaveMsg");
        try {
          const resp = await fetch("/api/public/presave", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              release_id: rel.id,
              fan_name: fd.get("fan_name"),
              fan_email: fd.get("fan_email"),
              preferred_dsp: fd.get("preferred_dsp"),
            }),
          });
          const json = await resp.json();
          if (!resp.ok) throw new Error(json.error || "Failed to save");
          msg.textContent = "✓ You're locked in! Saved to the artist's Wix Pre-Save list.";
          psForm.reset();
        } catch (err) {
          msg.textContent = err.message;
        }
      };
    }

    // Countdown tick
    clearInterval(countdownTimer);
    if (cfg.show_countdown && isUpcoming) {
      const tick = () => {
        const diff = Math.max(0, releaseDateMs - Date.now());
        const d = Math.floor(diff / 86400000);
        const h = Math.floor((diff % 86400000) / 3600000);
        const m = Math.floor((diff % 3600000) / 60000);
        const s = Math.floor((diff % 60000) / 1000);
        const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = String(v).padStart(2, "0"); };
        set("cdDays", d); set("cdHours", h); set("cdMins", m); set("cdSecs", s);
      };
      tick();
      countdownTimer = setInterval(tick, 1000);
    }
  }

  // Real-time live preview sync from Wix Editor Settings Panel
  window.addEventListener("message", (event) => {
    if (event.data && event.data.type === "SOUNDBRIDGE_WIDGET_SETTINGS") {
      loadWidget(event.data.config);
    }
  });

  loadWidget();
})();
