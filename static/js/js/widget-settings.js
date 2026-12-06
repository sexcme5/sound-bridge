(() => {
  const params = new URLSearchParams(window.location.search);
  const INSTANCE = params.get("instance") || params.get("instanceId") || "demo-wix-site";

  function readFormConfig() {
    return {
      release_id: document.getElementById("cfgRelease").value,
      theme: document.getElementById("cfgTheme").value,
      layout: document.getElementById("cfgLayout").value,
      accent_color: document.getElementById("cfgAccent").value,
      cta_text: document.getElementById("cfgCta").value,
      show_audio_preview: document.getElementById("cfgAudio").checked,
      show_countdown: document.getElementById("cfgCountdown").checked,
      show_presave_form: document.getElementById("cfgPresave").checked,
    };
  }

  function broadcastLivePreview() {
    const cfg = readFormConfig();
    const base = window.location.origin;
    const widgetUrl = `${base}/widget?instance=${encodeURIComponent(INSTANCE)}&release=${encodeURIComponent(cfg.release_id)}`;
    document.getElementById("embedSnippet").textContent =
      `<iframe src="${widgetUrl}" width="100%" height="680" style="border:0;border-radius:16px;" allow="autoplay"></iframe>`;

    if (window.parent && window.parent !== window) {
      window.parent.postMessage({ type: "SOUNDBRIDGE_WIDGET_SETTINGS", config: cfg }, "*");
    }
  }

  async function init() {
    const resp = await fetch("/api/bootstrap", { headers: { "X-Wix-Instance": INSTANCE } });
    const data = await resp.json();
    const sel = document.getElementById("cfgRelease");
    sel.innerHTML = (data.releases || []).map((r) => `<option value="${r.id}">${r.title} (${r.artist_name} · ${r.status})</option>`).join("");

    const cfg = data.widget_config || {};
    if (cfg.release_id) sel.value = cfg.release_id;
    document.getElementById("cfgTheme").value = cfg.theme || "dark";
    document.getElementById("cfgLayout").value = cfg.layout || "card";
    document.getElementById("cfgAccent").value = cfg.accent_color || "#7C3AED";
    document.getElementById("cfgCta").value = cfg.cta_text || "Listen & Pre-Save Now";
    document.getElementById("cfgAudio").checked = Boolean(cfg.show_audio_preview);
    document.getElementById("cfgCountdown").checked = Boolean(cfg.show_countdown);
    document.getElementById("cfgPresave").checked = Boolean(cfg.show_presave_form);

    broadcastLivePreview();
  }

  document.getElementById("settingsForm").addEventListener("input", broadcastLivePreview);
  document.getElementById("settingsForm").addEventListener("change", broadcastLivePreview);

  document.getElementById("settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const cfg = readFormConfig();
    const status = document.getElementById("saveStatus");
    const resp = await fetch("/api/widget-config", {
      method: "PUT",
      headers: { "Content-Type": "application/json", "X-Wix-Instance": INSTANCE },
      body: JSON.stringify(cfg),
    });
    if (resp.ok) {
      status.textContent = "✓ Saved to Wix site widget configuration!";
      broadcastLivePreview();
      setTimeout(() => { status.textContent = ""; }, 2500);
    } else {
      status.textContent = "Failed to save settings.";
    }
  });

  init();
})();
