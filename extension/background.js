const API_BASE = "http://127.0.0.1:8000";
const APP_BASE = "http://localhost:3000";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "verilens-verify-media",
    title: "Verify Deepfake & Context with VeriLens",
    contexts: ["image", "video", "audio", "selection", "page"]
  });
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId !== "verilens-verify-media" || !tab || !tab.url) {
    return;
  }

  const payload = {
    url: tab.url,
    media_url: info.srcUrl || null,
    caption: info.selectionText || tab.title || null,
    source_type: "extension"
  };

  try {
    const resp = await fetch(`${API_BASE}/api/analyze/url`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await resp.json();
    if (!resp.ok || !data.job_id) {
      const msg = encodeURIComponent(data.detail || "Unable to submit verification job.");
      chrome.tabs.create({ url: `${APP_BASE}/?ext_error=${msg}` });
      return;
    }
    chrome.tabs.create({ url: `${APP_BASE}/?job=${encodeURIComponent(data.job_id)}` });
  } catch (err) {
    const msg = encodeURIComponent(
      "VeriLens backend is offline on http://127.0.0.1:8000. Start FastAPI first."
    );
    chrome.tabs.create({ url: `${APP_BASE}/?ext_error=${msg}` });
  }
});
