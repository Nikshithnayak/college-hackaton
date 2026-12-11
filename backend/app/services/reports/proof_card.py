"""Server-side PNG Proof Card renderer for social sharing."""

from __future__ import annotations

import textwrap
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps


VERDICT_COLORS: dict[str, tuple[int, int, int]] = {
    "Verified Authentic": (34, 197, 94),
    "Synthetic / Deepfake": (239, 68, 68),
    "Out-of-Context / Cheapfake": (245, 158, 11),
    "Compound Misinformation": (220, 38, 38),
    "Unverified / Inconclusive": (100, 116, 139),
}


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def generate_proof_card_png(report: dict[str, Any], preview_path: Path | None = None) -> bytes:
    """Render a 1200x630 shareable PNG Proof Card summarizing verdict, scores, and receipts."""
    width, height = 1200, 630
    bg_color = (11, 17, 32)
    panel_color = (19, 28, 49)
    verdict = report["verdict"]
    label = str(verdict["verdict_label"])
    accent = VERDICT_COLORS.get(label, (59, 130, 246))

    canvas = Image.new("RGB", (width, height), bg_color)
    draw = ImageDraw.Draw(canvas)

    # Top accent bar & card frame
    draw.rectangle([0, 0, width, 10], fill=accent)
    draw.rounded_rectangle([36, 36, width - 36, height - 36], radius=20, fill=panel_color, outline=(51, 65, 85), width=2)

    font_brand = _load_font(24, bold=True)
    font_pill = _load_font(26, bold=True)
    font_metric = _load_font(22, bold=True)
    font_body = _load_font(20, bold=False)
    font_small = _load_font(16, bold=False)

    # Brand & Verdict Pill
    draw.text((70, 64), "VeriLens  |  Multimodal Evidence Proof Card", fill=(148, 163, 184), font=font_brand)
    pill_box = [70, 114, 560, 168]
    draw.rounded_rectangle(pill_box, radius=12, fill=accent)
    draw.text((88, 126), label.upper(), fill=(255, 255, 255), font=font_pill)

    # 2-Axis Score Chips
    m_score = verdict.get("media_authenticity_score")
    c_score = verdict.get("claim_veracity_score")
    m_txt = f"{m_score:.0f}/100" if m_score is not None else "N/A"
    c_txt = f"{c_score:.0f}/100" if c_score is not None else "N/A"

    draw.rounded_rectangle([70, 190, 380, 260], radius=12, fill=(15, 23, 42), outline=(51, 65, 85), width=1)
    draw.text((86, 200), "MEDIA MANIPULATION", fill=(148, 163, 184), font=font_small)
    draw.text((86, 224), m_txt, fill=(248, 250, 252), font=font_metric)

    draw.rounded_rectangle([400, 190, 730, 260], radius=12, fill=(15, 23, 42), outline=(51, 65, 85), width=1)
    draw.text((416, 200), "CLAIM MISLEADING RISK", fill=(148, 163, 184), font=font_small)
    draw.text((416, 224), c_txt, fill=(248, 250, 252), font=font_metric)

    # Summary text
    has_thumb = preview_path is not None and preview_path.exists()
    max_chars = 60 if has_thumb else 92
    summary_lines = textwrap.wrap(str(verdict.get("plain_english_summary") or ""), width=max_chars)[:3]
    y_cursor = 286
    for line in summary_lines:
        draw.text((70, y_cursor), line, fill=(226, 232, 240), font=font_body)
        y_cursor += 29

    # Top Evidence Receipts
    y_cursor = max(y_cursor + 16, 392)
    draw.text((70, y_cursor), "KEY EVIDENCE RECEIPTS", fill=(148, 163, 184), font=font_small)
    y_cursor += 26
    for receipt in (report.get("receipts") or [])[:3]:
        line = f"[{receipt.get('id')}] {receipt.get('title')} ({receipt.get('metric_value') or receipt.get('severity')})"
        wrapped = textwrap.shorten(line, width=64 if has_thumb else 96, placeholder="...")
        draw.text((74, y_cursor), f"•  {wrapped}", fill=(203, 213, 225), font=font_small)
        y_cursor += 26

    # Optional preview thumbnail on right
    if has_thumb and preview_path is not None:
        try:
            with Image.open(preview_path) as thumb_raw:
                thumb = ImageOps.fit(thumb_raw.convert("RGB"), (360, 360), method=Image.Resampling.LANCZOS)
                draw.rounded_rectangle([766, 110, 1134, 478], radius=14, fill=(15, 23, 42), outline=accent, width=3)
                canvas.paste(thumb, (770, 114))
        except Exception:
            pass

    # Footer
    sha_prefix = str(report.get("sha256_hash") or "")[:16]
    report_url = str(report.get("report_url") or "")
    draw.line([(70, 536), (width - 70, 536)], fill=(51, 65, 85), width=1)
    draw.text((70, 550), f"SHA-256: {sha_prefix}...   |   Verify full receipts: {report_url}", fill=(148, 163, 184), font=font_small)

    buf = BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()
