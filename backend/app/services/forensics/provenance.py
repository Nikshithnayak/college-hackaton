"""Cryptographic Content Credentials (C2PA) and container/EXIF metadata inspection."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import c2pa
from PIL import ExifTags, Image

from app.schemas.analysis import EvidenceReceipt, ProvenanceInfo


AI_GENERATOR_HINTS = (
    "firefly",
    "midjourney",
    "dall-e",
    "dalle",
    "stable diffusion",
    "comfyui",
    "automatic1111",
    "sora",
    "runway",
    "kling",
    "elevenlabs",
    "heygen",
    "synthesia",
    "veo",
    "imagen",
    "flux",
)


def _extract_c2pa(file_path: Path) -> dict[str, Any]:
    """Read embedded C2PA manifest store using c2pa-python."""
    try:
        with c2pa.Reader(str(file_path)) as reader:
            raw_json = reader.json()
    except Exception as exc:
        msg = str(exc)
        if "ManifestNotFound" in msg or "No claim" in msg or "not found" in msg.lower():
            return {"present": False, "status": "absent"}
        if "not supported" in msg.lower() or "unsupported" in msg.lower():
            return {"present": False, "status": "absent"}
        return {"present": False, "status": "error", "error": msg}

    if not raw_json:
        return {"present": False, "status": "absent"}

    try:
        store = json.loads(raw_json)
    except json.JSONDecodeError:
        return {"present": False, "status": "error", "error": "Malformed C2PA manifest JSON"}

    active_id = store.get("active_manifest")
    manifests = store.get("manifests", {}) or {}
    active = manifests.get(active_id) or (next(iter(manifests.values()), None))
    if not active:
        return {"present": False, "status": "absent"}

    claim_generator = active.get("claim_generator") or active.get("claim_generator_info", [{}])[0].get("name")
    assertions = active.get("assertions", []) or []
    actions: list[str] = []
    ai_asserted = False

    serialized = json.dumps(active).lower()
    if "trainedalgorithmicmedia" in serialized or "compositewithtrainedalgorithmicmedia" in serialized:
        ai_asserted = True

    for assertion in assertions:
        label = str(assertion.get("label", ""))
        if "actions" in label:
            data = assertion.get("data", {}) or {}
            for act in data.get("actions", []) or []:
                action_name = act.get("action") or label
                src_type = str(act.get("digitalSourceType", ""))
                if "trainedalgorithmic" in src_type.lower():
                    ai_asserted = True
                actions.append(str(action_name))

    validation_status = store.get("validation_status", []) or []
    has_validation_error = any("error" in str(v.get("code", "")).lower() for v in validation_status)

    if ai_asserted:
        status = "ai_asserted"
    elif has_validation_error:
        status = "present_unverified"
    elif "c2pa.created" in " ".join(actions).lower() or "digitalcapture" in serialized:
        status = "valid_camera"
    else:
        status = "present_unverified"

    return {
        "present": True,
        "status": status,
        "claim_generator": str(claim_generator) if claim_generator else None,
        "ai_asserted": ai_asserted,
        "actions": list(dict.fromkeys(actions))[:10],
    }


def _extract_exif_and_tags(file_path: Path, media_type: str, ffprobe_meta: dict[str, Any] | None) -> tuple[dict[str, str], list[str]]:
    summary: dict[str, str] = {}
    flags: list[str] = []

    if media_type == "image":
        try:
            with Image.open(file_path) as img:
                exif = img.getexif()
                if exif:
                    for tag_id, value in exif.items():
                        tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                        if tag_name in {"Make", "Model", "Software", "DateTime", "DateTimeOriginal", "Artist"}:
                            summary[tag_name] = str(value)[:120]
                for key, val in (img.info or {}).items():
                    if isinstance(val, (str, int, float)) and key.lower() in {"software", "parameters", "prompt", "comment"}:
                        summary[f"meta:{key}"] = str(val)[:140]
        except Exception:
            pass

        if not summary:
            flags.append("EXIF camera metadata is stripped or absent (common on social re-uploads and AI exports).")

    if ffprobe_meta:
        tags = ffprobe_meta.get("tags") or {}
        for k in ("encoder", "creation_time", "comment", "handler_name", "major_brand"):
            if k in tags and tags[k]:
                summary[k] = str(tags[k])[:120]
        if ffprobe_meta.get("format_name"):
            summary["container"] = str(ffprobe_meta["format_name"])
        if ffprobe_meta.get("duration_sec"):
            summary["duration_sec"] = str(ffprobe_meta["duration_sec"])

    combined_text = " ".join(f"{k} {v}" for k, v in summary.items()).lower()
    for hint in AI_GENERATOR_HINTS:
        if hint in combined_text:
            flags.append(f"Metadata explicitly mentions AI/synthesis tool signature: '{hint}'.")
            break
    if "lavf" in combined_text:
        flags.append("Container encoder signature indicates FFmpeg/Lavf transcoding or re-muxing.")

    return summary, flags


def inspect_provenance(
    file_path: Path,
    media_type: str,
    ffprobe_meta: dict[str, Any] | None = None,
) -> tuple[ProvenanceInfo, list[EvidenceReceipt]]:
    """Inspect cryptographic C2PA credentials and file metadata, returning ProvenanceInfo and receipts."""
    c2pa_data = _extract_c2pa(file_path)
    exif_summary, metadata_flags = _extract_exif_and_tags(file_path, media_type, ffprobe_meta)

    info = ProvenanceInfo(
        c2pa_present=bool(c2pa_data.get("present")),
        c2pa_status=c2pa_data.get("status", "absent"),
        claim_generator=c2pa_data.get("claim_generator"),
        ai_generated_asserted=bool(c2pa_data.get("ai_asserted")),
        actions=c2pa_data.get("actions", []),
        metadata_flags=metadata_flags,
        exif_summary=exif_summary,
    )

    receipts: list[EvidenceReceipt] = []
    if info.c2pa_present and info.ai_generated_asserted:
        receipts.append(
            EvidenceReceipt(
                id="R-C2PA",
                modality="provenance",
                severity="critical",
                title="C2PA Content Credentials Flag AI Generation",
                explanation=(
                    f"Embedded C2PA manifest (generator: {info.claim_generator or 'Unknown'}) "
                    "explicitly asserts trained algorithmic / AI-generated media."
                ),
                metric_value="AI Asserted",
            )
        )
    elif info.c2pa_present and info.c2pa_status == "valid_camera":
        receipts.append(
            EvidenceReceipt(
                id="R-C2PA",
                modality="provenance",
                severity="info",
                title="Verified C2PA Origin Credentials Present",
                explanation=(
                    f"Cryptographic Content Credentials signed by {info.claim_generator or 'origin device'} "
                    "confirm capture provenance."
                ),
                metric_value="Signed Origin",
            )
        )
    else:
        receipts.append(
            EvidenceReceipt(
                id="R-C2PA",
                modality="provenance",
                severity="info",
                title="No C2PA Content Credentials Embedded",
                explanation=(
                    "File carries no verifiable C2PA manifest. Social media platforms routinely strip credentials, "
                    "so pixel, audio, and fact-check checks are required."
                ),
                metric_value="Absent",
            )
        )

    if any("AI/synthesis tool signature" in flag for flag in metadata_flags):
        receipts.append(
            EvidenceReceipt(
                id="R-META",
                modality="provenance",
                severity="critical",
                title="AI Software Signature in File Metadata",
                explanation="; ".join(metadata_flags),
                metric_value="AI Tag Found",
            )
        )
    elif metadata_flags:
        receipts.append(
            EvidenceReceipt(
                id="R-META",
                modality="provenance",
                severity="info",
                title="File Metadata Observations",
                explanation="; ".join(metadata_flags),
                metric_value="Metadata Checked",
            )
        )

    return info, receipts


def check_creation_vs_claim_date(
    provenance: ProvenanceInfo,
    caption: str | None,
) -> tuple[EvidenceReceipt | None, float]:
    """Compare EXIF/container creation year against years or recency keywords in the user's caption."""
    if not caption or not caption.strip():
        return None, 0.0

    file_years: list[int] = []
    for key in ("DateTimeOriginal", "DateTime", "creation_time"):
        raw_val = provenance.exif_summary.get(key)
        if raw_val:
            for match in re.findall(r"\b(19\d{2}|20\d{2})\b", str(raw_val)):
                yr = int(match)
                if 1990 <= yr <= datetime.now().year + 1:
                    file_years.append(yr)
    if not file_years:
        return None, 0.0

    oldest_file_year = min(file_years)
    cap_lower = caption.lower()
    claimed_years = [
        int(y) for y in re.findall(r"\b(19\d{2}|20\d{2})\b", cap_lower)
        if 1990 <= int(y) <= datetime.now().year + 1
    ]
    if any(w in cap_lower for w in ("today", "yesterday", "breaking", "just now", "right now", "this morning", "tonight")):
        claimed_years.append(datetime.now().year)

    if not claimed_years:
        return None, 0.0

    target_claim_year = max(claimed_years)
    if oldest_file_year <= target_claim_year - 2:
        receipt = EvidenceReceipt(
            id="R-DATE",
            modality="provenance",
            severity="critical",
            title="File Creation Date Pre-Dates Claimed Event",
            explanation=(
                f"Embedded metadata indicates this file was originally created/encoded in {oldest_file_year}, "
                f"contradicting the claim's {target_claim_year} timeframe."
            ),
            metric_value=f"{oldest_file_year} vs {target_claim_year}",
        )
        return receipt, 78.0

    return None, 0.0
