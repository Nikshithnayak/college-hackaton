"""External fact-check, news, archive, Agent-Reach Exa/Reddit, and encyclopedia lookups."""

from __future__ import annotations

import re
from urllib.parse import quote_plus, urlparse

import feedparser
import httpx

from app.db.database import Database
from app.schemas.analysis import GroundedSource


STOP_WORDS = {
    "the", "and", "for", "that", "this", "with", "from", "have", "were", "been",
    "breaking", "watch", "video", "photo", "image", "audio", "clip", "viral",
    "test", "says", "said", "about", "into", "just", "over", "after", "before",
    "what", "when", "where", "which", "while", "their", "there", "these", "those",
}


def extract_search_keywords(query: str, max_terms: int = 7) -> list[str]:
    tokens = re.findall(r"[A-Za-z0-9]{3,}", query)
    filtered = [t for t in tokens if t.lower() not in STOP_WORDS]
    deduped = list(dict.fromkeys(filtered or tokens))
    return deduped[:max_terms]


def search_google_factcheck(query: str, api_key: str | None, limit: int = 5) -> list[GroundedSource]:
    """Query Google Fact Check Tools API if an API key is configured."""
    clean_q = " ".join(query.strip().split())[:180]
    if not api_key or len(clean_q) < 4:
        return []

    url = "https://factchecktools.googleapis.com/v1alpha1/claims:search"
    params = {"query": clean_q, "pageSize": limit, "key": api_key}
    sources: list[GroundedSource] = []
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(url, params=params)
            if resp.status_code != 200:
                return []
            data = resp.json()
    except Exception:
        return []

    for claim in data.get("claims", []) or []:
        claim_text = str(claim.get("text") or "")
        for rev in claim.get("claimReview", []) or []:
            review_url = rev.get("url")
            if not review_url:
                continue
            pub_name = ((rev.get("publisher") or {}).get("name")) or "Fact-Checker"
            sources.append(
                GroundedSource(
                    title=str(rev.get("title") or claim_text or "Fact Check Review")[:160],
                    url=str(review_url),
                    publisher=str(pub_name),
                    rating=str(rev.get("textualRating") or "") or None,
                    snippet=claim_text[:220] or None,
                    source_kind="factcheck_api",
                )
            )
            if len(sources) >= limit:
                return sources
    return sources


def search_gdelt_news(query: str, limit: int = 5) -> list[GroundedSource]:
    """Search global news coverage via keyless GDELT Doc 2.0 API."""
    terms = extract_search_keywords(query, max_terms=6)
    if len(terms) < 2:
        return []
    gdelt_query = " ".join(terms)
    url = "https://api.gdeltproject.org/api/v2/doc/doc"
    params = {
        "query": gdelt_query,
        "mode": "ArtList",
        "maxrecords": limit,
        "format": "json",
        "sort": "HybridRel",
    }
    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(url, params=params)
            if resp.status_code != 200:
                return []
            data = resp.json()
    except Exception:
        return []

    sources: list[GroundedSource] = []
    for art in data.get("articles", []) or []:
        art_url = art.get("url")
        title = art.get("title")
        if not art_url or not title:
            continue
        sources.append(
            GroundedSource(
                title=str(title)[:160],
                url=str(art_url),
                publisher=str(art.get("domain") or "") or None,
                snippet=f"Published: {art.get('seendate', '')}" if art.get("seendate") else None,
                source_kind="gdelt",
            )
        )
    return sources


def search_google_news_rss(query: str, limit: int = 5) -> list[GroundedSource]:
    """Search Google News RSS feed (keyless) for corroborating or debunking reporting."""
    terms = extract_search_keywords(query, max_terms=7)
    if not terms:
        return []
    rss_url = f"https://news.google.com/rss/search?q={quote_plus(' '.join(terms))}&hl=en-US&gl=US&ceid=US:en"
    try:
        with httpx.Client(timeout=8.0, follow_redirects=True) as client:
            resp = client.get(rss_url, headers={"User-Agent": "VeriLens/1.0"})
            if resp.status_code != 200:
                return []
            parsed = feedparser.parse(resp.text)
    except Exception:
        return []

    lower_terms = [t.lower() for t in terms]
    min_overlap = 2 if len(lower_terms) >= 3 else 1
    sources: list[GroundedSource] = []
    for entry in (parsed.entries or [])[: limit * 3]:
        link = str(getattr(entry, "link", "") or "").strip()
        title = str(getattr(entry, "title", "") or "").strip()
        if not link or not title:
            continue
        title_l = title.lower()
        if sum(1 for t in lower_terms if t in title_l) < min_overlap:
            continue
        pub = None
        if getattr(entry, "source", None) and isinstance(entry.source, dict):
            pub = entry.source.get("title")
        sources.append(
            GroundedSource(
                title=title[:160],
                url=link,
                publisher=str(pub) if pub else "Google News",
                snippet=str(getattr(entry, "published", "") or "") or None,
                source_kind="rss",
            )
        )
        if len(sources) >= limit:
            break
    return sources


def search_wikipedia_context(query: str, limit: int = 2) -> list[GroundedSource]:
    """Query keyless Wikipedia Action API for authoritative background context on entities/events."""
    terms = extract_search_keywords(query, max_terms=5)
    if len(terms) < 2:
        return []
    url = "https://en.wikipedia.org/w/api.php"
    params = {
        "action": "query",
        "list": "search",
        "srsearch": " ".join(terms),
        "srlimit": limit,
        "format": "json",
        "utf8": 1,
    }
    try:
        with httpx.Client(timeout=7.0) as client:
            resp = client.get(url, params=params, headers={"User-Agent": "VeriLens/1.0 (https://localhost:3000)"})
            if resp.status_code != 200:
                return []
            data = resp.json()
    except Exception:
        return []

    sources: list[GroundedSource] = []
    for hit in (data.get("query") or {}).get("search", []) or []:
        title = str(hit.get("title") or "").strip()
        if not title:
            continue
        snippet = re.sub(r"<[^>]+>", "", str(hit.get("snippet") or "")).strip()
        page_url = f"https://en.wikipedia.org/wiki/{quote_plus(title.replace(' ', '_'))}"
        sources.append(
            GroundedSource(
                title=f"Wikipedia: {title}",
                url=page_url,
                publisher="Wikipedia",
                snippet=snippet[:220] or None,
                source_kind="wikipedia",
            )
        )
    return sources


def check_wayback_snapshot(target_url: str | None) -> GroundedSource | None:
    """Query keyless Internet Archive Wayback Availability API to find earliest/closest archived snapshot."""
    if not target_url or not target_url.startswith("http"):
        return None
    try:
        with httpx.Client(timeout=6.0) as client:
            resp = client.get("https://archive.org/wayback/available", params={"url": target_url})
            if resp.status_code != 200:
                return None
            data = resp.json()
    except Exception:
        return None

    snap = ((data.get("archived_snapshots") or {}).get("closest")) or {}
    if not snap.get("available") or not snap.get("url"):
        return None
    ts = str(snap.get("timestamp") or "")
    fmt_ts = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}" if len(ts) >= 8 else ts
    return GroundedSource(
        title=f"Wayback Archive Snapshot ({fmt_ts})",
        url=str(snap["url"]),
        publisher="Internet Archive",
        snippet=f"Archived web snapshot recorded on {fmt_ts} for submitted URL.",
        source_kind="wayback",
    )


def search_local_radar_matches(db: Database, query: str, limit: int = 3) -> list[GroundedSource]:
    """Match extracted claim keywords against fact-checks already indexed in the Live Radar DB."""
    terms = [t.lower() for t in extract_search_keywords(query, max_terms=8)]
    if len(terms) < 2:
        return []

    min_hits = max(2, (len(terms) + 1) // 2)
    candidates = db.list_radar_items(limit=60)
    scored: list[tuple[int, dict]] = []
    for item in candidates:
        haystack = f"{item.get('title', '')} {item.get('claim_text', '')}".lower()
        hits = sum(1 for t in terms if t in haystack)
        if hits >= min_hits:
            scored.append((hits, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    out: list[GroundedSource] = []
    for _, item in scored[:limit]:
        out.append(
            GroundedSource(
                title=str(item["title"])[:160],
                url=str(item["external_url"]),
                publisher=str(item["publisher"]),
                rating=item.get("rating_raw"),
                snippet=str(item.get("claim_text") or "")[:220],
                source_kind="rss",
            )
        )
    return out


def search_wikimedia_commons(query: str, limit: int = 2) -> list[GroundedSource]:
    """Query keyless Wikimedia Commons API for public-domain/historical visual archive matches."""
    terms = extract_search_keywords(query, max_terms=5)
    if len(terms) < 2:
        return []
    url = "https://commons.wikimedia.org/w/api.php"
    params = {
        "action": "query",
        "list": "search",
        "srnamespace": 6,
        "srsearch": " ".join(terms),
        "srlimit": limit,
        "format": "json",
        "utf8": 1,
    }
    try:
        with httpx.Client(timeout=7.0) as client:
            resp = client.get(url, params=params, headers={"User-Agent": "VeriLens/1.0 (https://localhost:3000)"})
            if resp.status_code != 200:
                return []
            data = resp.json()
    except Exception:
        return []

    sources: list[GroundedSource] = []
    for hit in (data.get("query") or {}).get("search", []) or []:
        title = str(hit.get("title") or "").strip()
        if not title:
            continue
        snippet = re.sub(r"<[^>]+>", "", str(hit.get("snippet") or "")).strip()
        page_url = f"https://commons.wikimedia.org/wiki/{quote_plus(title.replace(' ', '_'))}"
        sources.append(
            GroundedSource(
                title=f"Commons Archive: {title.replace('File:', '')[:120]}",
                url=page_url,
                publisher="Wikimedia Commons",
                snippet=snippet[:220] or "Archival media file indexed on Wikimedia Commons.",
                source_kind="commons",
            )
        )
    return sources


def search_exa_context(query: str, limit: int = 3) -> list[GroundedSource]:
    """Search live web via Agent-Reach Exa neural MCP channel (no API key)."""
    from app.services.scraping.scraper_router import search_web_via_exa

    terms = extract_search_keywords(query, max_terms=6)
    search_q = " ".join(terms) if len(terms) >= 2 else " ".join(query.strip().split())[:140]
    if len(search_q) < 4:
        return []

    rows = search_web_via_exa(search_q, limit=limit)
    out: list[GroundedSource] = []
    for item in rows:
        url = str(item.get("url") or "").strip()
        title = str(item.get("title") or "").strip()
        if not url or not title:
            continue
        dom = (urlparse(url).hostname or "").replace("www.", "") or "Exa Web"
        out.append(
            GroundedSource(
                title=title[:160],
                url=url,
                publisher=dom,
                snippet=str(item.get("text") or "")[:220] or None,
                source_kind="exa",
            )
        )
    return out


def search_reddit_context(query: str, limit: int = 2) -> list[GroundedSource]:
    """Search public Reddit discussions via Agent-Reach RedditChannel."""
    from app.services.scraping.scraper_router import search_reddit_via_agent_reach

    terms = extract_search_keywords(query, max_terms=5)
    search_q = " ".join(terms) if len(terms) >= 2 else " ".join(query.strip().split())[:120]
    if len(search_q) < 4:
        return []

    rows = search_reddit_via_agent_reach(search_q, limit=limit)
    out: list[GroundedSource] = []
    for item in rows:
        url = str(item.get("url") or "").strip()
        title = str(item.get("title") or "").strip()
        if not url or not title:
            continue
        out.append(
            GroundedSource(
                title=title[:160],
                url=url,
                publisher="Reddit",
                snippet=str(item.get("text") or "")[:220] or None,
                source_kind="reddit",
            )
        )
    return out
