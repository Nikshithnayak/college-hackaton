"""SSRF-safe media ingestion, URL scraping, and ffmpeg decomposition."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import mimetypes
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura
from bs4 import BeautifulSoup
from PIL import Image, UnidentifiedImageError


class MediaIngestionError(Exception):
    """Raised when media download, validation, or decomposition fails."""


class BlockedSourceError(MediaIngestionError):
    """Raised when a target website blocks automated fetching (401/403/login wall)."""


@dataclass
class IngestedInput:
    media_type: Literal["image", "audio", "video", "text"]
    file_path: Path | None
    sha256_hash: str
    extracted_caption: str | None = None
    source_title: str | None = None
    notes: list[str] | None = None
    redirect_hops: list[dict[str, Any]] | None = None
    resolved_domain: str | None = None
    scraping_method: str | None = None
    extracted_transcript: str | None = None


URL_SHORTENER_DOMAINS = {
    "bit.ly", "t.co", "tinyurl.com", "ow.ly", "rb.gy", "is.gd", "buff.ly",
    "cutt.ly", "tiny.cc", "shorturl.at", "lnkd.in", "youtu.be",
}


def _collect_redirect_hops(resp: httpx.Response) -> tuple[list[dict[str, Any]], str | None]:
    hops: list[dict[str, Any]] = []
    chain = [*(resp.history or []), resp]
    for item in chain:
        u = str(item.url)
        dom = (urlparse(u).hostname or "").lower()
        hops.append({"url": u, "domain": dom, "status_code": int(item.status_code)})
    final_domain = hops[-1]["domain"] if hops else None
    return hops, final_domain


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_sha256_file(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


_NAT64_NET = ipaddress.IPv6Network("64:ff9b::/96")


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address):
        if ip_obj.ipv4_mapped is not None:
            return _is_blocked_ip(ip_obj.ipv4_mapped)
        if ip_obj in _NAT64_NET:
            embedded_v4 = ipaddress.IPv4Address(int(ip_obj) & 0xFFFFFFFF)
            return _is_blocked_ip(embedded_v4)
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
        or ip_obj.is_reserved
    )


def validate_public_url(raw_url: str) -> str:
    """Validate URL scheme and reject private/loopback/link-local targets (SSRF protection)."""
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise MediaIngestionError("URL must begin with http:// or https:// and include a valid host.")

    hostname = parsed.hostname.lower()
    if hostname in {"localhost", "127.0.0.1", "::1"} or hostname.endswith(".local"):
        raise MediaIngestionError("Local and private network URLs are not allowed.")

    try:
        addr_info = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise MediaIngestionError(f"Could not resolve hostname '{hostname}': {exc}") from exc

    for info in addr_info:
        ip_str = info[4][0]
        ip_obj = ipaddress.ip_address(ip_str)
        if _is_blocked_ip(ip_obj):
            raise MediaIngestionError(f"Refused non-public destination IP: {ip_str}")
    return url


def probe_media(file_path: Path) -> dict[str, Any]:
    """Run ffprobe to inspect container metadata, streams, and duration."""
    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if proc.returncode != 0 or not proc.stdout.strip():
        return {
            "duration_sec": 0.0,
            "has_video": False,
            "has_audio": False,
            "format_name": "",
            "tags": {},
        }

    data = json.loads(proc.stdout)
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]

    duration_raw = fmt.get("duration") or (video_streams[0].get("duration") if video_streams else None) or 0.0
    try:
        duration_sec = float(duration_raw)
    except (TypeError, ValueError):
        duration_sec = 0.0

    # Treat single-frame image codecs (mjpeg/png/webp with <= 1 frame and no audio) as images, not video
    is_still_codec = bool(
        video_streams
        and len(audio_streams) == 0
        and video_streams[0].get("codec_name") in {"mjpeg", "png", "webp", "bmp", "tiff"}
        and duration_sec <= 0.1
    )

    return {
        "duration_sec": round(duration_sec, 3),
        "has_video": bool(video_streams) and not is_still_codec,
        "has_audio": bool(audio_streams),
        "format_name": fmt.get("format_name", ""),
        "tags": fmt.get("tags", {}) or {},
        "video_codec": video_streams[0].get("codec_name") if video_streams else None,
        "audio_codec": audio_streams[0].get("codec_name") if audio_streams else None,
        "width": video_streams[0].get("width") if video_streams else None,
        "height": video_streams[0].get("height") if video_streams else None,
    }


def detect_media_type(file_path: Path, content_type: str | None = None) -> Literal["image", "audio", "video"]:
    """Determine accurate media type from image probe, ffprobe streams, and MIME hints."""
    try:
        with Image.open(file_path) as img:
            is_animated = bool(getattr(img, "is_animated", False) and getattr(img, "n_frames", 1) > 1)
            if not is_animated:
                return "image"
    except (UnidentifiedImageError, OSError):
        pass

    probe = probe_media(file_path)
    if probe["has_video"]:
        return "video"
    if probe["has_audio"]:
        return "audio"

    guessed = content_type or mimetypes.guess_type(str(file_path))[0] or ""
    if guessed.startswith("image/"):
        return "image"
    if guessed.startswith("audio/"):
        return "audio"
    if guessed.startswith("video/"):
        return "video"
    raise MediaIngestionError("Unsupported or corrupted media file. Upload an image, audio, or video file.")


def extract_video_keyframes(video_path: Path, out_dir: Path, max_frames: int = 8) -> list[tuple[float, Path]]:
    """Extract evenly distributed keyframes across a video using ffmpeg."""
    out_dir.mkdir(parents=True, exist_ok=True)
    probe = probe_media(video_path)
    duration = float(probe.get("duration_sec") or 0.0)
    if duration <= 0.4:
        timestamps = [0.0]
    else:
        count = min(max_frames, max(2, int(duration // 1.5) + 1))
        margin = min(0.25, duration * 0.1)
        span = max(0.1, duration - 2 * margin)
        timestamps = [round(margin + (span * i / max(1, count - 1)), 2) for i in range(count)]

    frames: list[tuple[float, Path]] = []
    for idx, ts in enumerate(timestamps):
        frame_path = out_dir / f"frame_{idx:02d}.jpg"
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{ts:.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(frame_path),
        ]
        subprocess.run(cmd, capture_output=True, timeout=20)
        if frame_path.exists() and frame_path.stat().st_size > 0:
            frames.append((ts, frame_path))

    if not frames:
        fallback_path = out_dir / "frame_00.jpg"
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(video_path), "-frames:v", "1", "-q:v", "2", str(fallback_path)],
            capture_output=True,
            timeout=20,
        )
        if fallback_path.exists() and fallback_path.stat().st_size > 0:
            frames.append((0.0, fallback_path))
    return frames


def extract_audio_wav(media_path: Path, out_wav: Path, max_seconds: int = 180) -> bool:
    """Convert any audio or video audio track into 16kHz mono PCM WAV."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(media_path),
        "-t",
        str(max_seconds),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    subprocess.run(cmd, capture_output=True, timeout=40)
    return out_wav.exists() and out_wav.stat().st_size > 1024


def _ext_from_mime(content_type: str | None, fallback_url: str) -> str:
    mime = (content_type or "").split(";")[0].strip().lower()
    mapping = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "video/mp4": ".mp4",
        "video/webm": ".webm",
        "video/quicktime": ".mov",
        "audio/mpeg": ".mp3",
        "audio/mp3": ".mp3",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
        "audio/ogg": ".ogg",
        "audio/mp4": ".m4a",
    }
    if mime in mapping:
        return mapping[mime]
    suffix = Path(urlparse(fallback_url).path).suffix.lower()
    return suffix if suffix in set(mapping.values()) else ".bin"


def _download_binary(url: str, dest_dir: Path, max_bytes: int) -> tuple[Path, str | None]:
    safe_url = validate_public_url(url)
    headers = {
        "User-Agent": "VeriLens/1.0 (https://localhost:3000; deepfake-verification)",
        "Accept": "image/*,audio/*,video/*,*/*;q=0.8",
    }
    with httpx.Client(follow_redirects=True, timeout=25.0, headers=headers) as client:
        with client.stream("GET", safe_url) as resp:
            if resp.status_code in {401, 403, 429}:
                raise BlockedSourceError(
                    "The target site blocked automated access. Open the post in Chrome and use the VeriLens Extension."
                )
            resp.raise_for_status()
            # Re-verify redirected final URL against SSRF rules
            validate_public_url(str(resp.url))
            ctype = resp.headers.get("content-type")
            ext = _ext_from_mime(ctype, str(resp.url))
            dest_path = dest_dir / f"downloaded{ext}"
            total = 0
            with dest_path.open("wb") as out:
                for chunk in resp.iter_bytes(chunk_size=65536):
                    total += len(chunk)
                    if total > max_bytes:
                        raise MediaIngestionError(f"Remote media exceeds maximum size limit ({max_bytes // (1024*1024)} MB).")
                    out.write(chunk)
    return dest_path, ctype


def _try_ytdlp(url: str, dest_dir: Path, max_bytes: int, max_video_sec: int) -> Path | None:
    out_tpl = str(dest_dir / "yt_media.%(ext)s")
    cmd = [
        "yt-dlp",
        "--no-playlist",
        "--max-filesize",
        f"{max_bytes // (1024 * 1024)}M",
        "--match-filter",
        f"duration <= {max_video_sec}",
        "-f",
        "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720][ext=mp4]/b",
        "--merge-output-format",
        "mp4",
        "-o",
        out_tpl,
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    if proc.returncode != 0:
        return None
    for candidate in dest_dir.glob("yt_media.*"):
        if candidate.is_file() and candidate.stat().st_size > 1024:
            return candidate
    return None


def ingest_url(
    url: str,
    dest_dir: Path,
    *,
    preferred_media_url: str | None = None,
    user_caption: str | None = None,
    max_upload_mb: int = 100,
    max_video_seconds: int = 180,
    settings: Any | None = None,
) -> IngestedInput:
    """Download media and/or extract article/post context from a public URL using multi-tier scraping."""
    from app.core.config import get_settings
    from app.services.scraping.scraper_router import (
        classify_url_platform,
        scrape_reddit_via_agent_reach,
        scrape_with_jina_reader,
        scrape_x_via_agent_reach,
        scrape_youtube_via_agent_reach,
    )

    dest_dir.mkdir(parents=True, exist_ok=True)
    max_bytes = max_upload_mb * 1024 * 1024
    notes: list[str] = []
    safe_page_url = validate_public_url(url)
    active_settings = settings or get_settings()
    platform = classify_url_platform(safe_page_url)

    # 1. If Chrome extension or caller passed a direct media URL alongside page URL
    if preferred_media_url:
        try:
            media_path, ctype = _download_binary(preferred_media_url, dest_dir, max_bytes)
            mtype = detect_media_type(media_path, ctype)
            return IngestedInput(
                media_type=mtype,
                file_path=media_path,
                sha256_hash=compute_sha256_file(media_path),
                extracted_caption=user_caption,
                notes=["Ingested direct media stream supplied by client/extension."],
            )
        except Exception as exc:
            notes.append(f"Direct media download fell back to page inspection: {exc}")

    # 1b. Special handling for Wikipedia article URLs via official REST Summary API
    parsed_page = urlparse(safe_page_url)
    if parsed_page.hostname and parsed_page.hostname.endswith("wikipedia.org") and "/wiki/" in parsed_page.path:
        slug = parsed_page.path.split("/wiki/", 1)[1].split("/")[0]
        if slug:
            rest_url = f"https://{parsed_page.hostname}/api/rest_v1/page/summary/{slug}"
            try:
                with httpx.Client(timeout=12.0, headers={"User-Agent": "VeriLens/1.0 (https://localhost:3000)"}) as wclient:
                    wresp = wclient.get(rest_url)
                    if wresp.status_code == 200:
                        wdata = wresp.json()
                        wtitle = str(wdata.get("title") or slug.replace("_", " "))
                        wextract = str(wdata.get("extract") or "")
                        merged_cap = "\n".join(p for p in [user_caption, wtitle, wextract[:1200]] if p and p.strip())
                        img_obj = wdata.get("originalimage") or wdata.get("thumbnail") or {}
                        img_src = img_obj.get("source")
                        if img_src:
                            try:
                                media_path, m_ctype = _download_binary(img_src, dest_dir, max_bytes)
                                mtype = detect_media_type(media_path, m_ctype)
                                return IngestedInput(
                                    media_type=mtype,
                                    file_path=media_path,
                                    sha256_hash=compute_sha256_file(media_path),
                                    extracted_caption=merged_cap or None,
                                    source_title=wtitle,
                                    notes=notes + ["Fetched Wikipedia summary and lead image via Wikimedia REST API."],
                                    resolved_domain=parsed_page.hostname,
                                    scraping_method="wikimedia_rest_api",
                                )
                            except Exception:
                                pass
                        if merged_cap:
                            return IngestedInput(
                                media_type="text",
                                file_path=None,
                                sha256_hash=compute_sha256_bytes(merged_cap.encode("utf-8")),
                                extracted_caption=merged_cap,
                                source_title=wtitle,
                                notes=notes + ["Fetched Wikipedia article summary via Wikimedia REST API."],
                                resolved_domain=parsed_page.hostname,
                                scraping_method="wikimedia_rest_api",
                            )
            except Exception:
                pass

    # 1c. Platform-native Multi-Tier Cascade via Agent-Reach (X / YouTube / Reddit)
    if platform == "x":
        x_res = scrape_x_via_agent_reach(safe_page_url, active_settings)
        if x_res:
            notes.extend(x_res.notes)
            cap_parts = [p for p in [user_caption, x_res.text] if p and p.strip()]
            merged_cap = "\n\n".join(dict.fromkeys(cap_parts))[:1800] or None
            for m_url in x_res.media_urls:
                try:
                    media_path, m_ctype = _download_binary(m_url, dest_dir, max_bytes)
                    mtype = detect_media_type(media_path, m_ctype)
                    return IngestedInput(
                        media_type=mtype,
                        file_path=media_path,
                        sha256_hash=compute_sha256_file(media_path),
                        extracted_caption=merged_cap,
                        source_title=x_res.title,
                        notes=notes,
                        resolved_domain="x.com",
                        scraping_method=x_res.method_used,
                    )
                except Exception:
                    continue
            if merged_cap:
                return IngestedInput(
                    media_type="text",
                    file_path=None,
                    sha256_hash=compute_sha256_bytes(merged_cap.encode("utf-8")),
                    extracted_caption=merged_cap,
                    source_title=x_res.title,
                    notes=notes,
                    resolved_domain="x.com",
                    scraping_method=x_res.method_used,
                )

    elif platform == "youtube":
        yt_meta = scrape_youtube_via_agent_reach(safe_page_url)
        yt_file = _try_ytdlp(safe_page_url, dest_dir, max_bytes, max_video_seconds)
        cap_parts = [
            p
            for p in [user_caption, yt_meta.title if yt_meta else None, yt_meta.text if yt_meta else None]
            if p and p.strip()
        ]
        merged_cap = "\n".join(dict.fromkeys(cap_parts))[:1800] or None
        tx = yt_meta.transcript if yt_meta else None
        if yt_meta:
            notes.extend(yt_meta.notes)
        if yt_file:
            mtype = detect_media_type(yt_file)
            return IngestedInput(
                media_type=mtype,
                file_path=yt_file,
                sha256_hash=compute_sha256_file(yt_file),
                extracted_caption=merged_cap,
                source_title=yt_meta.title if yt_meta else None,
                notes=notes + ["Downloaded YouTube clip via yt-dlp."],
                resolved_domain="youtube.com",
                scraping_method="agent_reach_youtube",
                extracted_transcript=tx,
            )
        if merged_cap or tx:
            basis = merged_cap or tx or safe_page_url
            return IngestedInput(
                media_type="text",
                file_path=None,
                sha256_hash=compute_sha256_bytes(basis.encode("utf-8")),
                extracted_caption=merged_cap or (tx[:1200] if tx else None),
                source_title=yt_meta.title if yt_meta else "YouTube Video",
                notes=notes + ["Video download skipped/capped; verified extracted YouTube transcript & metadata via Agent-Reach."],
                resolved_domain="youtube.com",
                scraping_method="agent_reach_youtube_captions",
                extracted_transcript=tx,
            )

    elif platform == "reddit":
        red_res = scrape_reddit_via_agent_reach(safe_page_url)
        if red_res:
            notes.extend(red_res.notes)
            cap_parts = [p for p in [user_caption, red_res.title, red_res.text] if p and p.strip()]
            merged_cap = "\n".join(dict.fromkeys(cap_parts))[:1800] or None
            for m_url in red_res.media_urls:
                try:
                    media_path, m_ctype = _download_binary(m_url, dest_dir, max_bytes)
                    mtype = detect_media_type(media_path, m_ctype)
                    return IngestedInput(
                        media_type=mtype,
                        file_path=media_path,
                        sha256_hash=compute_sha256_file(media_path),
                        extracted_caption=merged_cap,
                        source_title=red_res.title,
                        notes=notes,
                        resolved_domain="reddit.com",
                        scraping_method=red_res.method_used,
                    )
                except Exception:
                    continue
            if merged_cap:
                return IngestedInput(
                    media_type="text",
                    file_path=None,
                    sha256_hash=compute_sha256_bytes(merged_cap.encode("utf-8")),
                    extracted_caption=merged_cap,
                    source_title=red_res.title,
                    notes=notes,
                    resolved_domain="reddit.com",
                    scraping_method=red_res.method_used,
                )

    # 2. Fetch page or direct media asset (Tier 1 HTTP -> Tier 2 Jina Reader)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/*,video/*,audio/*,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    with httpx.Client(follow_redirects=True, timeout=20.0, headers=headers) as client:
        try:
            resp = client.get(safe_page_url)
        except httpx.HTTPError as exc:
            if user_caption and user_caption.strip():
                clean_cap = user_caption.strip()
                return IngestedInput(
                    media_type="text",
                    file_path=None,
                    sha256_hash=compute_sha256_bytes(clean_cap.encode("utf-8")),
                    extracted_caption=clean_cap,
                    notes=notes + [f"Could not fetch URL directly ({type(exc).__name__}); verified caption & web sources instead."],
                )
            raise MediaIngestionError(f"Failed to fetch URL: {exc}") from exc

        if resp.status_code in {401, 403, 429}:
            jina_fallback = scrape_with_jina_reader(safe_page_url, timeout=16.0)
            if jina_fallback and jina_fallback.text:
                cap_parts = [p for p in [user_caption, jina_fallback.title, jina_fallback.text] if p and p.strip()]
                merged_cap = "\n".join(dict.fromkeys(cap_parts))[:1800]
                return IngestedInput(
                    media_type="text",
                    file_path=None,
                    sha256_hash=compute_sha256_bytes(merged_cap.encode("utf-8")),
                    extracted_caption=merged_cap,
                    source_title=jina_fallback.title,
                    notes=notes + jina_fallback.notes,
                    resolved_domain=parsed_page.hostname,
                    scraping_method=jina_fallback.method_used,
                )
            if user_caption and user_caption.strip():
                clean_cap = user_caption.strip()
                return IngestedInput(
                    media_type="text",
                    file_path=None,
                    sha256_hash=compute_sha256_bytes(clean_cap.encode("utf-8")),
                    extracted_caption=clean_cap,
                    notes=notes + [
                        f"Target site returned HTTP {resp.status_code}; fell back to caption & web/Wayback verification. Use the Chrome Extension to capture protected page media."
                    ],
                )
            raise BlockedSourceError(
                "Target platform requires login or blocked automated scraping. "
                "Open the post in Chrome and click the VeriLens Extension to verify it directly."
            )
        resp.raise_for_status()
        validate_public_url(str(resp.url))
        hops, final_domain = _collect_redirect_hops(resp)
        for h in hops[:-1]:
            validate_public_url(h["url"])
            if h["domain"] in URL_SHORTENER_DOMAINS:
                notes.append(f"Expanded URL shortener hop: {h['domain']} -> {final_domain or 'destination'}.")
        ctype = (resp.headers.get("content-type") or "").lower()

        if ctype.startswith(("image/", "audio/", "video/")):
            if len(resp.content) > max_bytes:
                raise MediaIngestionError("Remote media file exceeds configured upload cap.")
            ext = _ext_from_mime(ctype, str(resp.url))
            media_path = dest_dir / f"downloaded{ext}"
            media_path.write_bytes(resp.content)
            mtype = detect_media_type(media_path, ctype)
            return IngestedInput(
                media_type=mtype,
                file_path=media_path,
                sha256_hash=compute_sha256_file(media_path),
                extracted_caption=user_caption,
                notes=notes,
                redirect_hops=hops,
                resolved_domain=final_domain,
            )

        # HTML page: parse title, OpenGraph media, and body excerpt
        html = resp.text
        soup = BeautifulSoup(html, "html.parser")
        title = (
            (soup.find("meta", property="og:title") or {}).get("content")
            or (soup.title.string.strip() if soup.title and soup.title.string else None)
        )
        og_desc = (soup.find("meta", property="og:description") or {}).get("content")
        extracted_text = trafilatura.extract(html, include_comments=False, include_tables=False) or ""
        scraping_method = "trafilatura_http"
        if len(extracted_text.strip()) < 140:
            jina_page = scrape_with_jina_reader(str(resp.url), timeout=14.0)
            if jina_page and jina_page.text and len(jina_page.text) > len(extracted_text):
                extracted_text = jina_page.text
                title = title or jina_page.title
                scraping_method = jina_page.method_used
                notes.extend(jina_page.notes)

        caption_parts = [p for p in [user_caption, title, og_desc, extracted_text[:900]] if p]
        merged_caption = "\n".join(dict.fromkeys(p.strip() for p in caption_parts if p.strip()))[:1800]

        # Try yt-dlp for public video hosts (YouTube, Vimeo, etc.)
        parsed_host = (urlparse(str(resp.url)).hostname or "").lower()
        if any(h in parsed_host for h in ("youtube.com", "youtu.be", "vimeo.com", "dailymotion.com", "reddit.com")):
            yt_file = _try_ytdlp(str(resp.url), dest_dir, max_bytes, max_video_seconds)
            if yt_file:
                mtype = detect_media_type(yt_file)
                return IngestedInput(
                    media_type=mtype,
                    file_path=yt_file,
                    sha256_hash=compute_sha256_file(yt_file),
                    extracted_caption=merged_caption or None,
                    source_title=title,
                    notes=notes + ["Downloaded public video clip via yt-dlp."],
                    redirect_hops=hops,
                    resolved_domain=final_domain,
                )

        # Otherwise look for og:video or og:image
        og_media = (
            (soup.find("meta", property="og:video:secure_url") or {}).get("content")
            or (soup.find("meta", property="og:video") or {}).get("content")
            or (soup.find("meta", property="og:image:secure_url") or {}).get("content")
            or (soup.find("meta", property="og:image") or {}).get("content")
        )
        if og_media:
            resolved_media = urljoin(str(resp.url), og_media)
            try:
                media_path, m_ctype = _download_binary(resolved_media, dest_dir, max_bytes)
                mtype = detect_media_type(media_path, m_ctype)
                return IngestedInput(
                    media_type=mtype,
                    file_path=media_path,
                    sha256_hash=compute_sha256_file(media_path),
                    extracted_caption=merged_caption or None,
                    source_title=title,
                    notes=notes + [f"Extracted lead page media from {parsed_host}."],
                    redirect_hops=hops,
                    resolved_domain=final_domain,
                )
            except Exception as exc:
                notes.append(f"Could not download page lead media: {exc}")

        if merged_caption:
            return IngestedInput(
                media_type="text",
                file_path=None,
                sha256_hash=compute_sha256_bytes(merged_caption.encode("utf-8")),
                extracted_caption=merged_caption,
                source_title=title,
                notes=notes + ["No downloadable media found on page; running text & claim fact-check analysis."],
                redirect_hops=hops,
                resolved_domain=final_domain,
                scraping_method=scraping_method,
            )

    raise MediaIngestionError("No analyzable media or text claim could be extracted from that URL.")
