"""Modular Multi-Tier Scraping Router built on Panniantong/Agent-Reach + zero-cookie platform fallbacks."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from html import unescape
from typing import Any, Literal
from urllib.parse import unquote, urlparse

import httpx
from agent_reach.channels.reddit import RedditChannel
from agent_reach.channels.web import WebChannel, _parse_jina
from agent_reach.channels.youtube import YouTubeChannel
from agent_reach.runtime.dispatch import run_action

from app.core.config import Settings


PlatformKind = Literal["web", "youtube", "reddit", "x"]


@dataclass
class ScrapedContent:
    url: str
    platform: PlatformKind
    method_used: str
    title: str | None = None
    author: str | None = None
    published_at: str | None = None
    text: str | None = None
    media_urls: list[str] = field(default_factory=list)
    transcript: str | None = None
    notes: list[str] = field(default_factory=list)


_X_STATUS_RE = re.compile(r"^/([A-Za-z0-9_]{1,30})/status/(\d+)")


def classify_url_platform(url: str) -> PlatformKind:
    host = (urlparse(url).hostname or "").lower()
    if any(h == host or host.endswith(f".{h}") for h in ("x.com", "twitter.com", "fxtwitter.com", "vxtwitter.com")):
        return "x"
    if any(h == host or host.endswith(f".{h}") for h in ("youtube.com", "youtu.be")):
        return "youtube"
    if any(h == host or host.endswith(f".{h}") for h in ("reddit.com", "redd.it")):
        return "reddit"
    return "web"


def _clean_markdown_text(raw: str, max_chars: int = 2400) -> str:
    txt = re.sub(r"\n{3,}", "\n\n", raw or "").strip()
    return txt[:max_chars]


def scrape_with_jina_reader(url: str, timeout: float = 18.0) -> ScrapedContent | None:
    """Tier 2 JS/SPA reader via Agent-Reach WebChannel (r.jina.ai) with anti-bot protection."""
    try:
        raw_md = WebChannel().read(url, timeout=timeout)
    except Exception:
        return None
    if not raw_md or not raw_md.strip():
        return None
    parsed = _parse_jina(url, raw_md)
    body = _clean_markdown_text(str(parsed.get("text") or ""), max_chars=2400)
    if len(body) < 40:
        return None

    # Extract any clean public HTTPS image links embedded inside rendered markdown
    imgs = re.findall(r"!\[[^\]]*\]\((https?://[^\s)]+)\)", body)
    return ScrapedContent(
        url=url,
        platform=classify_url_platform(url),
        method_used="agent_reach_jina_reader",
        title=parsed.get("title"),
        published_at=parsed.get("published_at"),
        text=body,
        media_urls=imgs[:4],
        notes=["Extracted rendered page text via Agent-Reach Jina Reader (r.jina.ai)."],
    )


def scrape_youtube_via_agent_reach(url: str) -> ScrapedContent | None:
    """Fetch YouTube video metadata + WebVTT subtitles/auto-captions via Agent-Reach YouTubeChannel."""
    title: str | None = None
    author: str | None = None
    published_at: str | None = None
    desc: str | None = None
    transcript: str | None = None
    notes: list[str] = []

    meta_res = run_action(YouTubeChannel(), "read", {"target": url}, timeout=16.0)
    if meta_res.get("ok") and meta_res.get("items"):
        item = meta_res["items"][0]
        title = item.get("title")
        author = item.get("author")
        published_at = item.get("published_at")
        desc = str(item.get("text") or "").strip()[:1200] or None

    sub_res = run_action(
        YouTubeChannel(),
        "subtitle",
        {"target": url, "lang": "en,en-orig,hi,es,fr,zh-Hans"},
        timeout=20.0,
    )
    if sub_res.get("ok") and sub_res.get("items"):
        sub_txt = str(sub_res["items"][0].get("text") or "").strip()
        if sub_txt:
            transcript = sub_txt[:3500]
            lang = ((sub_res["items"][0].get("raw") or {}).get("lang")) or "captions"
            notes.append(f"Extracted YouTube captions ({lang}) via Agent-Reach / yt-dlp.")
            if not title:
                title = sub_res["items"][0].get("title")

    merged_parts = [p for p in [title, f"Channel: {author}" if author else None, desc, f"Transcript: {transcript[:900]}" if transcript else None] if p]
    if not merged_parts:
        return None
    return ScrapedContent(
        url=url,
        platform="youtube",
        method_used="agent_reach_youtube",
        title=title,
        author=author,
        published_at=published_at,
        text="\n".join(merged_parts)[:2400],
        transcript=transcript,
        notes=notes,
    )


def scrape_reddit_via_agent_reach(url: str) -> ScrapedContent | None:
    """Extract Reddit thread text cleanly using Jina Reader -> Agent-Reach public-web fallback."""
    # Prefer direct Jina Markdown rendering on the Reddit post URL first
    jina_res = scrape_with_jina_reader(url, timeout=16.0)
    if jina_res and jina_res.text and "whoa there, pardner" not in jina_res.text.lower():
        jina_res.platform = "reddit"
        jina_res.method_used = "agent_reach_reddit_jina"
        jina_res.notes = ["Extracted Reddit post & thread discussion via Agent-Reach Jina Reader."]
        return jina_res

    pub_res = run_action(
        RedditChannel(),
        "read",
        {"target": url},
        only_backend="public-web",
        timeout=16.0,
    )
    if pub_res.get("ok") and pub_res.get("items"):
        item = pub_res["items"][0]
        return ScrapedContent(
            url=str(item.get("url") or url),
            platform="reddit",
            method_used="agent_reach_reddit_public",
            title=item.get("title"),
            author=item.get("author"),
            published_at=item.get("published_at"),
            text=_clean_markdown_text(str(item.get("text") or ""), max_chars=2200),
            notes=["Extracted Reddit thread via Agent-Reach public-web channel."],
        )
    return None


def _run_xreach_tweet(url: str, settings: Settings) -> ScrapedContent | None:
    """Invoke local xreach CLI if configured with X auth tokens or local cookie source."""
    xreach_bin = shutil.which("xreach")
    if not xreach_bin:
        return None
    has_creds = bool((settings.xreach_auth_token and settings.xreach_ct0) or settings.xreach_cookie_source)
    if not has_creds:
        return None

    cmd = [xreach_bin, "--json", "--no-color"]
    if settings.xreach_auth_token and settings.xreach_ct0:
        cmd.extend(["--auth-token", settings.xreach_auth_token, "--ct0", settings.xreach_ct0])
    elif settings.xreach_cookie_source:
        cmd.extend(["--cookie-source", settings.xreach_cookie_source])
    cmd.extend(["tweet", url])

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=22)
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None

    tweet_obj = payload[0] if isinstance(payload, list) and payload else payload
    if not isinstance(tweet_obj, dict):
        return None
    text = str(tweet_obj.get("text") or tweet_obj.get("full_text") or "").strip()
    if not text:
        return None

    media_urls: list[str] = []
    for m in tweet_obj.get("media", []) or []:
        if isinstance(m, dict):
            u = m.get("url") or m.get("media_url_https")
            if u and str(u).startswith("http"):
                media_urls.append(str(u))

    author = str((tweet_obj.get("author") or {}).get("username") or tweet_obj.get("screen_name") or "").strip() or None
    return ScrapedContent(
        url=url,
        platform="x",
        method_used="agent_reach_xreach_cli",
        title=f"X Post by @{author}" if author else "X Post",
        author=author,
        published_at=tweet_obj.get("createdAt") or tweet_obj.get("created_at"),
        text=text[:1800],
        media_urls=media_urls[:4],
        notes=["Fetched X/Twitter post and media via Agent-Reach xreach CLI."],
    )


def _fetch_fxtwitter_public(url: str) -> ScrapedContent | None:
    """Zero-cookie public X/Twitter post metadata & media resolver via api.fxtwitter.com."""
    parsed = urlparse(url)
    match = _X_STATUS_RE.match(parsed.path or "")
    if not match:
        return None
    user, status_id = match.group(1), match.group(2)
    api_url = f"https://api.fxtwitter.com/{user}/status/{status_id}"
    try:
        with httpx.Client(timeout=12.0, headers={"User-Agent": "Casefile/1.0 (+http://localhost:3000)"}) as client:
            resp = client.get(api_url)
            if resp.status_code != 200:
                return None
            data = resp.json()
    except Exception:
        return None

    tweet = data.get("tweet") if isinstance(data, dict) else None
    if not isinstance(tweet, dict):
        return None

    text = str(tweet.get("text") or "").strip()
    author_obj = tweet.get("author") or {}
    handle = str(author_obj.get("screen_name") or user).strip()
    author_name = str(author_obj.get("name") or handle).strip()
    media_obj = tweet.get("media") or {}
    media_urls: list[str] = []

    for vid in media_obj.get("videos", []) or []:
        if isinstance(vid, dict) and vid.get("url"):
            media_urls.append(str(vid["url"]))
    for ph in media_obj.get("photos", []) or []:
        if isinstance(ph, dict) and ph.get("url"):
            media_urls.append(str(ph["url"]))
    if not media_urls and media_obj.get("external") and isinstance(media_obj["external"], dict):
        ext_u = media_obj["external"].get("url")
        if ext_u:
            media_urls.append(str(ext_u))

    if not text and not media_urls:
        return None

    return ScrapedContent(
        url=url,
        platform="x",
        method_used="fxtwitter_public_api",
        title=f"X Post by {author_name} (@{handle})",
        author=f"@{handle}",
        published_at=str(tweet.get("created_at") or "") or None,
        text=f"{author_name} (@{handle}): {text}" if text else f"Media post by @{handle}",
        media_urls=media_urls[:4],
        notes=["Fetched public X/Twitter post text and media via zero-cookie FxTwitter fallback."],
    )


def scrape_x_via_agent_reach(url: str, settings: Settings) -> ScrapedContent | None:
    """Multi-tier X/Twitter extraction: configured xreach CLI -> zero-cookie FxTwitter -> Jina Reader."""
    cli_res = _run_xreach_tweet(url, settings)
    if cli_res:
        return cli_res
    fx_res = _fetch_fxtwitter_public(url)
    if fx_res:
        return fx_res
    return scrape_with_jina_reader(url, timeout=14.0)


def search_web_via_exa(query: str, *, limit: int = 4) -> list[dict[str, Any]]:
    """Search through Agent-Reach Exa, then a public Bing RSS fallback."""
    clean_q = " ".join((query or "").split())[:200]
    if len(clean_q) < 4:
        return []
    res = run_action(WebChannel(), "search", {"query": clean_q, "limit": limit}, timeout=14.0)
    if res.get("ok") and res.get("items"):
        return list(res.get("items") or [])[:limit]

    try:
        with httpx.Client(timeout=12.0, follow_redirects=True, headers={"User-Agent": "Casefile/1.0"}) as client:
            response = client.get(
                "https://www.bing.com/search",
                params={"q": clean_q, "format": "rss", "count": limit},
            )
            response.raise_for_status()
            root = ET.fromstring(response.text)
        items = []
        for node in root.findall(".//item")[:limit]:
            title = (node.findtext("title") or "").strip()
            url = (node.findtext("link") or "").strip()
            text = (node.findtext("description") or "").strip()
            if title and url:
                items.append({"title": title, "url": url, "text": text, "author": "Bing Web"})
        return items
    except Exception:
        return []


def search_reddit_via_agent_reach(query: str, *, limit: int = 4) -> list[dict[str, Any]]:
    """Search Reddit through its public JSON endpoint, then Agent-Reach public-web."""
    clean_q = " ".join((query or "").split())[:180]
    if len(clean_q) < 4:
        return []

    try:
        with httpx.Client(
            timeout=12.0,
            follow_redirects=True,
            headers={"User-Agent": "Casefile/1.0 (+http://localhost:3000)", "Accept": "application/json"},
        ) as client:
            response = client.get(
                "https://www.reddit.com/search.json",
                params={"q": clean_q, "sort": "relevance", "limit": limit, "t": "year"},
            )
            if response.status_code == 200:
                payload = response.json()
                items = []
                children = (((payload or {}).get("data") or {}).get("children") or [])
                for child in children[:limit]:
                    post = child.get("data") or {}
                    url = str(post.get("url_overridden_by_dest") or post.get("url") or "").strip()
                    permalink = str(post.get("permalink") or "").strip()
                    if not url and permalink:
                        url = f"https://www.reddit.com{permalink}"
                    title = str(post.get("title") or "").strip()
                    if title and url:
                        items.append(
                            {
                                "title": title,
                                "url": url,
                                "author": str(post.get("author") or "Reddit"),
                                "published_at": None,
                                "text": str(post.get("selftext") or "").strip()[:280],
                            }
                        )
                if items:
                    return items
    except Exception:
        pass

    res = run_action(
        RedditChannel(),
        "search",
        {"query": clean_q, "limit": limit},
        only_backend="public-web",
        timeout=14.0,
    )
    if not res.get("ok"):
        res_items = []
    else:
        res_items = list(res.get("items") or [])[:limit]
    if res_items:
        return res_items

    try:
        with httpx.Client(timeout=12.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
            response = client.get(
                "https://html.duckduckgo.com/html/",
                params={"q": f"site:reddit.com {clean_q}", "kl": "us-en"},
            )
            response.raise_for_status()
            html = response.text
        items = []
        for href, title in re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html, re.I | re.S)[:limit]:
            clean_title = re.sub(r"<[^>]+>", "", unescape(title)).strip()
            decoded = unescape(href)
            if "uddg=" in decoded:
                decoded = unquote(decoded.split("uddg=", 1)[1].split("&", 1)[0])
            if clean_title and decoded.startswith("http") and "reddit.com" in decoded:
                items.append({"title": clean_title, "url": decoded, "author": "Reddit", "text": ""})
        if items:
            return items
    except Exception:
        pass
    return []


def search_x_via_xreach(query: str, settings: Settings, *, limit: int = 4) -> list[dict[str, Any]]:
    """Search X/Twitter with xreach when configured, otherwise public web index fallback."""
    xreach_bin = shutil.which("xreach")
    has_creds = bool((settings.xreach_auth_token and settings.xreach_ct0) or settings.xreach_cookie_source)
    if xreach_bin and has_creds:
        cmd = [xreach_bin, "--json", "--no-color"]
        if settings.xreach_auth_token and settings.xreach_ct0:
            cmd.extend(["--auth-token", settings.xreach_auth_token, "--ct0", settings.xreach_ct0])
        elif settings.xreach_cookie_source:
            cmd.extend(["--cookie-source", settings.xreach_cookie_source])
        cmd.extend(["search", query, "--limit", str(limit)])

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
            if proc.returncode == 0 and proc.stdout.strip():
                rows = json.loads(proc.stdout)
                if isinstance(rows, dict):
                    rows = rows.get("tweets") or rows.get("items") or rows.get("data") or []
                if isinstance(rows, list):
                    out = []
                    for row in rows[:limit]:
                        if not isinstance(row, dict):
                            continue
                        url = row.get("url")
                        author = str((row.get("author") or {}).get("username") or row.get("screen_name") or "").strip()
                        tid = row.get("id") or row.get("rest_id")
                        if not url and author and tid:
                            url = f"https://x.com/{author}/status/{tid}"
                        text = str(row.get("text") or row.get("full_text") or "").strip()
                        if url and text:
                            out.append({
                                "title": f"@{author}: {text[:110]}" if author else text[:120],
                                "url": str(url),
                                "author": f"@{author}" if author else "X",
                                "published_at": row.get("createdAt") or row.get("created_at"),
                                "text": text[:280],
                            })
                    if out:
                        return out
        except Exception:
            pass

    try:
        with httpx.Client(timeout=12.0, follow_redirects=True, headers={"User-Agent": "Casefile/1.0"}) as client:
            response = client.get(
                "https://www.bing.com/search",
                params={"q": f'site:x.com "{query}"', "format": "rss", "count": limit},
            )
            response.raise_for_status()
            root = ET.fromstring(response.text)
        out = []
        for node in root.findall(".//item")[:limit]:
            title = (node.findtext("title") or "").strip()
            url = (node.findtext("link") or "").strip()
            text = (node.findtext("description") or "").strip()
            if url and ("x.com/" in url or "twitter.com/" in url):
                out.append({"title": title or "X / Twitter post", "url": url, "author": "X / Twitter", "text": text})
        if out:
            return out
    except Exception:
        pass

    try:
        with httpx.Client(timeout=12.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
            response = client.get(
                "https://html.duckduckgo.com/html/",
                params={"q": f"site:x.com {query}", "kl": "us-en"},
            )
            response.raise_for_status()
            html = response.text
        out = []
        for href, title in re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html, re.I | re.S)[:limit]:
            clean_title = re.sub(r"<[^>]+>", "", unescape(title)).strip()
            decoded = unescape(href)
            if "uddg=" in decoded:
                decoded = unquote(decoded.split("uddg=", 1)[1].split("&", 1)[0])
            if clean_title and decoded.startswith("http") and ("x.com/" in decoded or "twitter.com/" in decoded):
                out.append({"title": clean_title, "url": decoded, "author": "X / Twitter", "text": ""})
        return out
    except Exception:
        return []


def get_scraper_doctor_report(settings: Settings, *, run_live_probe: bool = False) -> dict[str, Any]:
    """Return Agent-Reach channel diagnostics matching `agent-reach doctor` plus live probes when requested."""
    import importlib.metadata as meta

    try:
        ar_ver = meta.version("agent-reach")
    except Exception:
        ar_ver = "installed"

    xreach_installed = shutil.which("xreach") is not None
    xreach_auth_configured = bool(
        (settings.xreach_auth_token and settings.xreach_ct0) or settings.xreach_cookie_source
    )
    opencli_installed = shutil.which("opencli") is not None
    ytdlp_installed = shutil.which("yt-dlp") is not None

    channels: list[dict[str, Any]] = [
        {
            "channel": "web_jina",
            "label": "Jina Reader (r.jina.ai)",
            "tier": "Tier 2 · JS/SPA Markdown",
            "status": "ready",
            "auth": "keyless",
            "detail": "Renders React/SPA & dynamic articles cleanly with Cloudflare guard.",
        },
        {
            "channel": "exa_search",
            "label": "Exa Neural Web Search",
            "tier": "Tier 3 · Hosted MCP Search",
            "status": "ready",
            "auth": "keyless",
            "detail": "Live semantic claim lookup via mcp.exa.ai without API key.",
        },
        {
            "channel": "youtube",
            "label": "YouTube Video + Captions",
            "tier": "Tier 3 · Agent-Reach + yt-dlp",
            "status": "ready" if ytdlp_installed else "missing",
            "auth": "keyless",
            "detail": "Extracts video clips plus WebVTT subtitles & auto-captions.",
        },
        {
            "channel": "reddit",
            "label": "Reddit Posts & Discussions",
            "tier": "Tier 3 · Public Web + Jina",
            "status": "ready",
            "auth": "keyless",
            "detail": "Public-web Reddit search and thread parsing via Agent-Reach.",
        },
        {
            "channel": "x_twitter",
            "label": "X / Twitter (xreach + FxTwitter)",
            "tier": "Tier 3 · Public Fallback / Cookie Optional",
            "status": "ready" if xreach_auth_configured else "public_fallback",
            "auth": "cookie_configured" if xreach_auth_configured else "zero_cookie_public",
            "detail": (
                "Authenticated xreach CLI active alongside public FxTwitter reader."
                if xreach_auth_configured
                else "Single tweets work zero-cookie via FxTwitter; set XREACH_AUTH_TOKEN/CT0 or cookie source for X search."
            ),
        },
    ]

    if run_live_probe:
        jina_probe = scrape_with_jina_reader("https://example.com", timeout=10.0)
        exa_probe = search_web_via_exa("Reuters fact check deepfake", limit=1)
        for ch in channels:
            if ch["channel"] == "web_jina":
                ch["live_ok"] = jina_probe is not None
            elif ch["channel"] == "exa_search":
                ch["live_ok"] = len(exa_probe) > 0

    return {
        "agent_reach_version": ar_ver,
        "tools": {
            "xreach_cli": xreach_installed,
            "opencli": opencli_installed,
            "yt_dlp": ytdlp_installed,
            "xreach_auth_configured": xreach_auth_configured,
        },
        "channels": channels,
    }
