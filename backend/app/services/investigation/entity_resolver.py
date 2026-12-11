"""Wikidata + Wikipedia Entity Disambiguation & Specific Search Anchoring for ambiguous names."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote_plus

import httpx

from app.schemas.investigation import EntityCandidate

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
WIKIPEDIA_REST_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary"
WIKIMEDIA_UA = "VeriLens/1.0 (https://github.com/ceaton-casefile; contact@verilens.local)"


def _extract_claim_qids(claims: dict[str, Any], prop: str, limit: int = 3) -> list[str]:
    out: list[str] = []
    for cl in (claims.get(prop) or [])[:limit]:
        val = ((cl.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(val, dict) and val.get("id"):
            out.append(str(val["id"]))
    return out


def _extract_string_claim(claims: dict[str, Any], prop: str) -> str | None:
    for cl in claims.get(prop) or []:
        val = ((cl.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(val, str) and val.strip():
            return val.strip().lstrip("@")
    return None


def _fetch_wiki_thumbnail(enwiki_title: str | None) -> tuple[str | None, str | None]:
    if not enwiki_title:
        return None, None
    slug = quote_plus(enwiki_title.replace(" ", "_"))
    page_url = f"https://en.wikipedia.org/wiki/{slug}"
    try:
        with httpx.Client(timeout=5.0, headers={"User-Agent": WIKIMEDIA_UA}) as client:
            resp = client.get(f"{WIKIPEDIA_REST_SUMMARY}/{slug}")
            if resp.status_code == 200:
                data = resp.json()
                thumb = (data.get("thumbnail") or {}).get("source")
                return str(data.get("content_urls", {}).get("desktop", {}).get("page") or page_url), thumb
    except Exception:
        pass
    return page_url, None


def search_entity_candidates(
    query: str,
    context_hint: str | None = None,
    limit: int = 6,
) -> list[EntityCandidate]:
    """Resolve an ambiguous name via Wikidata + Wikipedia into ranked, richly anchored EntityCandidates."""
    clean_name = " ".join((query or "").split()).strip()
    if len(clean_name) < 2:
        return []

    headers = {"User-Agent": WIKIMEDIA_UA}
    search_items: list[dict[str, Any]] = []
    try:
        with httpx.Client(timeout=8.0, headers=headers) as client:
            resp = client.get(
                WIKIDATA_API,
                params={
                    "action": "wbsearchentities",
                    "search": clean_name,
                    "language": "en",
                    "type": "item",
                    "format": "json",
                    "limit": max(limit, 6),
                },
            )
            if resp.status_code == 200:
                search_items = list(resp.json().get("search") or [])
    except Exception:
        search_items = []

    if not search_items:
        # Fallback synthetic candidate anchored on provided query + hint
        hint_tokens = re.findall(r"[A-Za-z0-9]{2,}", context_hint or "")
        return [
            EntityCandidate(
                qid="CUSTOM",
                label=clean_name,
                description=context_hint.strip() if context_hint else "Target subject (Wikidata lookup unavailable)",
                anchor_terms=hint_tokens[:6],
                match_score=0.5,
            )
        ]

    qids = [str(it["id"]) for it in search_items if it.get("id")][:limit]
    entities_raw: dict[str, Any] = {}
    linked_qids: set[str] = set()

    try:
        with httpx.Client(timeout=8.0, headers=headers) as client:
            ent_resp = client.get(
                WIKIDATA_API,
                params={
                    "action": "wbgetentities",
                    "ids": "|".join(qids),
                    "props": "claims|descriptions|aliases|sitelinks",
                    "languages": "en",
                    "format": "json",
                },
            )
            if ent_resp.status_code == 200:
                entities_raw = ent_resp.json().get("entities") or {}

            for qid in qids:
                claims = (entities_raw.get(qid) or {}).get("claims") or {}
                for prop in ("P31", "P106", "P39", "P27", "P102"):
                    linked_qids.update(_extract_claim_qids(claims, prop, limit=3))

            label_map: dict[str, str] = {}
            if linked_qids:
                lbl_resp = client.get(
                    WIKIDATA_API,
                    params={
                        "action": "wbgetentities",
                        "ids": "|".join(sorted(linked_qids)[:45]),
                        "props": "labels",
                        "languages": "en",
                        "format": "json",
                    },
                )
                if lbl_resp.status_code == 200:
                    for lqid, lobj in (lbl_resp.json().get("entities") or {}).items():
                        lbl = ((lobj.get("labels") or {}).get("en") or {}).get("value")
                        if lbl:
                            label_map[lqid] = str(lbl)
    except Exception:
        label_map = {}

    hint_tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9]{2,}", context_hint or "")]

    def _build_one(item: dict[str, Any]) -> EntityCandidate:
        qid = str(item.get("id") or "")
        label = str(item.get("label") or clean_name)
        desc = str(item.get("description") or "").strip() or None
        raw = entities_raw.get(qid) or {}
        claims = raw.get("claims") or {}

        instance_qids = _extract_claim_qids(claims, "P31", limit=3)
        is_human = "Q5" in instance_qids
        occ_qids = _extract_claim_qids(claims, "P106", limit=4)
        off_qids = _extract_claim_qids(claims, "P39", limit=3)
        cnt_qids = _extract_claim_qids(claims, "P27", limit=2)
        party_qids = _extract_claim_qids(claims, "P102", limit=2)

        occupations = [label_map[i] for i in occ_qids if i in label_map]
        offices = [label_map[i] for i in off_qids if i in label_map]
        parties = [label_map[i] for i in party_qids if i in label_map]
        country = label_map[cnt_qids[0]] if cnt_qids and cnt_qids[0] in label_map else None
        x_handle = _extract_string_claim(claims, "P2002")
        aliases = [str(a.get("value")) for a in ((raw.get("aliases") or {}).get("en") or [])[:5] if a.get("value")]
        enwiki_title = (((raw.get("sitelinks") or {}).get("enwiki")) or {}).get("title")
        wiki_url, thumb_url = _fetch_wiki_thumbnail(enwiki_title)

        # Build concise semantic anchor terms to disambiguate Agent-Reach searches
        raw_anchors: list[str] = []
        raw_anchors.extend(offices[:2])
        raw_anchors.extend(parties[:2])
        raw_anchors.extend(occupations[:2])
        if country:
            raw_anchors.append(country)
        if desc:
            for tok in desc.split(","):
                cleaned = tok.strip()
                if cleaned and len(cleaned) >= 3 and cleaned.lower() not in {"human", "person"}:
                    raw_anchors.append(cleaned[:48])
        if x_handle:
            raw_anchors.append(f"@{x_handle}")

        seen_a: set[str] = set()
        anchors: list[str] = []
        for a in raw_anchors:
            al = a.lower()
            if al not in seen_a:
                seen_a.add(al)
                anchors.append(a)

        # Rank human public figures and context-hint matches highest
        haystack = " ".join([label, desc or "", " ".join(occupations), " ".join(offices), country or "", " ".join(parties), x_handle or ""]).lower()
        score = 0.55 if is_human else 0.25
        if label.lower() == clean_name.lower():
            score += 0.20
        if wiki_url:
            score += 0.10
        if x_handle:
            score += 0.05
        if hint_tokens:
            hits = sum(1 for t in hint_tokens if t in haystack)
            score += min(0.45, hits * 0.22)
        return EntityCandidate(
            qid=qid,
            label=label,
            description=desc,
            wikipedia_url=wiki_url,
            thumbnail_url=thumb_url,
            occupations=occupations,
            offices_held=offices,
            country=country,
            official_x_handle=x_handle,
            aliases=aliases,
            anchor_terms=anchors[:8],
            match_score=round(min(1.0, score), 3),
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        candidates = list(pool.map(_build_one, search_items[:limit]))

    candidates.sort(key=lambda c: c.match_score, reverse=True)
    return candidates


def resolve_locked_entity(
    query_name: str,
    context_hint: str | None = None,
    selected_qid: str | None = None,
) -> EntityCandidate:
    """Lock the exact target EntityCandidate by QID or top ranked candidate."""
    candidates = search_entity_candidates(query_name, context_hint=context_hint, limit=6)
    if selected_qid:
        for cand in candidates:
            if cand.qid.upper() == selected_qid.strip().upper():
                return cand
        # Directly look up specific QID if it was outside top search hits
        try:
            with httpx.Client(timeout=8.0, headers={"User-Agent": WIKIMEDIA_UA}) as client:
                resp = client.get(
                    WIKIDATA_API,
                    params={
                        "action": "wbgetentities",
                        "ids": selected_qid.strip(),
                        "props": "labels|descriptions|aliases|sitelinks",
                        "languages": "en",
                        "format": "json",
                    },
                )
                if resp.status_code == 200:
                    ent = (resp.json().get("entities") or {}).get(selected_qid.strip()) or {}
                    lbl = ((ent.get("labels") or {}).get("en") or {}).get("value") or query_name
                    desc = ((ent.get("descriptions") or {}).get("en") or {}).get("value")
                    enwiki_title = (((ent.get("sitelinks") or {}).get("enwiki")) or {}).get("title")
                    wiki_url, thumb_url = _fetch_wiki_thumbnail(enwiki_title)
                    anchors = [t.strip() for t in (desc or "").split(",") if t.strip()]
                    return EntityCandidate(
                        qid=selected_qid.strip(),
                        label=str(lbl),
                        description=desc,
                        wikipedia_url=wiki_url,
                        thumbnail_url=thumb_url,
                        anchor_terms=anchors[:6],
                        match_score=1.0,
                    )
        except Exception:
            pass
    return candidates[0]


def build_anchored_queries(entity: EntityCandidate, context_hint: str | None = None) -> list[str]:
    """Generate hyper-specific queries so Agent-Reach avoids ambiguous same-name results."""
    name = entity.label.strip()
    anchors: list[str] = []
    if context_hint and context_hint.strip():
        anchors.append(context_hint.strip())
    for term in entity.offices_held + entity.occupations + ([entity.country] if entity.country else []) + entity.anchor_terms:
        clean = term.strip().lstrip("@")
        if clean and clean.lower() != name.lower() and clean not in anchors:
            anchors.append(clean)
        if len(anchors) >= 3:
            break

    anchor_expr = " OR ".join(f'"{a}"' if " " in a else a for a in anchors[:3])
    q_disambig = f'"{name}" ({anchor_expr})' if anchor_expr else f'"{name}"'

    queries = [
        f'{q_disambig} (deepfake OR "fake video" OR hoax OR misinformation OR "fact check")',
        f'{q_disambig}',
        f'"{name}" {anchors[0] if anchors else ""} controversy OR viral OR false claim'.strip(),
    ]
    if entity.official_x_handle:
        queries.append(f'("{name}" OR "@{entity.official_x_handle}") (fake OR deepfake OR parody OR impersonation)')
    return list(dict.fromkeys(queries))


_POLITICAL_TOKENS = {"politician", "minister", "senator", "president", "prime minister", "congress", "parliament", "governor", "mayor", "leader", "election", "party", "mp", "mla"}
_SPORTS_TECH_CLASH_TOKENS = {"basketball", "nba", "bulls", "nba finals", "machine learning professor", "uc berkeley", "neural network paper", "football club", "goalkeeper", "comic artist"}


def score_post_entity_relevance(
    title: str,
    snippet: str,
    entity: EntityCandidate,
    context_hint: str | None = None,
) -> tuple[bool, float, list[str]]:
    """Gate out wrong-person homonym results after scraping by checking name + context anchors."""
    hay = f"{title} {snippet}".lower()
    name_tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9]{2,}", entity.label)]
    if not name_tokens:
        return True, 0.5, []

    full_name_hit = entity.label.lower() in hay
    token_hits = sum(1 for t in name_tokens if t in hay)
    alias_hit = any(al.lower() in hay for al in entity.aliases if len(al) >= 4)
    handle_hit = bool(entity.official_x_handle and f"@{entity.official_x_handle.lower()}" in hay)

    if not full_name_hit and not alias_hit and not handle_hit and token_hits < len(name_tokens):
        return False, 0.0, []

    matched_anchors: list[str] = []
    anchor_pool = list(entity.anchor_terms)
    if context_hint:
        anchor_pool.extend(re.findall(r"[A-Za-z0-9]{3,}", context_hint))

    for a in anchor_pool:
        al = a.lower().lstrip("@")
        if len(al) >= 3 and al in hay and a not in matched_anchors:
            matched_anchors.append(a)

    # Check if this entity looks political/specific vs unrelated clash domains
    entity_profile = " ".join([entity.description or "", *entity.occupations, *entity.offices_held]).lower()
    entity_is_political = any(tok in entity_profile for tok in _POLITICAL_TOKENS)
    if entity_is_political and not matched_anchors and any(clash in hay for clash in _SPORTS_TECH_CLASH_TOKENS):
        return False, 0.05, []

    # Check if an unrelated entity anchor clashes (e.g. searching AI researcher while post is purely NBA basketball)
    if "computer scientist" in entity_profile and not matched_anchors and ("nba" in hay or "basketball" in hay or "chicago bulls" in hay):
        return False, 0.05, []
    if "basketball" in entity_profile and not matched_anchors and ("uc berkeley" in hay or "machine learning" in hay or "bayesian" in hay):
        return False, 0.05, []

    # If the user's entity has strong role anchors AND we neither matched an anchor nor full_name + handle
    if len(anchor_pool) >= 2 and not matched_anchors and not handle_hit:
        # Allow through only if full exact multi-word name matched clearly and no known clash appeared
        if full_name_hit and len(name_tokens) >= 2:
            return True, 0.58, matched_anchors
        return False, 0.25, []

    conf = 0.62 + (0.14 if full_name_hit else 0.0) + min(0.24, 0.08 * len(matched_anchors))
    return True, round(min(1.0, conf), 2), matched_anchors
