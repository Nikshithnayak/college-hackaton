"""YARA pattern scanner for phishing lures, deepfake crypto scams, and obfuscated scripts."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from app.schemas.cyber import YaraMatch

logger = logging.getLogger(__name__)

_RULES_PATH = Path(__file__).resolve().parent / "rules" / "phishing_lures.yar"
_YARA_LOCK = threading.Lock()
_COMPILED_RULES = None


def _get_yara_rules():
    global _COMPILED_RULES
    if _COMPILED_RULES is not None:
        return _COMPILED_RULES
    with _YARA_LOCK:
        if _COMPILED_RULES is None:
            import yara

            _COMPILED_RULES = yara.compile(filepath=str(_RULES_PATH))
    return _COMPILED_RULES


def scan_text_with_yara(text: str) -> list[YaraMatch]:
    """Scan unstructured text, emails, OCR/QR transcripts, or HTML snippets against curated YARA rules."""
    if not text or not text.strip():
        return []
    try:
        rules = _get_yara_rules()
        matches = rules.match(data=text[:200000].encode("utf-8", errors="ignore"))
    except Exception as exc:
        logger.warning("YARA scan error: %s", exc)
        return []

    out: list[YaraMatch] = []
    for m in matches:
        meta = dict(getattr(m, "meta", {}) or {})
        sev = str(meta.get("severity") or "medium").lower()
        if sev not in {"high", "medium", "low"}:
            sev = "medium"
        matched_snippets: list[str] = []
        for s_match in getattr(m, "strings", []) or []:
            instances = getattr(s_match, "instances", None) or []
            for inst in instances[:3]:
                raw = getattr(inst, "matched_data", b"")
                if isinstance(raw, (bytes, bytearray)):
                    txt = raw.decode("utf-8", errors="ignore").strip()
                    if txt and txt not in matched_snippets:
                        matched_snippets.append(txt[:80])
        out.append(
            YaraMatch(
                rule_name=str(m.rule),
                severity=sev,  # type: ignore[arg-type]
                tags=list(getattr(m, "tags", []) or ([str(meta.get("category"))] if meta.get("category") else [])),
                description=str(meta.get("description") or f"Matched YARA rule {m.rule}"),
                matched_strings=matched_snippets[:6],
            )
        )
    return out
