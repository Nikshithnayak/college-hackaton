"""Live Viral Claim & Fact-Check Radar aggregator pulling real RSS, GDELT, and Fact Check feeds."""

from __future__ import annotations

import hashlib
import re
from typing import Any

import feedparser
import httpx
from bs4 import BeautifulSoup

from app.core.config import Settings
from app.db.database import Database
from app.services.scraping.scraper_router import (
    search_reddit_via_agent_reach,
    search_web_via_exa,
    search_x_via_xreach,
)


FACTCHECK_RSS_FEEDS: list[tuple[str, str]] = [
    ("PolitiFact", "https://www.politifact.com/feed/"),
    ("Snopes", "https://www.snopes.com/feed/"),
    ("AltNews", "https://www.altnews.in/feed/"),
    ("FactCheck.org", "https://www.factcheck.org/feed/rss/"),
    ("FullFact", "https://fullfact.org/feed/"),
    ("LeadStories", "https://leadstories.com/atom.xml"),
    ("BoomLive", "https://www.boomlive.in/feed"),
    ("CheckYourFact", "https://checkyourfact.com/feed/"),
]


def _stable_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]


def _classify_threat(title: str, summary: str) -> str:
    text = f"{title} {summary}".lower()
    if any(k in text for k in ("voice", "audio", "cloned", "deepfake video", "lip sync", "video clip", "reel", "footage")):
        if any(k in text for k in ("ai", "deepfake", "cloned", "synthetic", "generated")):
            return "Voice / Video Deepfake"
        return "Out-of-Context Media"
    if any(k in text for k in ("ai-generated", "ai image", "midjourney", "photoshopped", "edited photo", "altered image")):
        return "AI Image"
    if any(k in text for k in ("old photo", "old video", "unrelated", "years old", "out of context", "miscaptioned", "2020", "2021", "2022", "2023")):
        return "Out-of-Context Media"
    return "Viral Claim"


def _extract_entry_thumbnail(entry: Any) -> str | None:
    media_content = getattr(entry, "media_content", None) or []
    for m in media_content:
        if isinstance(m, dict) and m.get("url"):
            return str(m["url"])
    media_thumb = getattr(entry, "media_thumbnail", None) or []
    for m in media_thumb:
        if isinstance(m, dict) and m.get("url"):
            return str(m["url"])
    for enc in getattr(entry, "enclosures", None) or []:
        if isinstance(enc, dict) and str(enc.get("type", "")).startswith("image/") and enc.get("href"):
            return str(enc["href"])
    raw_html = ""
    if getattr(entry, "content", None):
        raw_html = entry.content[0].get("value", "")
    elif getattr(entry, "summary", None):
        raw_html = entry.summary
    if raw_html and "<img" in raw_html:
        soup = BeautifulSoup(raw_html, "html.parser")
        img = soup.find("img")
        if img and img.get("src"):
            return str(img["src"])
    return None


def _clean_summary(raw: str) -> str:
    if not raw:
        return ""
    text = BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text)[:280]


def sync_live_radar(db: Database, settings: Settings) -> dict[str, Any]:
    """Fetch trending fact-checks and viral deepfake claims into SQLite."""
    collected: list[dict[str, Any]] = []
    errors: list[str] = []

    headers = {
        "User-Agent": "VeriLensRadar/1.0 (+https://localhost:3000)"
    }
    with httpx.Client(timeout=12.0, follow_redirects=True, headers=headers) as client:
        # 1. Fact-Checker RSS feeds
        for publisher, feed_url in FACTCHECK_RSS_FEEDS:
            try:
                resp = client.get(feed_url)
                if resp.status_code != 200:
                    errors.append(f"{publisher}: HTTP {resp.status_code}")
                    continue
                parsed = feedparser.parse(resp.text)
                for entry in (parsed.entries or [])[:8]:
                    link = str(getattr(entry, "link", "")).strip()
                    title = str(getattr(entry, "title", "")).strip()
                    if not link or not title:
                        continue
                    summary = _clean_summary(str(getattr(entry, "summary", "") or ""))
                    pub_date = str(getattr(entry, "published", "") or getattr(entry, "updated", "") or "") or None
                    collected.append(
                        {
                            "id": _stable_id(link),
                            "external_url": link,
                            "publisher": publisher,
                            "source_kind": "rss",
                            "title": title[:180],
                            "claim_text": summary or title,
                            "rating_raw": None,
                            "threat_category": _classify_threat(title, summary),
                            "thumbnail_url": _extract_entry_thumbnail(entry),
                            "published_at": pub_date,
                        }
                    )
            except Exception as exc:
                errors.append(f"{publisher}: {exc}")

        # 2. Keyless GDELT Doc 2.0 viral deepfake/misinformation stream
        try:
            gdelt_resp = client.get(
                "https://api.gdeltproject.org/api/v2/doc/doc",
                params={
                    "query": '(deepfake OR "AI-generated" OR "fact check") sourcelang:english',
                    "mode": "ArtList",
                    "maxrecords": 10,
                    "format": "json",
                    "sort": "DateDesc",
                },
            )
            if gdelt_resp.status_code == 200:
                gdata = gdelt_resp.json()
                for art in gdata.get("articles", []) or []:
                    link = str(art.get("url") or "").strip()
                    title = str(art.get("title") or "").strip()
                    if not link or not title:
                        continue
                    collected.append(
                        {
                            "id": _stable_id(link),
                            "external_url": link,
                            "publisher": str(art.get("domain") or "GDELT News Monitor"),
                            "source_kind": "gdelt",
                            "title": title[:180],
                            "claim_text": title,
                            "rating_raw": "Developing Monitor",
                            "threat_category": _classify_threat(title, ""),
                            "thumbnail_url": art.get("socialimage") or None,
                            "published_at": art.get("seendate") or None,
                        }
                    )
        except Exception as exc:
            errors.append(f"GDELT: {exc}")

        # 3. Optional Google Fact Check Tools API
        if settings.effective_factcheck_key:
            try:
                fc_resp = client.get(
                    "https://factchecktools.googleapis.com/v1alpha1/claims:search",
                    params={
                        "query": "deepfake OR AI video OR viral photo",
                        "pageSize": 10,
                        "key": settings.effective_factcheck_key,
                    },
                )
                if fc_resp.status_code == 200:
                    for claim in fc_resp.json().get("claims", []) or []:
                        ctext = str(claim.get("text") or "").strip()
                        for rev in (claim.get("claimReview") or [])[:1]:
                            link = str(rev.get("url") or "").strip()
                            if not link:
                                continue
                            pub = ((rev.get("publisher") or {}).get("name")) or "Fact-Checker"
                            rating = str(rev.get("textualRating") or "") or None
                            title = str(rev.get("title") or ctext or "Fact Check")
                            collected.append(
                                {
                                    "id": _stable_id(link),
                                    "external_url": link,
                                    "publisher": str(pub),
                                    "source_kind": "factcheck_api",
                                    "title": title[:180],
                                    "claim_text": ctext[:280] or title,
                                    "rating_raw": rating,
                                    "threat_category": _classify_threat(title, ctext),
                                    "thumbnail_url": None,
                                    "published_at": rev.get("reviewDate") or None,
                                }
                            )
            except Exception as exc:
                errors.append(f"GoogleFactCheck: {exc}")

        # 4. Agent-Reach Social Viral Signal Monitor (Exa + Reddit + optional xreach)
        # Strict safeguard: unverified social posts are tagged strictly as "Unverified Viral Signal" ("Needs Audit")
        try:
            for item in search_reddit_via_agent_reach("deepfake OR AI fake OR viral hoax", limit=5):
                link = str(item.get("url") or "").strip()
                title = str(item.get("title") or "").strip()
                if not link or not title:
                    continue
                collected.append(
                    {
                        "id": _stable_id(link),
                        "external_url": link,
                        "publisher": "Reddit (Agent-Reach)",
                        "source_kind": "reddit",
                        "title": title[:180],
                        "claim_text": _clean_summary(str(item.get("text") or "")) or title,
                        "rating_raw": "Needs Audit",
                        "threat_category": "Unverified Viral Signal",
                        "thumbnail_url": None,
                        "published_at": item.get("published_at") or None,
                    }
                )
        except Exception as exc:
            errors.append(f"AgentReachReddit: {exc}")

        try:
            for item in search_web_via_exa('("deepfake" OR "AI generated") (viral OR claim OR video)', limit=4):
                link = str(item.get("url") or "").strip()
                title = str(item.get("title") or "").strip()
                if not link or not title:
                    continue
                low_l = link.lower()
                # Skip fact-check domains already covered above so they retain verified publisher categories
                if any(fc in low_l for fc in ("politifact", "snopes", "altnews", "factcheck.org", "fullfact", "leadstories", "boomlive", "checkyourfact")):
                    continue
                collected.append(
                    {
                        "id": _stable_id(link),
                        "external_url": link,
                        "publisher": "Exa Social/Web Signal",
                        "source_kind": "exa",
                        "title": title[:180],
                        "claim_text": _clean_summary(str(item.get("text") or "")) or title,
                        "rating_raw": "Needs Audit",
                        "threat_category": "Unverified Viral Signal",
                        "thumbnail_url": None,
                        "published_at": item.get("published_at") or None,
                    }
                )
        except Exception as exc:
            errors.append(f"AgentReachExa: {exc}")

        try:
            for item in search_x_via_xreach("deepfake OR AI generated fake", settings, limit=4):
                link = str(item.get("url") or "").strip()
                title = str(item.get("title") or "").strip()
                if not link or not title:
                    continue
                collected.append(
                    {
                        "id": _stable_id(link),
                        "external_url": link,
                        "publisher": str(item.get("author") or "X / Twitter"),
                        "source_kind": "x",
                        "title": title[:180],
                        "claim_text": str(item.get("text") or title)[:280],
                        "rating_raw": "Needs Audit",
                        "threat_category": "Unverified Viral Signal",
                        "thumbnail_url": None,
                        "published_at": item.get("published_at") or None,
                    }
                )
        except Exception as exc:
            errors.append(f"AgentReachX: {exc}")

    inserted = db.upsert_radar_items(collected)
    return {
        "fetched_total": len(collected),
        "newly_added": inserted,
        "errors": errors,
    }
