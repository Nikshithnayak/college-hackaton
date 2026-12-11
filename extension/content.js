(() => {
  function pickBestCaption() {
    const selectors = [
      '[data-testid="tweetText"]',
      "article h1",
      "h1",
      'meta[property="og:description"]',
      'meta[name="description"]'
    ];
    const parts = [];
    if (document.title) parts.push(document.title.trim());

    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (!el) continue;
      const val =
        el.tagName === "META"
          ? el.getAttribute("content")
          : el.innerText || el.textContent;
      if (val && val.trim() && !parts.includes(val.trim())) {
        parts.push(val.trim());
      }
      if (parts.join(" ").length > 450) break;
    }
    return parts.join(" — ").slice(0, 700);
  }

  function pickMediaCandidates() {
    const candidates = [];
    const seen = new Set();

    document.querySelectorAll("img").forEach((img) => {
      const src = img.currentSrc || img.src;
      if (!src || !src.startsWith("http") || seen.has(src)) return;
      const rect = img.getBoundingClientRect();
      const area = rect.width * rect.height;
      if (rect.width >= 180 && rect.height >= 140) {
        seen.add(src);
        candidates.push({
          kind: "image",
          url: src,
          label: (img.alt || "Page Image").slice(0, 50),
          area
        });
      }
    });

    document.querySelectorAll("video").forEach((vid) => {
      const src = vid.currentSrc || vid.src || vid.poster;
      if (!src || !src.startsWith("http") || seen.has(src)) return;
      const rect = vid.getBoundingClientRect();
      seen.add(src);
      candidates.push({
        kind: "video",
        url: src,
        label: "Video / Poster Frame",
        area: Math.max(rect.width * rect.height, 40000)
      });
    });

    candidates.sort((a, b) => b.area - a.area);
    return candidates.slice(0, 5);
  }

  return {
    pageUrl: window.location.href,
    title: document.title || "",
    caption: pickBestCaption(),
    mediaCandidates: pickMediaCandidates()
  };
})();
