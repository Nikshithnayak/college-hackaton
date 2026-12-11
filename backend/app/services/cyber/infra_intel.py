"""Keyless + optional-keyed Threat Intelligence, DNS, RDAP, crt.sh, BGPView, Shodan, CISA KEV & dnstwist enricher."""

from __future__ import annotations

import ipaddress
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

import dns.resolver
import dnstwist
import httpx

from app.core.config import Settings
from app.db.database import Database
from app.schemas.cyber import CisaKevMatch, DomainInfraProfile, ThreatIntelHit, TyposquatHit

logger = logging.getLogger(__name__)

_SAFE_DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$", re.I)
_VT_LOCK = threading.Lock()
_LAST_VT_CALL = 0.0

CISA_KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
OPENPHISH_FEED_URL = "https://openphish.com/feed.txt"


def _is_safe_domain(domain: str) -> bool:
    d = (domain or "").strip().lower().lstrip("www.")
    if not d or len(d) > 253 or d.endswith((".local", ".internal", ".localhost")):
        return False
    return bool(_SAFE_DOMAIN_RE.match(d))


def _is_public_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str.strip())
        return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved)
    except Exception:
        return False


def _cached_get_json(
    db: Database,
    cache_key: str,
    provider: str,
    url: str,
    *,
    ttl_seconds: int = 21600,
    timeout: float = 8.0,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
) -> dict[str, Any] | list[Any] | None:
    cached = db.cache_get(cache_key)
    if cached is not None:
        return cached
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers or {"User-Agent": "VeriLensCyberHunt/1.0"}) as client:
            resp = client.get(url, params=params)
        if resp.status_code != 200:
            return None
        data = resp.json()
        db.cache_set(cache_key, provider, data, ttl_seconds=ttl_seconds)
        return data
    except Exception as exc:
        logger.debug("%s fetch failed for %s: %s", provider, url, exc)
        return None


def sync_threat_feeds(db: Database) -> dict[str, Any]:
    """Sync keyless OpenPhish Community URLs and CISA KEV catalog into local SQLite tables."""
    res: dict[str, Any] = {"openphish_synced": 0, "cisa_kev_synced": 0, "errors": []}
    with httpx.Client(timeout=18.0, follow_redirects=True, headers={"User-Agent": "VeriLensFeedSync/1.0"}) as client:
        try:
            op_resp = client.get(OPENPHISH_FEED_URL)
            if op_resp.status_code == 200:
                lines = [ln.strip() for ln in op_resp.text.splitlines() if ln.strip().startswith("http")]
                res["openphish_synced"] = db.replace_openphish_urls(lines)
            else:
                res["errors"].append(f"OpenPhish HTTP {op_resp.status_code}")
        except Exception as exc:
            res["errors"].append(f"OpenPhish: {exc}")

        try:
            kev_resp = client.get(CISA_KEV_URL)
            if kev_resp.status_code == 200:
                vulns = list((kev_resp.json() or {}).get("vulnerabilities") or [])
                res["cisa_kev_synced"] = db.upsert_cisa_kev(vulns)
            else:
                res["errors"].append(f"CISA KEV HTTP {kev_resp.status_code}")
        except Exception as exc:
            res["errors"].append(f"CISA KEV: {exc}")
    return res


def _resolve_dns_records(domain: str) -> dict[str, Any]:
    resolver = dns.resolver.Resolver(configure=True)
    resolver.timeout = 2.5
    resolver.lifetime = 4.0
    a_records: list[str] = []
    mx_records: list[str] = []
    has_spf = False
    has_dmarc = False

    try:
        for ans in resolver.resolve(domain, "A"):
            ip = ans.to_text().strip()
            if _is_public_ip(ip) and ip not in a_records:
                a_records.append(ip)
    except Exception:
        pass
    try:
        for ans in resolver.resolve(domain, "MX"):
            mx_records.append(str(ans.exchange).rstrip("."))
    except Exception:
        pass
    try:
        for ans in resolver.resolve(domain, "TXT"):
            txt = ans.to_text().lower()
            if "v=spf1" in txt:
                has_spf = True
    except Exception:
        pass
    try:
        for ans in resolver.resolve(f"_dmarc.{domain}", "TXT"):
            txt = ans.to_text().lower()
            if "v=dmarc1" in txt:
                has_dmarc = True
    except Exception:
        pass

    return {
        "a_records": a_records[:6],
        "mx_records": mx_records[:4],
        "has_spf": has_spf,
        "has_dmarc": has_dmarc,
    }


def _fetch_rdap_domain(db: Database, domain: str) -> tuple[str | None, int | None, str | None]:
    data = _cached_get_json(
        db,
        f"rdap:domain:{domain}",
        "rdap",
        f"https://rdap.org/domain/{domain}",
        ttl_seconds=86400,
        timeout=7.0,
    )
    if not isinstance(data, dict):
        return None, None, None
    created_at: str | None = None
    age_days: int | None = None
    for ev in data.get("events") or []:
        if isinstance(ev, dict) and ev.get("eventAction") == "registration":
            created_at = str(ev.get("eventDate") or "")[:19] or None
            break
    if created_at:
        try:
            dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_days = max(0, (datetime.now(timezone.utc) - dt).days)
        except Exception:
            pass

    registrar: str | None = None
    for ent in data.get("entities") or []:
        if not isinstance(ent, dict):
            continue
        if "registrar" in (ent.get("roles") or []):
            vcard = ent.get("vcardArray")
            if isinstance(vcard, list) and len(vcard) > 1 and isinstance(vcard[1], list):
                for item in vcard[1]:
                    if isinstance(item, list) and len(item) >= 4 and item[0] == "fn":
                        registrar = str(item[3])
                        break
            if not registrar:
                registrar = str(ent.get("handle") or "") or None
            break
    return created_at, age_days, registrar


def _fetch_crt_subdomains(db: Database, domain: str) -> list[str]:
    data = _cached_get_json(
        db,
        f"crtsh:{domain}",
        "crtsh",
        f"https://crt.sh/?q=%25.{domain}&output=json",
        ttl_seconds=21600,
        timeout=9.0,
    )
    if not isinstance(data, list):
        return []
    subs: list[str] = []
    seen: set[str] = set()
    for row in data[:180]:
        if not isinstance(row, dict):
            continue
        for name in str(row.get("name_value") or "").splitlines():
            clean = name.strip().lower().lstrip("*.")
            if clean and clean.endswith(domain) and clean not in seen:
                seen.add(clean)
                subs.append(clean)
    return subs


def _fetch_bgp_asn(db: Database, ip: str) -> tuple[str | None, str | None]:
    if not _is_public_ip(ip):
        return None, None
    data = _cached_get_json(
        db,
        f"bgpview:ip:{ip}",
        "bgpview",
        f"https://api.bgpview.io/ip/{ip}",
        ttl_seconds=86400,
        timeout=6.0,
    )
    if not isinstance(data, dict):
        return None, None
    prefixes = ((data.get("data") or {}).get("prefixes")) or []
    for p in prefixes:
        asn_info = p.get("asn") if isinstance(p, dict) else None
        if isinstance(asn_info, dict) and asn_info.get("asn"):
            asn_num = f"AS{asn_info['asn']}"
            asn_org = str(asn_info.get("description") or asn_info.get("name") or "") or None
            return asn_num, asn_org
    return None, None


def _fetch_shodan_internetdb(db: Database, ip: str) -> tuple[list[int], list[str], list[str]]:
    if not _is_public_ip(ip):
        return [], [], []
    data = _cached_get_json(
        db,
        f"shodan_idb:{ip}",
        "shodan_internetdb",
        f"https://internetdb.shodan.io/{ip}",
        ttl_seconds=21600,
        timeout=6.0,
    )
    if not isinstance(data, dict):
        return [], [], []
    ports = [int(p) for p in (data.get("ports") or []) if isinstance(p, int)][:25]
    tags = [str(t) for t in (data.get("tags") or [])][:15]
    cves = [str(c).upper() for c in (data.get("vulns") or [])][:20]
    return ports, tags, cves


def _fetch_epss_scores(db: Database, cves: list[str]) -> dict[str, float]:
    cleaned = [c.upper() for c in cves[:10] if re.match(r"^CVE-\d{4}-\d{4,7}$", c, re.I)]
    if not cleaned:
        return {}
    key = "epss:" + ",".join(sorted(cleaned))
    data = _cached_get_json(
        db,
        key,
        "epss",
        f"https://api.first.org/data/v1/epss?cve={','.join(cleaned)}",
        ttl_seconds=86400,
        timeout=6.0,
    )
    if not isinstance(data, dict):
        return {}
    scores: dict[str, float] = {}
    for row in data.get("data") or []:
        if isinstance(row, dict) and row.get("cve"):
            try:
                scores[str(row["cve"]).upper()] = round(float(row.get("epss") or 0.0), 4)
            except Exception:
                pass
    return scores


def profile_domain_infrastructure(db: Database, domain: str) -> DomainInfraProfile:
    """Gather passive DNS, RDAP registration age, crt.sh, BGPView ASN, Shodan InternetDB & KEV/EPSS."""
    d = domain.strip().lower().lstrip("www.")
    if not _is_safe_domain(d):
        return DomainInfraProfile(domain=d, flags=["Invalid or local domain skipped"])

    dns_info = _resolve_dns_records(d)
    rdap_created, age_days, registrar = _fetch_rdap_domain(db, d)
    ct_subs = _fetch_crt_subdomains(db, d)

    primary_ip = dns_info["a_records"][0] if dns_info["a_records"] else None
    asn: str | None = None
    asn_org: str | None = None
    ports: list[int] = []
    tags: list[str] = []
    cves: list[str] = []

    if primary_ip:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_bgp = pool.submit(_fetch_bgp_asn, db, primary_ip)
            f_shodan = pool.submit(_fetch_shodan_internetdb, db, primary_ip)
            asn, asn_org = f_bgp.result()
            ports, tags, cves = f_shodan.result()

    kev_rows = db.get_cisa_kev_matches(cves)
    epss_map = _fetch_epss_scores(db, [k["cve_id"] for k in kev_rows] + cves[:5])
    kev_matches = [
        CisaKevMatch(
            cve_id=row["cve_id"],
            vendor=row.get("vendor"),
            product=row.get("product"),
            vulnerability_name=row.get("vulnerability_name"),
            date_added=row.get("date_added"),
            due_date=row.get("due_date"),
            known_ransomware=row.get("known_ransomware"),
            epss_score=epss_map.get(row["cve_id"]),
        )
        for row in kev_rows
    ]

    flags: list[str] = []
    if age_days is not None and age_days <= 30:
        flags.append(f"Newly registered domain ({age_days} days old)")
    if not dns_info["has_spf"] and not dns_info["has_dmarc"]:
        flags.append("Missing SPF & DMARC email authentication records")
    if kev_matches:
        flags.append(f"Host IP linked to {len(kev_matches)} CISA KEV actively exploited CVE(s)")
    if any(t in {"compromised", "doublepulsar", "malware"} for t in tags):
        flags.append(f"Shodan InternetDB risk tag(s): {', '.join(tags)}")

    return DomainInfraProfile(
        domain=d,
        rdap_created_at=rdap_created,
        domain_age_days=age_days,
        registrar=registrar,
        a_records=dns_info["a_records"],
        mx_records=dns_info["mx_records"],
        has_spf=dns_info["has_spf"],
        has_dmarc=dns_info["has_dmarc"],
        asn=asn,
        asn_org=asn_org,
        ct_subdomains_count=len(ct_subs),
        ct_sample_subdomains=ct_subs[:8],
        shodan_ports=ports,
        shodan_tags=tags,
        shodan_cves=cves,
        kev_matches=kev_matches,
        flags=flags,
    )


def scan_typosquat_domains(db: Database, domain: str, max_candidates: int = 36) -> list[TyposquatHit]:
    """Generate lookalike permutations via dnstwist.Fuzzer and check live DNS A/MX records safely."""
    d = domain.strip().lower().lstrip("www.")
    if not _is_safe_domain(d):
        return []
    cache_key = f"dnstwist:{d}"
    cached = db.cache_get(cache_key)
    if isinstance(cached, list):
        return [TyposquatHit(**item) for item in cached]

    try:
        fuzzer = dnstwist.Fuzzer(d)
        fuzzer.generate()
        perms = [
            p for p in fuzzer.permutations()
            if isinstance(p, dict)
            and p.get("fuzzer") != "*original"
            and not str(p.get("domain") or "").startswith("xn--")
        ][:max_candidates]
    except Exception:
        return []

    def _probe(item: dict[str, Any]) -> TyposquatHit | None:
        cand = str(item.get("domain") or "").strip().lower()
        if not cand or cand == d:
            return None
        resolver = dns.resolver.Resolver(configure=True)
        resolver.timeout = 1.8
        resolver.lifetime = 2.5
        ipv4: str | None = None
        mx: str | None = None
        try:
            ans = resolver.resolve(cand, "A")
            for r in ans:
                ip = r.to_text().strip()
                if _is_public_ip(ip):
                    ipv4 = ip
                    break
        except Exception:
            return None
        if not ipv4:
            return None
        try:
            mx_ans = resolver.resolve(cand, "MX")
            for r in mx_ans:
                mx = str(r.exchange).rstrip(".")
                break
        except Exception:
            pass
        return TyposquatHit(domain=cand, fuzzer=str(item.get("fuzzer") or "variant"), ipv4=ipv4, mx=mx)

    hits: list[TyposquatHit] = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        for res in pool.map(_probe, perms):
            if res is not None:
                hits.append(res)

    # Enrich top 5 resolving typosquats with RDAP registration date
    for h in hits[:5]:
        created, _, _ = _fetch_rdap_domain(db, h.domain)
        h.rdap_created_at = created

    db.cache_set(cache_key, "dnstwist", [h.model_dump() for h in hits], ttl_seconds=21600)
    return hits


def _query_keyed_threat_feeds(
    db: Database,
    settings: Settings,
    *,
    urls: list[str],
    domains: list[str],
    ips: list[str],
    hashes: list[str],
) -> tuple[list[ThreatIntelHit], dict[str, str]]:
    """Query configured optional Threat Intel APIs while respecting free rate limits and recording statuses."""
    hits: list[ThreatIntelHit] = []
    diag: dict[str, str] = {}

    # 1. Local OpenPhish check (always active, zero API key)
    if urls:
        matched_op = db.match_openphish_urls(urls)
        for u in matched_op:
            hits.append(
                ThreatIntelHit(
                    provider="OpenPhish",
                    indicator=u,
                    indicator_type="url",
                    verdict="malicious",
                    confidence=0.95,
                    summary="Exact URL matched active OpenPhish Community phishing feed.",
                )
            )
        diag["openphish"] = f"checked ({len(matched_op)} hit(s))"
    else:
        diag["openphish"] = "active (no URL IOCs in input)"

    # 2. urlscan.io Search (works keyless partially for read-only public searches, stronger with API key)
    if domains:
        target_dom = domains[0]
        headers = {"User-Agent": "VeriLensCyberHunt/1.0"}
        if settings.urlscan_api_key:
            headers["API-Key"] = settings.urlscan_api_key
        us_data = _cached_get_json(
            db,
            f"urlscan:dom:{target_dom}",
            "urlscan",
            "https://urlscan.io/api/v1/search/",
            params={"q": f"domain:{target_dom}", "size": 5},
            headers=headers,
            ttl_seconds=10800,
        )
        if isinstance(us_data, dict):
            results = us_data.get("results") or []
            mal = [r for r in results if ((r.get("verdicts") or {}).get("overall") or {}).get("malicious")]
            diag["urlscan"] = f"ok ({len(results)} public scans, {len(mal)} malicious)"
            if results:
                first_res = results[0]
                hits.append(
                    ThreatIntelHit(
                        provider="urlscan.io",
                        indicator=target_dom,
                        indicator_type="domain",
                        verdict="malicious" if mal else "info",
                        confidence=0.88 if mal else 0.35,
                        reference_url=first_res.get("result"),
                        summary=f"Found {len(results)} historical urlscan.io sandbox snapshot(s) ({len(mal)} flagged malicious).",
                    )
                )
        else:
            diag["urlscan"] = "unavailable or rate-limited"

    # 3. AlienVault OTX
    if settings.otx_api_key and (domains or ips):
        ind_type = "domain" if domains else "IPv4"
        ind_val = domains[0] if domains else ips[0]
        otx_data = _cached_get_json(
            db,
            f"otx:{ind_type}:{ind_val}",
            "otx",
            f"https://otx.alienvault.com/api/v1/indicators/{ind_type}/{ind_val}/general",
            headers={"X-OTX-API-KEY": settings.otx_api_key},
            ttl_seconds=21600,
        )
        if isinstance(otx_data, dict):
            pulses = int(((otx_data.get("pulse_info") or {}).get("count")) or 0)
            diag["alienvault_otx"] = f"ok ({pulses} pulse(s))"
            hits.append(
                ThreatIntelHit(
                    provider="AlienVault OTX",
                    indicator=ind_val,
                    indicator_type="domain" if ind_type == "domain" else "ip",
                    verdict="malicious" if pulses >= 3 else ("suspicious" if pulses >= 1 else "clean"),
                    confidence=min(0.95, 0.55 + pulses * 0.08) if pulses else 0.75,
                    reference_url=f"https://otx.alienvault.com/indicator/{ind_type.lower()}/{ind_val}",
                    summary=f"Referenced in {pulses} AlienVault OTX community threat pulse(s).",
                )
            )
        else:
            diag["alienvault_otx"] = "error or invalid key"
    else:
        diag["alienvault_otx"] = "skipped (set OTX_API_KEY in .env)"

    # 4. abuse.ch URLhaus & ThreatFox
    if settings.abusech_auth_key and (urls or domains or ips or hashes):
        headers = {"Auth-Key": settings.abusech_auth_key, "User-Agent": "VeriLensCyberHunt/1.0"}
        try:
            with httpx.Client(timeout=8.0, headers=headers) as client:
                if urls:
                    r = client.post("https://urlhaus-api.abuse.ch/v1/url/", data={"url": urls[0]})
                    if r.status_code == 200:
                        j = r.json()
                        qstatus = j.get("query_status")
                        is_ok = qstatus == "ok"
                        hits.append(
                            ThreatIntelHit(
                                provider="abuse.ch URLhaus",
                                indicator=urls[0],
                                indicator_type="url",
                                verdict="malicious" if is_ok else "clean",
                                confidence=0.92 if is_ok else 0.70,
                                malware_family=j.get("threat"),
                                reference_url=j.get("urlhaus_reference"),
                                summary=f"URLhaus status: {qstatus}" + (f" ({j.get('threat')})" if is_ok else ""),
                            )
                        )
                ioc_target = (ips or domains or hashes)[0]
                r_tf = client.post("https://threatfox-api.abuse.ch/api/v1/", json={"query": "search_ioc", "search_term": ioc_target})
                if r_tf.status_code == 200:
                    jtf = r_tf.json()
                    tf_ok = jtf.get("query_status") == "ok" and bool(jtf.get("data"))
                    first = (jtf.get("data") or [{}])[0] if tf_ok else {}
                    hits.append(
                        ThreatIntelHit(
                            provider="abuse.ch ThreatFox",
                            indicator=ioc_target,
                            indicator_type="ip" if ips and ioc_target == ips[0] else ("hash" if ioc_target in hashes else "domain"),
                            verdict="malicious" if tf_ok else "clean",
                            confidence=0.90 if tf_ok else 0.65,
                            malware_family=first.get("malware_printable"),
                            summary=f"ThreatFox match: {first.get('malware_printable')} ({first.get('threat_type')})" if tf_ok else "No ThreatFox IOC hits.",
                        )
                    )
            diag["abusech"] = "ok (URLhaus + ThreatFox)"
        except Exception as exc:
            diag["abusech"] = f"error ({exc})"
    else:
        diag["abusech"] = "skipped (set ABUSECH_AUTH_KEY in .env)"

    # 5. VirusTotal (strict SQLite cache + 4 req/min guard)
    if settings.vt_api_key and (hashes or domains or ips):
        vt_kind = "files" if hashes else ("domains" if domains else "ip_addresses")
        vt_val = (hashes or domains or ips)[0]
        vt_cache_key = f"vt:{vt_kind}:{vt_val}"
        vt_data = db.cache_get(vt_cache_key)
        if vt_data is None:
            global _LAST_VT_CALL
            with _VT_LOCK:
                elapsed = time.time() - _LAST_VT_CALL
                if elapsed < 15.2 and _LAST_VT_CALL > 0:
                    diag["virustotal"] = "throttled to preserve 4/min free limit"
                else:
                    try:
                        with httpx.Client(timeout=8.0, headers={"x-apikey": settings.vt_api_key}) as client:
                            resp = client.get(f"https://www.virustotal.com/api/v3/{vt_kind}/{vt_val}")
                        _LAST_VT_CALL = time.time()
                        if resp.status_code == 200:
                            vt_data = resp.json()
                            db.cache_set(vt_cache_key, "virustotal", vt_data, ttl_seconds=86400)
                        elif resp.status_code == 404:
                            vt_data = {"not_found": True}
                            db.cache_set(vt_cache_key, "virustotal", vt_data, ttl_seconds=3600)
                        else:
                            diag["virustotal"] = f"HTTP {resp.status_code}"
                    except Exception as exc:
                        diag["virustotal"] = f"error ({exc})"
        if isinstance(vt_data, dict):
            if vt_data.get("not_found"):
                diag["virustotal"] = "ok (not seen in VirusTotal)"
            else:
                stats = (((vt_data.get("data") or {}).get("attributes") or {}).get("last_analysis_stats")) or {}
                mal_c = int(stats.get("malicious") or 0)
                susp_c = int(stats.get("suspicious") or 0)
                diag["virustotal"] = f"ok ({mal_c} malicious, {susp_c} suspicious)"
                hits.append(
                    ThreatIntelHit(
                        provider="VirusTotal",
                        indicator=vt_val,
                        indicator_type="hash" if vt_kind == "files" else ("domain" if vt_kind == "domains" else "ip"),
                        verdict="malicious" if mal_c >= 2 else ("suspicious" if (mal_c + susp_c) >= 1 else "clean"),
                        confidence=min(0.98, 0.6 + mal_c * 0.05) if mal_c else 0.80,
                        summary=f"VirusTotal engines: {mal_c} malicious, {susp_c} suspicious.",
                    )
                )
    else:
        diag["virustotal"] = "skipped (set VT_API_KEY in .env)"

    # 6. GreyNoise Community & AbuseIPDB on first public IP
    if ips and _is_public_ip(ips[0]):
        ip0 = ips[0]
        if settings.greynoise_api_key:
            gn = _cached_get_json(
                db,
                f"greynoise:{ip0}",
                "greynoise",
                f"https://api.greynoise.io/v3/community/{ip0}",
                headers={"key": settings.greynoise_api_key},
                ttl_seconds=21600,
            )
            if isinstance(gn, dict):
                cls = str(gn.get("classification") or "unknown")
                diag["greynoise"] = f"ok ({cls})"
                hits.append(
                    ThreatIntelHit(
                        provider="GreyNoise Community",
                        indicator=ip0,
                        indicator_type="ip",
                        verdict="malicious" if cls == "malicious" else ("clean" if gn.get("riot") else "info"),
                        confidence=0.80,
                        reference_url=gn.get("link"),
                        summary=f"GreyNoise classification: {cls} (noise={gn.get('noise')}, riot={gn.get('riot')}).",
                    )
                )
        else:
            diag["greynoise"] = "skipped (set GREYNOISE_API_KEY in .env)"

        if settings.abuseipdb_api_key:
            ab = _cached_get_json(
                db,
                f"abuseipdb:{ip0}",
                "abuseipdb",
                "https://api.abuseipdb.com/api/v2/check",
                params={"ipAddress": ip0, "maxAgeInDays": 90},
                headers={"Key": settings.abuseipdb_api_key, "Accept": "application/json"},
                ttl_seconds=21600,
            )
            if isinstance(ab, dict) and isinstance(ab.get("data"), dict):
                score = int(ab["data"].get("abuseConfidenceScore") or 0)
                diag["abuseipdb"] = f"ok (abuseScore={score}%)"
                hits.append(
                    ThreatIntelHit(
                        provider="AbuseIPDB",
                        indicator=ip0,
                        indicator_type="ip",
                        verdict="malicious" if score >= 50 else ("suspicious" if score >= 15 else "clean"),
                        confidence=min(0.95, 0.5 + score / 200.0),
                        summary=f"AbuseIPDB confidence {score}% across {ab['data'].get('totalReports', 0)} report(s).",
                    )
                )
        else:
            diag["abuseipdb"] = "skipped (set ABUSEIPDB_API_KEY in .env)"
    else:
        diag["greynoise"] = "skipped (no public IPv4 in input or GREYNOISE_API_KEY unset)"
        diag["abuseipdb"] = "skipped (no public IPv4 in input or ABUSEIPDB_API_KEY unset)"

    return hits, diag
