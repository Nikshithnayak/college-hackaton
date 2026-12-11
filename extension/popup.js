const API_BASE = "http://127.0.0.1:8000";
const APP_BASE = "http://localhost:3000";

let activePageUrl = "";
let selectedMediaUrl = null;

async function checkBackend() {
  const pill = document.getElementById("healthStatus");
  try {
    const res = await fetch(`${API_BASE}/api/health`);
    if (res.ok) {
      pill.textContent = "API Online";
      pill.classList.add("ok");
      return true;
    }
  } catch (_) {}
  pill.textContent = "API Offline";
  pill.classList.add("err");
  return false;
}

function renderMediaGrid(candidates) {
  const grid = document.getElementById("mediaGrid");
  grid.innerHTML = "";

  const noneCard = document.createElement("div");
  noneCard.className = "media-item media-none selected";
  noneCard.textContent = "Page / Text Only";
  noneCard.onclick = () => {
    selectedMediaUrl = null;
    document.querySelectorAll(".media-item").forEach((el) => el.classList.remove("selected"));
    noneCard.classList.add("selected");
  };
  grid.appendChild(noneCard);

  candidates.forEach((item, idx) => {
    const card = document.createElement("div");
    card.className = "media-item";
    const img = document.createElement("img");
    img.src = item.url;
    img.alt = item.label;
    card.appendChild(img);
    card.onclick = () => {
      selectedMediaUrl = item.url;
      document.querySelectorAll(".media-item").forEach((el) => el.classList.remove("selected"));
      card.classList.add("selected");
    };
    if (idx === 0) {
      selectedMediaUrl = item.url;
      noneCard.classList.remove("selected");
      card.classList.add("selected");
    }
    grid.appendChild(card);
  });
}

async function initPopup() {
  await checkBackend();
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.id || !tab.url || !tab.url.startsWith("http")) {
    document.getElementById("errorMsg").textContent = "Open an http/https webpage to scan.";
    document.getElementById("scanBtn").disabled = true;
    return;
  }

  activePageUrl = tab.url;
  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      files: ["content.js"]
    });
    const payload = results && results[0] && results[0].result;
    if (payload) {
      document.getElementById("captionBox").value = payload.caption || "";
      renderMediaGrid(payload.mediaCandidates || []);
    }
  } catch (err) {
    document.getElementById("captionBox").value = tab.title || "";
    renderMediaGrid([]);
  }
}

async function tryUploadDirectBlob(mediaUrl, captionText, pageUrl) {
  if (!mediaUrl) return null;
  try {
    const mediaResp = await fetch(mediaUrl);
    if (!mediaResp.ok) return null;
    const blob = await mediaResp.blob();
    if (!blob || blob.size === 0 || blob.size > 40 * 1024 * 1024) return null;

    const ext = blob.type.includes("png")
      ? "png"
      : blob.type.includes("webp")
      ? "webp"
      : blob.type.includes("mp4")
      ? "mp4"
      : "jpg";
    const form = new FormData();
    form.append("file", blob, `extension_capture.${ext}`);
    if (captionText) form.append("caption", captionText);
    form.append("source_type", "extension");
    if (pageUrl) form.append("input_url", pageUrl);

    const apiResp = await fetch(`${API_BASE}/api/analyze`, { method: "POST", body: form });
    const data = await apiResp.json();
    if (apiResp.ok && data.job_id) return data;
  } catch (_) {}
  return null;
}

document.getElementById("scanBtn").addEventListener("click", async () => {
  const btn = document.getElementById("scanBtn");
  const errEl = document.getElementById("errorMsg");
  errEl.textContent = "";
  btn.disabled = true;
  btn.textContent = "Submitting...";

  const captionText = document.getElementById("captionBox").value.trim() || null;

  try {
    // Prefer direct browser-captured bytes when accessible (bypasses CDN/login walls)
    let data = await tryUploadDirectBlob(selectedMediaUrl, captionText, activePageUrl);

    if (!data) {
      const resp = await fetch(`${API_BASE}/api/analyze/url`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: activePageUrl,
          media_url: selectedMediaUrl && selectedMediaUrl.startsWith("http") ? selectedMediaUrl : null,
          caption: captionText,
          source_type: "extension"
        })
      });
      data = await resp.json();
      if (!resp.ok || !data.job_id) {
        throw new Error(data.detail || "Failed to queue analysis.");
      }
    }

    chrome.tabs.create({ url: `${APP_BASE}/?job=${encodeURIComponent(data.job_id)}` });
    window.close();
  } catch (err) {
    errEl.textContent = err.message || "Unable to reach backend.";
    btn.disabled = false;
    btn.textContent = "Verify Media & Claims Live";
  }
});

initPopup();
