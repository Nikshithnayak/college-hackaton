"""IOC extractor, defang normalizer, CVE/crypto parser, and QR+OCR image pivoter."""

from __future__ import annotations

import ipaddress
import re
import warnings
from pathlib import Path
from urllib.parse import urlparse

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.schemas.cyber import ExtractedIOCs
from app.services.forensics.ocr_extractor import extract_ocr_text_local

with warnings.catch_warnings():
    warnings.simplefilter("ignore", SyntaxWarning)
    import iocextract


_DOMAIN_RE = re.compile(
    r"\b(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\[\.\]|\.))+(?:com|org|net|io|co|in|gov|edu|info|biz|xyz|top|online|site|app|ai|dev|me|uk|ru|cn|tk|pw|cc)\b",
    re.IGNORECASE,
)
_CVE_RE = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.IGNORECASE)
_ETH_RE = re.compile(r"\b0x[a-fA-F0-9]{40}\b")
_BTC_RE = re.compile(r"\b(?:bc1[a-zA-HJ-NP-Z0-9]{25,39}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})\b")


def _refang_domain_token(token: str) -> str:
    return token.replace("[.]", ".").replace("(.)", ".").strip(".,;:)'\"").lower()


def _is_valid_public_ipv4(ip_str: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(ip_str.strip())
        return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved)
    except Exception:
        return False


def decode_qr_from_image(image_path: Path) -> list[str]:
    """Decode zero, one, or multiple QR codes from an image/screenshot using OpenCV."""
    if not image_path.exists():
        return []
    try:
        with Image.open(image_path) as raw:
            rgb = ImageOps.exif_transpose(raw).convert("RGB")
            bgr = cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2BGR)
        detector = cv2.QRCodeDetector()
        ok, decoded_info, _, _ = detector.detectAndDecodeMulti(bgr)
        payloads: list[str] = []
        if ok and decoded_info:
            for item in decoded_info:
                cleaned = str(item or "").strip()
                if cleaned and cleaned not in payloads:
                    payloads.append(cleaned)
        if not payloads:
            single, _, _ = detector.detectAndDecode(bgr)
            cleaned = str(single or "").strip()
            if cleaned:
                payloads.append(cleaned)
        return payloads[:10]
    except Exception:
        return []


def extract_iocs_from_text_and_image(
    text: str,
    image_path: Path | None = None,
) -> tuple[ExtractedIOCs, str | None]:
    """Extract and normalize URLs, domains, IPs, hashes, CVEs, wallets, and image QR/OCR strings."""
    qr_payloads: list[str] = []
    ocr_text: str | None = None
    combined_parts: list[str] = [text or ""]

    if image_path is not None and image_path.exists():
        qr_payloads = decode_qr_from_image(image_path)
        if qr_payloads:
            combined_parts.append(" ".join(qr_payloads))
        ocr_text = extract_ocr_text_local([image_path], max_chars=1200)
        if ocr_text:
            combined_parts.append(ocr_text)

    merged_text = "\n".join(p for p in combined_parts if p.strip())
    urls: list[str] = []
    domains: list[str] = []
    ipv4s: list[str] = []
    ipv6s: list[str] = []
    sha256s: list[str] = []
    md5s: list[str] = []
    emails: list[str] = []

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        for u in iocextract.extract_urls(merged_text, refang=True):
            cleaned = str(u).strip().rstrip(".,;)\"'")
            if cleaned.startswith(("http://", "https://")) and cleaned not in urls:
                urls.append(cleaned)
                host = (urlparse(cleaned).hostname or "").lower().lstrip("www.")
                if host and host not in domains and not _is_ip(host):
                    domains.append(host)
            if len(urls) >= 25:
                break

        for ip in iocextract.extract_ipv4s(merged_text, refang=True):
            ip_c = str(ip).strip()
            if ip_c not in ipv4s:
                ipv4s.append(ip_c)
            if len(ipv4s) >= 20:
                break

        for ip6 in iocextract.extract_ipv6s(merged_text):
            s = str(ip6).strip()
            if s not in ipv6s:
                ipv6s.append(s)
            if len(ipv6s) >= 10:
                break

        for h in iocextract.extract_sha256_hashes(merged_text):
            hs = str(h).strip().lower()
            if hs not in sha256s:
                sha256s.append(hs)
            if len(sha256s) >= 15:
                break

        for h in iocextract.extract_md5_hashes(merged_text):
            hs = str(h).strip().lower()
            if hs not in md5s:
                md5s.append(hs)
            if len(md5s) >= 15:
                break

        for em in iocextract.extract_emails(merged_text, refang=True):
            es = str(em).strip().lower()
            if es not in emails:
                emails.append(es)
                if "@" in es:
                    dom = es.split("@", 1)[1].lstrip("www.")
                    if dom and dom not in domains:
                        domains.append(dom)
            if len(emails) >= 15:
                break

    for match in _DOMAIN_RE.findall(merged_text):
        dom = _refang_domain_token(match).lstrip("www.")
        if dom and dom not in domains and not any(dom.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".gif", ".mp4", ".wav", ".pdf")):
            domains.append(dom)
        if len(domains) >= 25:
            break

    cves: list[str] = []
    for c in _CVE_RE.findall(merged_text):
        cu = c.upper()
        if cu not in cves:
            cves.append(cu)
        if len(cves) >= 15:
            break

    crypto_addresses: list[str] = []
    for w in _ETH_RE.findall(merged_text) + _BTC_RE.findall(merged_text):
        if w not in crypto_addresses:
            crypto_addresses.append(w)
        if len(crypto_addresses) >= 15:
            break

    extracted_summary_parts = []
    if qr_payloads:
        extracted_summary_parts.append(f"QR: {' | '.join(qr_payloads)}")
    if ocr_text:
        extracted_summary_parts.append(f"OCR: {ocr_text}")

    return (
        ExtractedIOCs(
            urls=urls,
            domains=domains,
            ipv4s=ipv4s,
            ipv6s=ipv6s,
            sha256s=sha256s,
            md5s=md5s,
            emails=emails,
            cves=cves,
            crypto_addresses=crypto_addresses,
            qr_payloads=qr_payloads,
        ),
        ("\n".join(extracted_summary_parts) if extracted_summary_parts else None),
    )


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except Exception:
        return False


def count_total_iocs(iocs: ExtractedIOCs) -> int:
    return (
        len(iocs.urls)
        + len(iocs.domains)
        + len(iocs.ipv4s)
        + len(iocs.ipv6s)
        + len(iocs.sha256s)
        + len(iocs.md5s)
        + len(iocs.emails)
        + len(iocs.cves)
        + len(iocs.crypto_addresses)
    )
