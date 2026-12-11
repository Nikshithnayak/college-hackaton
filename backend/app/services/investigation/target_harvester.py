"""Live targeted Agent-Reach harvester & per-creator misinformation classifier."""

from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from agent_reach.channels.youtube import YouTubeChannel
from agent_reach.runtime.dispatch import run_action

from app.core.config import Settings
from app.db.database import Database
from app.schemas.investigation import (
    CreatorBreakdown,
    EntityCandidate,
    HarvestedPost,
    MisinformationSummaryCounts,
    PostClassification,
)
from app.services.investigation.entity_resolver import (
    build_anchored_queries,
    score_post_entity_relevance,
)
from app.services.media.ingestor import validate_public_url
from app.services.ml.model_registry import ModelRegistry
from app.services.scraping.scraper_router import (
    search_reddit_via_agent_reach,
    search_web_via_exa,
    search_x_via_xreach,
)
from app.services.verification.factcheck import (
    search_gdelt_news,
    search_google_factcheck,
    search_google_news_rss,
)

FACTCHECK_DOMAINS = (
    "politifact.com",
    "snopes.com",
    "altnews.in",
    "factcheck.org",
    "fullfact.org",
    "leadstories.com",
    "boomlive.in",
    "checkyourfact.com",
    "factcrescendo.com",
    "vishvasnews.com",
)

DEBUNK_CUES = (
    "fact check",
    "fact-check",
    "false claim",
    "falsely",
    "fake claim",
    "hoax",
    "debunk",
    "misleading",
    "altered",
    "fabricated",
    "out of context",
    "old photo",
    "old video",
    "miscaptioned",
    "doctored",
    "no, ",
)

DEEPFAKE_CUES = (
    "deepfake",
    "ai-generated",
    "ai generated",
    "voice clone",
    "cloned voice",
    "synthetic video",
    "fake audio",
    "manipulated video",
    "lip-sync",
    "lip sync",
    "ai video",
)

RUMOR_CUES = (
    "viral",
    "shocking",
    "leaked",
    "exposed",
    "conspiracy",
    "rumor",
    "rumour",
    "unverified",
    "parody",
    "satire",
    "fake",
)


def _post_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def _domain_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower().replace("www.", "") or "unknown"


def _classify_harvested_item(
    *,
    title: str,
    snippet: str,
    url: str,
    platform: str,
    rating: str | None = None,
    fake_prob: float | None = None,
) -> PostClassification:
    hay = f"{title} {snippet}".lower()
    dom = _domain_of(url)
    rating_l = (rating or "").lower()

    if fake_prob is not None and fake_prob >= 0.62:
        return "Suspected Synthetic / Deepfake Media"

    is_factcheck_site = platform in {"factcheck_rss", "factcheck_api"} or any(fc in dom for fc in FACTCHECK_DOMAINS)
    if rating_l and any(k in rating_l for k in ("false", "fake", "altered", "misleading", "hoax", "pants", "fabricated")):
        return "Debunked / False Claim"

    if is_factcheck_site:
        if any(k in hay for k in DEEPFAKE_CUES):
            return "Suspected Synthetic / Deepfake Media"
        if any(k in hay for k in DEBUNK_CUES):
            return "Debunked / False Claim"

    # Non-factchecker posts mentioning active deepfake/AI impersonation
    if any(k in hay for k in DEEPFAKE_CUES) and not is_factcheck_site:
        if platform in {"x", "reddit", "youtube", "exa"}:
            return "Suspected Synthetic / Deepfake Media"

    if platform in {"x", "reddit", "youtube"}:
        if any(k in hay for k in RUMOR_CUES + DEBUNK_CUES):
            return "Unverified Viral / Misleading Narrative"
        # Social chatter on X/Reddit lacking verification stays flagged cautiously only if sensational
        if platform == "reddit":
            return "Unverified Viral / Misleading Narrative"

    if any(k in hay for k in ("viral", "fake", "hoax", "misleading", "doctored")):
        return "Unverified Viral / Misleading Narrative"

    return "Verified / Primary Reporting"


def _search_youtube_via_agent_reach(query: str, limit: int = 5) -> list[dict[str, Any]]:
    try:
        res = run_action(YouTubeChannel(), "search", {"query": query, "limit": limit}, timeout=18.0)
        if res.get("ok"):
            return list(res.get("items") or [])[:limit]
    except Exception:
        pass
    return []


def harvest_target_evidence(
    *,
    entity: EntityCandidate,
    context_hint: str | None,
    sweep_depth: Literal["fast", "deep"],
    settings: Settings,
    db: Database,
    registry: ModelRegistry,
    work_dir: Path,
) -> tuple[list[str], MisinformationSummaryCounts, list[CreatorBreakdown], list[HarvestedPost]]:
    """Run live Agent-Reach + Fact-Check harvesting anchored to a locked Wikidata entity."""
    anchored_queries = build_anchored_queries(entity, context_hint=context_hint)
    q_misinfo = anchored_queries[0]
    q_general = anchored_queries[1] if len(anchored_queries) > 1 else q_misinfo
    q_yt = anchored_queries[2] if len(anchored_queries) > 2 else q_misinfo

    is_deep = sweep_depth == "deep"
    exa_lim = 7 if is_deep else 4
    red_lim = 6 if is_deep else 4
    yt_lim = 6 if is_deep else 4
    news_lim = 6 if is_deep else 4
    x_lim = 6 if is_deep else 4

    def _safe_res(fut: Any, default: Any) -> Any:
        try:
            return fut.result(timeout=20.0)
        except Exception:
            return default

    raw_items: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="target-harvest") as pool:
        f_exa_m = pool.submit(search_web_via_exa, q_misinfo, limit=exa_lim)
        f_exa_g = pool.submit(search_web_via_exa, q_general, limit=max(3, exa_lim - 1))
        f_red = pool.submit(search_reddit_via_agent_reach, q_general, limit=red_lim)
        f_yt = pool.submit(_search_youtube_via_agent_reach, q_yt, limit=yt_lim)
        f_x = pool.submit(search_x_via_xreach, q_general, settings, limit=x_lim)
        x_anchor = entity.anchor_terms[0] if entity.anchor_terms else (context_hint or "")
        f_x_exa = pool.submit(search_web_via_exa, f'site:x.com "{entity.label}" {x_anchor}'.strip(), limit=4)
        f_fc = pool.submit(search_google_factcheck, entity.label, settings.effective_factcheck_key, limit=6)
        f_gdelt = pool.submit(search_gdelt_news, q_general, limit=news_lim)
        f_gnews = pool.submit(search_google_news_rss, q_general, limit=news_lim)

        for it in _safe_res(f_exa_m, []) + _safe_res(f_exa_g, []):
            raw_items.append({
                "title": it.get("title") or "",
                "url": it.get("url") or "",
                "platform": "exa",
                "creator": it.get("author") or _domain_of(str(it.get("url") or "")),
                "published_at": it.get("published_at"),
                "snippet": str(it.get("text") or "")[:320],
            })

        for it in _safe_res(f_red, []):
            url = str(it.get("url") or "")
            sub_match = re.search(r"reddit\.com/r/([^/]+)", url, re.I)
            creator = f"r/{sub_match.group(1)}" if sub_match else (it.get("author") or "Reddit")
            raw_items.append({
                "title": it.get("title") or "",
                "url": url,
                "platform": "reddit",
                "creator": creator,
                "published_at": it.get("published_at"),
                "snippet": str(it.get("text") or "")[:320],
            })

        for it in _safe_res(f_yt, []):
            raw_meta = it.get("raw") or {}
            vid_id = raw_meta.get("id")
            thumb = f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg" if vid_id else None
            raw_items.append({
                "title": it.get("title") or "",
                "url": it.get("url") or "",
                "platform": "youtube",
                "creator": it.get("author") or "YouTube Channel",
                "published_at": it.get("published_at"),
                "snippet": str(it.get("text") or it.get("title") or "")[:320],
                "thumbnail_url": thumb,
            })

        for it in _safe_res(f_x, []) + _safe_res(f_x_exa, []):
            url = str(it.get("url") or "")
            m_user = re.search(r"(?:x|twitter)\.com/([A-Za-z0-9_]{1,30})", url, re.I)
            creator = it.get("author") or (f"@{m_user.group(1)}" if m_user else "X Account")
            raw_items.append({
                "title": it.get("title") or "",
                "url": url,
                "platform": "x",
                "creator": creator,
                "published_at": it.get("published_at"),
                "snippet": str(it.get("text") or it.get("title") or "")[:320],
            })

        for src in _safe_res(f_fc, []):
            raw_items.append({
                "title": src.title,
                "url": src.url,
                "platform": "factcheck_api",
                "creator": src.publisher or _domain_of(src.url),
                "published_at": None,
                "snippet": src.snippet or "",
                "rating": src.rating,
            })

        for src in _safe_res(f_gdelt, []):
            raw_items.append({
                "title": src.title,
                "url": src.url,
                "platform": "gdelt",
                "creator": src.publisher or _domain_of(src.url),
                "published_at": None,
                "snippet": src.snippet or "",
            })

        for src in _safe_res(f_gnews, []):
            raw_items.append({
                "title": src.title,
                "url": src.url,
                "platform": "news_rss",
                "creator": src.publisher or _domain_of(src.url),
                "published_at": src.snippet,
                "snippet": src.title,
            })

    # Include local synced Fact-Check Market Radar hits matching entity name
    name_l = entity.label.lower()
    for r_it in db.list_radar_items(limit=150):
        hay = f"{r_it.get('title', '')} {r_it.get('claim_text', '')}".lower()
        if name_l in hay:
            raw_items.append({
                "title": str(r_it["title"]),
                "url": str(r_it["external_url"]),
                "platform": "factcheck_rss" if r_it.get("source_kind") == "rss" else "gdelt",
                "creator": str(r_it["publisher"]),
                "published_at": r_it.get("published_at"),
                "snippet": str(r_it.get("claim_text") or "")[:320],
                "rating": r_it.get("rating_raw"),
                "thumbnail_url": r_it.get("thumbnail_url"),
            })

    # Deduplicate raw URLs and apply strict Homonym Relevance Gate
    seen_urls: set[str] = set()
    unique_raw: list[dict[str, Any]] = []
    for item in raw_items:
        u = str(item.get("url") or "").strip()
        t = str(item.get("title") or "").strip()
        if not u or not u.startswith("http") or not t or u in seen_urls:
            continue
        seen_urls.add(u)
        unique_raw.append(item)

    rejected_homonyms = 0
    verified_candidates: list[dict[str, Any]] = []
    for item in unique_raw:
        ok, rel_score, anchors = score_post_entity_relevance(
            str(item["title"]),
            str(item.get("snippet") or ""),
            entity,
            context_hint=context_hint,
        )
        if not ok:
            rejected_homonyms += 1
            continue
        item["entity_match_score"] = rel_score
        item["matched_anchors"] = anchors
        verified_candidates.append(item)

    # Optional visual deepfake scan on unique thumbnails during deep sweep
    max_visual_scans = 4 if is_deep else 2
    scanned_count = 0
    if max_visual_scans > 0:
        work_dir.mkdir(parents=True, exist_ok=True)
        for item in verified_candidates:
            thumb_u = item.get("thumbnail_url")
            if not thumb_u or scanned_count >= max_visual_scans:
                continue
            try:
                safe_img_u = validate_public_url(str(thumb_u))
                with httpx.Client(timeout=8.0, follow_redirects=True) as ic:
                    ir = ic.get(safe_img_u)
                    validate_public_url(str(ir.url))
                    if ir.status_code == 200 and ir.content and len(ir.content) < 4 * 1024 * 1024:
                        img_p = work_dir / f"thumb_{scanned_count}.jpg"
                        img_p.write_bytes(ir.content)
                        vis_res = registry.analyze_image(img_p, out_saliency_path=None)
                        item["media_fake_probability"] = vis_res.fake_probability
                        item.setdefault("notes", []).append(
                            f"Vision detector scored thumbnail fake probability at {vis_res.fake_probability * 100:.1f}%."
                        )
                        scanned_count += 1
            except Exception:
                continue

    posts: list[HarvestedPost] = []
    max_posts = 40 if is_deep else 22
    for item in verified_candidates[:max_posts]:
        cls = _classify_harvested_item(
            title=str(item["title"]),
            snippet=str(item.get("snippet") or ""),
            url=str(item["url"]),
            platform=str(item["platform"]),
            rating=item.get("rating"),
            fake_prob=item.get("media_fake_probability"),
        )
        dom = _domain_of(str(item["url"]))
        creator = str(item.get("creator") or dom)[:80]
        posts.append(
            HarvestedPost(
                id=_post_id(str(item["url"])),
                title=str(item["title"])[:180],
                url=str(item["url"]),
                platform=item["platform"],
                creator=creator,
                creator_domain=dom,
                published_at=item.get("published_at"),
                snippet=str(item.get("snippet") or "")[:300],
                classification=cls,
                entity_match_score=float(item["entity_match_score"]),
                matched_anchors=list(item.get("matched_anchors") or []),
                factcheck_rating=item.get("rating"),
                thumbnail_url=item.get("thumbnail_url"),
                media_fake_probability=item.get("media_fake_probability"),
                notes=list(item.get("notes") or []),
            )
        )

    # Aggregate creator/source breakdown
    creator_map: dict[tuple[str, str], dict[str, Any]] = {}
    debunked_c = deepfake_c = unverified_c = clean_c = 0

    for p in posts:
        if p.classification == "Debunked / False Claim":
            debunked_c += 1
            is_flagged = True
        elif p.classification == "Suspected Synthetic / Deepfake Media":
            deepfake_c += 1
            is_flagged = True
        elif p.classification == "Unverified Viral / Misleading Narrative":
            unverified_c += 1
            is_flagged = True
        else:
            clean_c += 1
            is_flagged = False

        key = (p.creator, p.platform)
        entry = creator_map.setdefault(
            key,
            {
                "creator": p.creator,
                "platform": p.platform,
                "total_posts": 0,
                "flagged_posts": 0,
                "categories": set(),
                "sample_url": p.url,
            },
        )
        entry["total_posts"] += 1
        if is_flagged:
            entry["flagged_posts"] += 1
        entry["categories"].add(p.classification)

    flagged_creators = [
        CreatorBreakdown(
            creator=v["creator"],
            platform=v["platform"],
            total_posts=v["total_posts"],
            flagged_posts=v["flagged_posts"],
            categories=sorted(v["categories"]),
            sample_url=v["sample_url"],
        )
        for v in creator_map.values()
        if v["flagged_posts"] > 0
    ]
    flagged_creators.sort(key=lambda c: (c.flagged_posts, c.total_posts), reverse=True)

    # Coordinated Inauthentic Behavior (CIB) & Infrastructure overlap heuristics
    social_posts = [p for p in posts if p.platform in {"reddit", "x", "youtube", "exa"}]
    copypasta_hits = 0
    for idx_a in range(len(social_posts)):
        for idx_b in range(idx_a + 1, min(len(social_posts), idx_a + 12)):
            if social_posts[idx_a].creator == social_posts[idx_b].creator:
                continue
            sim = SequenceMatcher(
                None,
                social_posts[idx_a].title.lower(),
                social_posts[idx_b].title.lower(),
            ).ratio()
            if sim >= 0.78:
                copypasta_hits += 1
                msg = f"High phrasing similarity ({sim * 100:.0f}%) with post by {social_posts[idx_b].creator}."
                if msg not in social_posts[idx_a].notes:
                    social_posts[idx_a].notes.append(msg)

    # Check shared hosting ASN / newly registered domains across top non-mainstream flagged domains
    from app.services.cyber.infra_intel import _fetch_bgp_asn, _fetch_rdap_domain, _resolve_dns_records

    flagged_domains: list[str] = []
    for p in posts:
        d = p.creator_domain
        if (
            d
            and d not in flagged_domains
            and not any(s in d for s in ("reddit.com", "youtube.com", "youtu.be", "x.com", "twitter.com", *FACTCHECK_DOMAINS))
        ):
            flagged_domains.append(d)
        if len(flagged_domains) >= 3:
            break

    asn_domains: dict[str, list[str]] = {}
    for dom in flagged_domains:
        try:
            dns_res = _resolve_dns_records(dom)
            _, age_days, _ = _fetch_rdap_domain(db, dom)
            asn_num = None
            if dns_res["a_records"]:
                asn_num, asn_org = _fetch_bgp_asn(db, dns_res["a_records"][0])
                if asn_num:
                    asn_domains.setdefault(f"{asn_num} ({asn_org or 'ASN'})", []).append(dom)
            if age_days is not None and age_days <= 45:
                for p in posts:
                    if p.creator_domain == dom:
                        p.notes.append(f"Cyber Intel: domain {dom} registered {age_days} day(s) ago.")
        except Exception:
            continue

    for asn_label, doms in asn_domains.items():
        if len(doms) >= 2:
            for p in posts:
                if p.creator_domain in doms:
                    p.notes.append(f"Shared hosting ASN cluster {asn_label}: {', '.join(doms)}.")

    counts = MisinformationSummaryCounts(
        total_raw_candidates=len(unique_raw),
        rejected_homonyms=rejected_homonyms,
        entity_verified_items=len(posts),
        debunked_false_count=debunked_c,
        suspected_deepfake_count=deepfake_c,
        unverified_viral_count=unverified_c,
        verified_reporting_count=clean_c,
        unique_creators_total=len({p.creator for p in posts}),
        flagged_misinfo_creators_count=len({c.creator for c in flagged_creators}),
    )

    return anchored_queries, counts, flagged_creators[:15], posts
