"""Formal Casefile PDF Dossier renderer using fpdf2."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any

from fpdf import FPDF


def _latin(text: Any) -> str:
    if text is None:
        return ""
    s = str(text)
    replacements = {
        "\u2014": "-",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u00b7": "|",
        "\u00d7": "x",
        "\u2192": "->",
        "\u2264": "<=",
        "\u2265": ">=",
        "\u2026": "...",
    }
    for k, v in replacements.items():
        s = s.replace(k, v)
    return s.encode("latin-1", "replace").decode("latin-1")


class _CasefilePDF(FPDF):
    def header(self) -> None:
        self.set_x(self.l_margin)
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(107, 102, 92)
        self.cell(self.epw, 6, "CASEFILE // VERILENS EVIDENCE DOSSIER", new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(218, 211, 198)
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(3)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_x(self.l_margin)
        self.set_font("Courier", "", 8)
        self.set_text_color(107, 102, 92)
        self.cell(
            self.epw,
            8,
            f"Casefile Reproducible Audit | Page {self.page_no()}",
            align="R",
            new_x="LMARGIN",
            new_y="NEXT",
        )

    def write_block(self, h: float, text: str) -> None:
        clean = _latin(text)
        if not clean:
            return
        self.set_x(self.l_margin)
        self.multi_cell(
            self.epw,
            h,
            clean,
            new_x="LMARGIN",
            new_y="NEXT",
            wrapmode="CHAR",
        )


def _stamp_rgb(tone: str) -> tuple[int, int, int]:
    return {
        "red": (166, 38, 28),
        "amb": (168, 92, 16),
        "grn": (30, 106, 67),
        "gry": (82, 82, 90),
    }.get(tone, (107, 102, 92))


def generate_casefile_pdf(
    report: dict[str, Any],
    *,
    preview_path: Path | None = None,
    ela_path: Path | None = None,
) -> bytes:
    """Render an archival forensic PDF dossier from a saved AnalysisReport dict."""
    pdf = _CasefilePDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    verdict = report.get("verdict") or {}
    stamp = _latin(verdict.get("verdict_stamp") or verdict.get("verdict_label") or "INSUFFICIENT EVIDENCE")
    tone = str(verdict.get("stamp_tone") or "amb")
    r, g, b = _stamp_rgb(tone)

    # Case metadata block
    is_deepfake_only = report.get("analysis_mode") == "deepfake"
    mode_lbl = "Multimodal Deepfake Track" if is_deepfake_only else "Misinformation & Evidence Track"
    pdf.set_font("Courier", "B", 10)
    pdf.set_text_color(26, 25, 22)
    pdf.write_block(
        6,
        f"CASE #{str(report.get('id', ''))[:12]}   |   {report.get('media_meta_summary') or report.get('media_type', '').upper()}   |   {mode_lbl}",
    )

    pdf.set_font("Courier", "", 8)
    pdf.set_text_color(107, 102, 92)
    pdf.write_block(5, f"Created (UTC): {report.get('created_at', '')}   |   Source: {report.get('source_type', '')}")
    pdf.write_block(5, f"Media SHA-256: {report.get('sha256_hash', '')}")

    ledger = report.get("ledger_proof") or {}
    if ledger:
        pdf.write_block(
            5,
            f"Ledger Seq #{ledger.get('seq')} | Entry Hash: {ledger.get('entry_hash')} | Prev: {str(ledger.get('prev_hash', ''))[:24]}...",
        )
    if report.get("input_url"):
        pdf.write_block(5, f"Source URL: {report['input_url']}")
    if report.get("input_caption"):
        pdf.ln(1)
        pdf.set_font("Helvetica", "I", 10)
        pdf.set_text_color(40, 38, 34)
        pdf.write_block(5, f'Submitted Claim / Caption: "{str(report["input_caption"])[:420]}"')
    pdf.ln(3)

    # Verdict Stamp Box
    pdf.set_fill_color(244, 240, 232)
    pdf.set_draw_color(r, g, b)
    pdf.set_line_width(0.6)
    y_start = pdf.get_y()
    pdf.rect(10, y_start, 190, 28, style="DF")
    pdf.set_xy(14, y_start + 3)
    pdf.set_font("Courier", "B", 12)
    pdf.set_text_color(r, g, b)
    pdf.cell(182, 7, _latin(f"VERDICT: {stamp}  ({verdict.get('verdict_label', '')})"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(14)
    pdf.set_font("Courier", "", 9)
    pdf.set_text_color(26, 25, 22)
    suff = float(verdict.get("evidence_sufficiency", verdict.get("confidence", 0)) or 0)
    agr = float(verdict.get("signal_agreement", 0) or 0)
    prov_i = float(verdict.get("provenance_integrity", 0) or 0)
    med_s = verdict.get("media_authenticity_score")
    clm_s = verdict.get("claim_veracity_score")
    score_line = f"Sufficiency: {suff:.0f}%   Agreement: {agr:.0f}%   Provenance: {prov_i:.0f}%"
    if med_s is not None:
        score_line += f"   |   Media Synthetic Risk: {float(med_s):.0f}%"
    if clm_s is not None:
        score_line += f"   |   Claim Misleading: {float(clm_s):.0f}%"
    pdf.cell(182, 6, _latin(score_line), new_x="LMARGIN", new_y="NEXT")

    pdf.set_xy(pdf.l_margin, y_start + 31)
    pdf.set_line_width(0.2)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(26, 25, 22)
    pdf.write_block(5.5, str(verdict.get("plain_english_summary") or ""))
    pdf.ln(3)

    # Signal Disagreement Matrix
    matrix = verdict.get("signal_matrix") or []
    if matrix:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Courier", "B", 10)
        pdf.set_text_color(26, 25, 22)
        pdf.cell(pdf.epw, 6, "SIGNAL DISAGREEMENT MATRIX", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Courier", "B", 8)
        pdf.set_fill_color(241, 236, 227)
        pdf.cell(95, 6, "Signal", border=1, fill=True)
        pdf.cell(35, 6, "Score (0-1)", border=1, fill=True, align="R")
        pdf.cell(60, 6, "Reading", border=1, fill=True, align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Courier", "", 8.5)
        for row in matrix:
            pdf.set_x(pdf.l_margin)
            pdf.cell(95, 6, _latin(row.get("name", "")), border=1)
            pdf.cell(35, 6, f"{float(row.get('score', 0)):.2f}", border=1, align="R")
            pdf.cell(60, 6, _latin(str(row.get("reading", "")).upper()), border=1, align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    # Provenance Chain
    chain = verdict.get("provenance_chain") or []
    if chain:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Courier", "B", 10)
        pdf.cell(pdf.epw, 6, "4-STAGE PROVENANCE CHAIN", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Courier", "", 8.5)
        chain_str = "  ->  ".join(f"{c.get('stage')}: {c.get('detail')} [{str(c.get('status')).upper()}]" for c in chain)
        pdf.write_block(5.5, chain_str)
        if verdict.get("provenance_note"):
            pdf.set_text_color(107, 102, 92)
            pdf.write_block(5, str(verdict["provenance_note"]))
        pdf.set_text_color(26, 25, 22)
        pdf.ln(2)

    # Near Duplicates & Redirect Hops
    dups = report.get("near_duplicates") or []
    if dups:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Courier", "B", 10)
        pdf.cell(pdf.epw, 6, "PERCEPTUAL NEAR-DUPLICATE MATCHES (DHASH)", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Courier", "", 8.5)
        for d in dups[:3]:
            pdf.write_block(
                5,
                f"* Case #{d.get('report_id')} | Hamming Dist: {d.get('hamming_distance')}/64 | Verdict: {d.get('verdict_stamp')}",
            )
        pdf.ln(2)

    hops = report.get("redirect_hops") or []
    if len(hops) > 1:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Courier", "B", 10)
        pdf.cell(pdf.epw, 6, "URL REDIRECT CHAIN", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Courier", "", 8)
        for idx, h in enumerate(hops, start=1):
            pdf.write_block(4.5, f"{idx}. [{h.get('status_code')}] {h.get('domain')} -> {h.get('url')}")
        pdf.ln(2)

    # Counterfactuals
    cfs = verdict.get("counterfactuals") or []
    if cfs:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Courier", "B", 10)
        pdf.cell(pdf.epw, 6, "WHAT WOULD CHANGE THIS VERDICT (COUNTERFACTUALS)", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9.5)
        for item in cfs[:5]:
            pdf.write_block(5, f"- {item}")
        pdf.ln(3)

    # Visual Evidence Embeds if present
    valid_imgs = [p for p in [preview_path, ela_path] if p and p.exists()]
    if valid_imgs:
        from PIL import Image as PILImage

        if pdf.get_y() > 180:
            pdf.add_page()
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Courier", "B", 10)
        pdf.cell(pdf.epw, 6, "VISUAL FORENSIC EXHIBITS (ORIGINAL VS. ERROR LEVEL ANALYSIS)", new_x="LMARGIN", new_y="NEXT")
        y_img = pdf.get_y() + 2
        max_h_mm = 65.0
        col_w_mm = 88.0 if len(valid_imgs) == 2 else 95.0
        tallest = 0.0
        for idx, img_p in enumerate(valid_imgs[:2]):
            try:
                with PILImage.open(img_p) as pim:
                    aspect = pim.width / max(1, pim.height)
            except Exception:
                aspect = 1.33
            draw_w = min(col_w_mm, max_h_mm * aspect)
            draw_h = draw_w / max(0.1, aspect)
            tallest = max(tallest, draw_h)
            x_pos = 10.0 + idx * 98.0
            pdf.image(str(img_p), x=x_pos, y=y_img, w=draw_w, h=draw_h)
        pdf.set_xy(pdf.l_margin, y_img + tallest + 4.0)

    # Gemini 2.5 Visual Deepfake Cues + Forensic Receipts / Sources
    vis = report.get("visual") or {}
    gem_cues = vis.get("gemini_visual_artifacts") or []
    if gem_cues:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Courier", "B", 10)
        pdf.cell(pdf.epw, 6, "GEMINI 2.5 VISUAL REASONS", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9.2)
        for cue in gem_cues[:5]:
            pdf.write_block(4.8, f"* {cue}")
        pdf.ln(2)

    receipts = report.get("receipts") or []
    if receipts:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Courier", "B", 10)
        pdf.cell(
            pdf.epw,
            6,
            "AI & DEEPFAKE DETECTION BREAKDOWN" if is_deepfake_only else "AUDIT EVIDENCE RECEIPTS",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        for rec in receipts[:12]:
            metric = f" [{rec.get('metric_value')}]" if rec.get("metric_value") else ""
            pdf.set_font("Courier", "B", 8.5)
            pdf.write_block(4.8, f"[{rec.get('id')}] {rec.get('title')}{metric}")
            pdf.set_font("Helvetica", "", 8.8)
            pdf.set_text_color(70, 66, 60)
            if rec.get("explanation"):
                pdf.write_block(4.6, str(rec.get("explanation")))
            if rec.get("source_url"):
                pdf.set_font("Courier", "", 7.5)
                pdf.write_block(4.2, f"Source: {rec['source_url']}")
            pdf.set_text_color(26, 25, 22)
            pdf.ln(1)

    sources = (report.get("claims") or {}).get("sources") or []
    if sources:
        pdf.ln(2)
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Courier", "B", 10)
        pdf.cell(pdf.epw, 6, "CITED EXTERNAL FACT-CHECK & NEWS SOURCES", new_x="LMARGIN", new_y="NEXT")
        for src in sources[:8]:
            pub = src.get("publisher") or src.get("source_kind") or "Source"
            rating = f" ({src['rating']})" if src.get("rating") else ""
            pdf.set_font("Helvetica", "", 8.8)
            pdf.write_block(4.6, f"* {pub}{rating}: {src.get('title', '')}")
            pdf.set_font("Courier", "", 7.5)
            pdf.set_text_color(107, 102, 92)
            pdf.write_block(4.2, str(src.get("url") or ""))
            pdf.set_text_color(26, 25, 22)

    buf = BytesIO()
    pdf.output(buf)
    return buf.getvalue()
