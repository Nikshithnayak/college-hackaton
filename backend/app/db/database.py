"""SQLite persistence layer for Casefile reports, jobs, radar items, perceptual fingerprints, FTS5 search, and hash-chained ledger."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse


GENESIS_HASH = "GENESIS_" + ("0" * 56)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def _compute_ledger_hash(
    seq: int,
    prev_hash: str,
    report_id: str,
    media_sha256: str,
    verdict_stamp: str,
    created_at: str,
) -> str:
    payload = f"{seq}|{prev_hash}|{report_id}|{media_sha256}|{verdict_stamp}|{created_at}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _extract_domain(url: str | None) -> str:
    if not url:
        return ""
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def _build_fts_query(raw_query: str) -> str | None:
    tokens = re.findall(r"[A-Za-z0-9]{2,}", raw_query)
    if not tokens:
        return None
    # Prefix-match sanitized alphanumeric tokens safely for FTS5
    return " OR ".join(f'"{tok}"*' for tok in tokens[:8])


class Database:
    """Thread-safe SQLite repository with WAL mode, FTS5 search, perceptual dHash index, and tamper-evident ledger."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS reports (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    input_caption TEXT,
                    input_url TEXT,
                    media_type TEXT NOT NULL,
                    verdict_label TEXT NOT NULL,
                    media_authenticity_score REAL,
                    claim_veracity_score REAL,
                    confidence REAL NOT NULL,
                    sha256_hash TEXT NOT NULL,
                    thumbnail_url TEXT,
                    result_json TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_reports_created_at
                    ON reports(created_at DESC);

                CREATE TABLE IF NOT EXISTS report_jobs (
                    job_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_step TEXT NOT NULL,
                    progress_pct INTEGER NOT NULL,
                    report_id TEXT,
                    error_message TEXT
                );

                CREATE TABLE IF NOT EXISTS radar_items (
                    id TEXT PRIMARY KEY,
                    external_url TEXT UNIQUE NOT NULL,
                    publisher TEXT NOT NULL,
                    source_kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    claim_text TEXT NOT NULL,
                    rating_raw TEXT,
                    threat_category TEXT NOT NULL,
                    thumbnail_url TEXT,
                    published_at TEXT,
                    fetched_at TEXT NOT NULL,
                    linked_report_id TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_radar_fetched_at
                    ON radar_items(fetched_at DESC);

                CREATE TABLE IF NOT EXISTS media_fingerprints (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_id TEXT NOT NULL,
                    frame_index INTEGER NOT NULL DEFAULT 0,
                    dhash_hex TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_fp_report
                    ON media_fingerprints(report_id);

                CREATE TABLE IF NOT EXISTS ledger_entries (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_id TEXT UNIQUE NOT NULL,
                    media_sha256 TEXT NOT NULL,
                    verdict_stamp TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_ledger_report
                    ON ledger_entries(report_id);

                CREATE VIRTUAL TABLE IF NOT EXISTS reports_fts USING fts5(
                    report_id UNINDEXED,
                    caption,
                    ocr_text,
                    transcript,
                    verdict_stamp,
                    source_url,
                    source_domain
                );

                CREATE TABLE IF NOT EXISTS investigations (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    query_name TEXT NOT NULL,
                    context_hint TEXT,
                    entity_qid TEXT NOT NULL,
                    entity_label TEXT NOT NULL,
                    sweep_depth TEXT NOT NULL,
                    final_verdict TEXT NOT NULL,
                    flagged_creators_count INTEGER NOT NULL,
                    entity_verified_items INTEGER NOT NULL,
                    result_json TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_inv_created_at
                    ON investigations(created_at DESC);

                CREATE TABLE IF NOT EXISTS ioc_cache (
                    cache_key TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS cyber_hunts (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    target_input TEXT NOT NULL,
                    input_kind TEXT NOT NULL,
                    risk_score REAL NOT NULL,
                    verdict_label TEXT NOT NULL,
                    ioc_count INTEGER NOT NULL,
                    result_json TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_hunts_created_at
                    ON cyber_hunts(created_at DESC);

                CREATE TABLE IF NOT EXISTS watchlists (
                    id TEXT PRIMARY KEY,
                    watch_type TEXT NOT NULL,
                    target_query TEXT NOT NULL,
                    entity_qid TEXT,
                    interval_minutes INTEGER NOT NULL DEFAULT 60,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    last_run_at TEXT,
                    next_run_at TEXT,
                    last_snapshot_json TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS threat_alerts (
                    id TEXT PRIMARY KEY,
                    watchlist_id TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    evidence_url TEXT,
                    acknowledged INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_alerts_created_at
                    ON threat_alerts(created_at DESC);

                CREATE TABLE IF NOT EXISTS openphish_urls (
                    url TEXT PRIMARY KEY,
                    synced_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS cisa_kev_cves (
                    cve_id TEXT PRIMARY KEY,
                    vendor TEXT,
                    product TEXT,
                    vulnerability_name TEXT,
                    date_added TEXT,
                    due_date TEXT,
                    known_ransomware TEXT,
                    synced_at TEXT NOT NULL
                );
                """
            )
            self._backfill_upgrades_in_tx(conn)

    def _sync_fts_row(self, conn: sqlite3.Connection, report_dict: dict[str, Any]) -> None:
        rid = report_dict["id"]
        verdict_stamp = (report_dict.get("verdict") or {}).get("verdict_stamp") or report_dict.get("verdict_label") or ""
        claims = report_dict.get("claims") or {}
        audio = report_dict.get("audio") or {}
        src_url = report_dict.get("input_url") or ""
        conn.execute("DELETE FROM reports_fts WHERE report_id = ?", (rid,))
        conn.execute(
            """
            INSERT INTO reports_fts (
                report_id, caption, ocr_text, transcript, verdict_stamp, source_url, source_domain
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rid,
                report_dict.get("input_caption") or "",
                claims.get("ocr_text") or "",
                audio.get("transcript") or "",
                verdict_stamp,
                src_url,
                _extract_domain(src_url),
            ),
        )

    def _ensure_ledger_entry_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        report_id: str,
        media_sha256: str,
        verdict_stamp: str,
        created_at: str,
    ) -> dict[str, Any]:
        existing = conn.execute(
            "SELECT seq, report_id, media_sha256, verdict_stamp, prev_hash, entry_hash, created_at FROM ledger_entries WHERE report_id = ?",
            (report_id,),
        ).fetchone()
        if existing:
            return dict(existing)

        last = conn.execute(
            "SELECT seq, entry_hash FROM ledger_entries ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        prev_hash = str(last["entry_hash"]) if last else GENESIS_HASH
        next_seq = (int(last["seq"]) + 1) if last else 1
        entry_hash = _compute_ledger_hash(
            next_seq,
            prev_hash,
            report_id,
            media_sha256,
            verdict_stamp,
            created_at,
        )
        conn.execute(
            """
            INSERT INTO ledger_entries (seq, report_id, media_sha256, verdict_stamp, prev_hash, entry_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (next_seq, report_id, media_sha256, verdict_stamp, prev_hash, entry_hash, created_at),
        )
        return {
            "seq": next_seq,
            "report_id": report_id,
            "media_sha256": media_sha256,
            "verdict_stamp": verdict_stamp,
            "prev_hash": prev_hash,
            "entry_hash": entry_hash,
            "created_at": created_at,
        }

    def _backfill_upgrades_in_tx(self, conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            "SELECT id, created_at, sha256_hash, verdict_label, result_json FROM reports ORDER BY created_at ASC, id ASC"
        ).fetchall()
        for row in rows:
            try:
                rep = json.loads(row["result_json"])
            except Exception:
                continue
            verdict_stamp = str(
                (rep.get("verdict") or {}).get("verdict_stamp") or row["verdict_label"] or "INSUFFICIENT EVIDENCE"
            )
            self._ensure_ledger_entry_in_tx(
                conn,
                report_id=str(row["id"]),
                media_sha256=str(row["sha256_hash"]),
                verdict_stamp=verdict_stamp,
                created_at=str(row["created_at"]),
            )
            fts_exists = conn.execute(
                "SELECT 1 FROM reports_fts WHERE report_id = ? LIMIT 1",
                (row["id"],),
            ).fetchone()
            if not fts_exists:
                self._sync_fts_row(conn, rep)

    def create_job(self, job_id: str, step: str = "Queued for analysis") -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO report_jobs (
                    job_id, created_at, updated_at, status, current_step, progress_pct, report_id, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL)
                """,
                (job_id, now, now, "queued", step, 0),
            )
        return self.get_job(job_id) or {}

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        current_step: str | None = None,
        progress_pct: int | None = None,
        report_id: str | None = None,
        error_message: str | None = None,
    ) -> None:
        fields: list[str] = ["updated_at = ?"]
        values: list[Any] = [utc_now_iso()]
        for col, val in (
            ("status", status),
            ("current_step", current_step),
            ("progress_pct", progress_pct),
            ("report_id", report_id),
            ("error_message", error_message),
        ):
            if val is not None:
                fields.append(f"{col} = ?")
                values.append(val)
        values.append(job_id)
        with self.connect() as conn:
            conn.execute(
                f"UPDATE report_jobs SET {', '.join(fields)} WHERE job_id = ?",
                tuple(values),
            )

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM report_jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            return dict(row) if row else None

    def save_report(self, report_dict: dict[str, Any], thumbnail_url: str | None = None) -> dict[str, Any]:
        verdict = report_dict["verdict"]
        verdict_stamp = str(verdict.get("verdict_stamp") or verdict["verdict_label"])
        with self.connect() as conn:
            ledger_entry = self._ensure_ledger_entry_in_tx(
                conn,
                report_id=report_dict["id"],
                media_sha256=report_dict["sha256_hash"],
                verdict_stamp=verdict_stamp,
                created_at=report_dict["created_at"],
            )
            if not report_dict.get("ledger_proof"):
                report_dict["ledger_proof"] = {
                    "seq": ledger_entry["seq"],
                    "entry_hash": ledger_entry["entry_hash"],
                    "prev_hash": ledger_entry["prev_hash"],
                    "verified": True,
                }
            conn.execute(
                """
                INSERT OR REPLACE INTO reports (
                    id, created_at, source_type, input_caption, input_url,
                    media_type, verdict_label, media_authenticity_score,
                    claim_veracity_score, confidence, sha256_hash, thumbnail_url, result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_dict["id"],
                    report_dict["created_at"],
                    report_dict["source_type"],
                    report_dict.get("input_caption"),
                    report_dict.get("input_url"),
                    report_dict["media_type"],
                    verdict["verdict_label"],
                    verdict.get("media_authenticity_score"),
                    verdict.get("claim_veracity_score"),
                    verdict["confidence"],
                    report_dict["sha256_hash"],
                    thumbnail_url,
                    json.dumps(report_dict),
                ),
            )
            self._sync_fts_row(conn, report_dict)
            return ledger_entry

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT result_json FROM reports WHERE id = ?",
                (report_id,),
            ).fetchone()
            if not row:
                return None
            rep = json.loads(row["result_json"])
            if not rep.get("ledger_proof"):
                le = conn.execute(
                    "SELECT seq, entry_hash, prev_hash FROM ledger_entries WHERE report_id = ?",
                    (report_id,),
                ).fetchone()
                if le:
                    rep["ledger_proof"] = {
                        "seq": le["seq"],
                        "entry_hash": le["entry_hash"],
                        "prev_hash": le["prev_hash"],
                        "verified": True,
                    }
            return rep

    def update_report_review(
        self,
        report_id: str,
        *,
        analyst_status: str,
        analyst_note: str | None = None,
    ) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT result_json FROM reports WHERE id = ?", (report_id,)).fetchone()
            if not row:
                return None
            rep = json.loads(row["result_json"])
            rep["analyst_status"] = analyst_status
            if analyst_note is not None:
                rep["analyst_note"] = analyst_note.strip() or None
            conn.execute(
                "UPDATE reports SET result_json = ? WHERE id = ?",
                (json.dumps(rep), report_id),
            )
            return rep

    def list_reports(
        self,
        limit: int = 20,
        *,
        query: str | None = None,
        verdict: str | None = None,
        modality: str | None = None,
    ) -> list[dict[str, Any]]:
        with self.connect() as conn:
            where_clauses: list[str] = []
            params: list[Any] = []

            clean_q = (query or "").strip()
            fts_q = _build_fts_query(clean_q) if clean_q else None
            use_fts = False
            if fts_q:
                use_fts = True
                where_clauses.append("r.id IN (SELECT report_id FROM reports_fts WHERE reports_fts MATCH ?)")
                params.append(fts_q)
            elif clean_q:
                like_pat = f"%{clean_q}%"
                where_clauses.append("(r.input_caption LIKE ? OR r.input_url LIKE ? OR r.id LIKE ?)")
                params.extend([like_pat, like_pat, like_pat])

            clean_verdict = (verdict or "").strip()
            v_low = clean_verdict.lower()
            if v_low and v_low != "all":
                if v_low == "authentic":
                    where_clauses.append(
                        "(r.verdict_label = 'Verified Authentic' OR COALESCE(l.verdict_stamp, '') LIKE '%SUPPORTED%' OR COALESCE(l.verdict_stamp, '') LIKE '%NO MANIPULATION%')"
                    )
                elif v_low == "synthetic":
                    where_clauses.append(
                        "(r.verdict_label IN ('Synthetic / Deepfake', 'Compound Misinformation') OR COALESCE(l.verdict_stamp, '') LIKE '%MANIPULATION%' OR COALESCE(l.verdict_stamp, '') LIKE '%COMPOUND%')"
                    )
                elif v_low == "out-of-context":
                    where_clauses.append(
                        "(r.verdict_label IN ('Out-of-Context / Cheapfake', 'Compound Misinformation') OR COALESCE(l.verdict_stamp, '') LIKE '%FALSE CONTEXT%' OR COALESCE(l.verdict_stamp, '') LIKE '%REFUTED%')"
                    )
                elif v_low == "inconclusive":
                    where_clauses.append(
                        "(r.verdict_label = 'Unverified / Inconclusive' OR COALESCE(l.verdict_stamp, '') LIKE '%INSUFFICIENT%')"
                    )
                else:
                    where_clauses.append("(COALESCE(l.verdict_stamp, r.verdict_label) LIKE ? OR r.verdict_label LIKE ?)")
                    params.extend([f"%{clean_verdict}%", f"%{clean_verdict}%"])

            clean_mod = (modality or "").strip().lower()
            if clean_mod and clean_mod != "all":
                where_clauses.append("r.media_type = ?")
                params.append(clean_mod)

            where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
            params.append(limit)
            try:
                rows = conn.execute(
                    f"""
                    SELECT r.id, r.created_at, r.source_type, r.input_caption, r.input_url,
                           r.media_type, r.verdict_label, l.verdict_stamp,
                           r.media_authenticity_score, r.claim_veracity_score,
                           r.confidence, r.thumbnail_url
                    FROM reports r
                    LEFT JOIN ledger_entries l ON l.report_id = r.id
                    {where_sql}
                    ORDER BY r.created_at DESC
                    LIMIT ?
                    """,
                    tuple(params),
                ).fetchall()
            except sqlite3.OperationalError:
                if not use_fts:
                    raise
                like_pat = f"%{clean_q}%"
                rows = conn.execute(
                    """
                    SELECT r.id, r.created_at, r.source_type, r.input_caption, r.input_url,
                           r.media_type, r.verdict_label, l.verdict_stamp,
                           r.media_authenticity_score, r.claim_veracity_score,
                           r.confidence, r.thumbnail_url
                    FROM reports r
                    LEFT JOIN ledger_entries l ON l.report_id = r.id
                    WHERE (r.input_caption LIKE ? OR r.input_url LIKE ? OR r.id LIKE ?)
                    ORDER BY r.created_at DESC
                    LIMIT ?
                    """,
                    (like_pat, like_pat, like_pat, limit),
                ).fetchall()
            return [dict(r) for r in rows]

    def save_fingerprints(self, report_id: str, dhashes: list[tuple[int, str]]) -> None:
        if not dhashes:
            return
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute("DELETE FROM media_fingerprints WHERE report_id = ?", (report_id,))
            conn.executemany(
                """
                INSERT INTO media_fingerprints (report_id, frame_index, dhash_hex, created_at)
                VALUES (?, ?, ?, ?)
                """,
                [(report_id, idx, h, now) for idx, h in dhashes if h],
            )

    def find_near_duplicates(
        self,
        dhash_hex: str,
        *,
        max_distance: int = 8,
        exclude_report_id: str | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        if not dhash_hex:
            return []
        try:
            target_int = int(dhash_hex, 16)
        except ValueError:
            return []

        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT f.report_id, f.frame_index, f.dhash_hex,
                       r.created_at, r.verdict_label, r.input_caption,
                       l.verdict_stamp
                FROM media_fingerprints f
                JOIN reports r ON r.id = f.report_id
                LEFT JOIN ledger_entries l ON l.report_id = r.id
                """
            ).fetchall()

        best_per_report: dict[str, dict[str, Any]] = {}
        for row in rows:
            rid = str(row["report_id"])
            if exclude_report_id and rid == exclude_report_id:
                continue
            try:
                cand_int = int(str(row["dhash_hex"]), 16)
            except ValueError:
                continue
            dist = (target_int ^ cand_int).bit_count()
            if dist <= max_distance:
                prev = best_per_report.get(rid)
                if prev is None or dist < prev["hamming_distance"]:
                    best_per_report[rid] = {
                        "report_id": rid,
                        "hamming_distance": dist,
                        "verdict_stamp": str(row["verdict_stamp"] or row["verdict_label"]),
                        "created_at": str(row["created_at"]),
                        "input_caption": row["input_caption"],
                    }

        matches = sorted(
            best_per_report.values(),
            key=lambda m: (m["hamming_distance"], m["created_at"]),
        )
        return matches[:limit]

    def list_ledger(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT seq, report_id, media_sha256, verdict_stamp, prev_hash, entry_hash, created_at
                FROM ledger_entries
                ORDER BY seq DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def verify_ledger_integrity(self) -> dict[str, Any]:
        with self.connect() as conn:
            entries = conn.execute(
                """
                SELECT l.seq, l.report_id, l.media_sha256, l.verdict_stamp,
                       l.prev_hash, l.entry_hash, l.created_at,
                       r.sha256_hash AS report_sha256, r.verdict_label AS report_verdict_label,
                       r.result_json AS report_json
                FROM ledger_entries l
                LEFT JOIN reports r ON r.id = l.report_id
                ORDER BY l.seq ASC
                """
            ).fetchall()

        expected_prev = GENESIS_HASH
        latest_hash = GENESIS_HASH
        for row in entries:
            seq = int(row["seq"])
            if str(row["prev_hash"]) != expected_prev:
                return {
                    "valid": False,
                    "checked_entries": seq - 1,
                    "latest_hash": latest_hash,
                    "broken_at_seq": seq,
                    "reason": f"Chain link mismatch at seq {seq}: prev_hash does not match preceding entry.",
                }
            recomputed = _compute_ledger_hash(
                seq,
                str(row["prev_hash"]),
                str(row["report_id"]),
                str(row["media_sha256"]),
                str(row["verdict_stamp"]),
                str(row["created_at"]),
            )
            if recomputed != str(row["entry_hash"]):
                return {
                    "valid": False,
                    "checked_entries": seq - 1,
                    "latest_hash": latest_hash,
                    "broken_at_seq": seq,
                    "reason": f"Entry hash mismatch at seq {seq}: ledger record modified.",
                }
            if row["report_sha256"] and str(row["report_sha256"]) != str(row["media_sha256"]):
                return {
                    "valid": False,
                    "checked_entries": seq - 1,
                    "latest_hash": latest_hash,
                    "broken_at_seq": seq,
                    "reason": f"Report media SHA-256 tamper detected at seq {seq} ({row['report_id']}).",
                }
            if row["report_json"]:
                try:
                    rep = json.loads(row["report_json"])
                    rep_stamp = str((rep.get("verdict") or {}).get("verdict_stamp") or row["report_verdict_label"] or "")
                    if rep_stamp and rep_stamp != str(row["verdict_stamp"]):
                        return {
                            "valid": False,
                            "checked_entries": seq - 1,
                            "latest_hash": latest_hash,
                            "broken_at_seq": seq,
                            "reason": f"Report verdict stamp tamper detected at seq {seq} ({row['report_id']}).",
                        }
                except Exception:
                    pass
            expected_prev = str(row["entry_hash"])
            latest_hash = expected_prev

        return {
            "valid": True,
            "checked_entries": len(entries),
            "latest_hash": latest_hash,
            "broken_at_seq": None,
            "reason": None,
        }

    def get_corpus_stats(self) -> dict[str, Any]:
        with self.connect() as conn:
            total_reports = int(conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0])
            total_fps = int(conn.execute("SELECT COUNT(*) FROM media_fingerprints").fetchone()[0])
            total_radar = int(conn.execute("SELECT COUNT(*) FROM radar_items").fetchone()[0])
            verdict_rows = conn.execute(
                """
                SELECT COALESCE(l.verdict_stamp, r.verdict_label) AS stamp, COUNT(*) AS cnt
                FROM reports r
                LEFT JOIN ledger_entries l ON l.report_id = r.id
                GROUP BY stamp
                """
            ).fetchall()
            mod_rows = conn.execute(
                "SELECT media_type, COUNT(*) AS cnt FROM reports GROUP BY media_type"
            ).fetchall()
        ledger = self.verify_ledger_integrity()
        return {
            "total_reports": total_reports,
            "total_fingerprints": total_fps,
            "total_radar_items": total_radar,
            "verdict_counts": {str(r["stamp"]): int(r["cnt"]) for r in verdict_rows},
            "modality_counts": {str(r["media_type"]): int(r["cnt"]) for r in mod_rows},
            "ledger": ledger,
        }

    def upsert_radar_items(self, items: list[dict[str, Any]]) -> int:
        if not items:
            return 0
        now = utc_now_iso()
        inserted = 0
        with self.connect() as conn:
            for item in items:
                existing = conn.execute(
                    "SELECT id, linked_report_id FROM radar_items WHERE external_url = ?",
                    (item["external_url"],),
                ).fetchone()
                if existing:
                    conn.execute(
                        """
                        UPDATE radar_items
                        SET publisher = ?, source_kind = ?, title = ?, claim_text = ?,
                            rating_raw = COALESCE(?, rating_raw),
                            threat_category = ?,
                            thumbnail_url = COALESCE(?, thumbnail_url),
                            published_at = COALESCE(?, published_at),
                            fetched_at = ?
                        WHERE id = ?
                        """,
                        (
                            item["publisher"],
                            item["source_kind"],
                            item["title"],
                            item["claim_text"],
                            item.get("rating_raw"),
                            item["threat_category"],
                            item.get("thumbnail_url"),
                            item.get("published_at"),
                            now,
                            existing["id"],
                        ),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO radar_items (
                            id, external_url, publisher, source_kind, title, claim_text,
                            rating_raw, threat_category, thumbnail_url, published_at, fetched_at, linked_report_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                        """,
                        (
                            item["id"],
                            item["external_url"],
                            item["publisher"],
                            item["source_kind"],
                            item["title"],
                            item["claim_text"],
                            item.get("rating_raw"),
                            item["threat_category"],
                            item.get("thumbnail_url"),
                            item.get("published_at"),
                            now,
                        ),
                    )
                    inserted += 1
        return inserted

    def list_radar_items(self, category: str | None = None, limit: int = 36) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if category and category != "All":
                rows = conn.execute(
                    """
                    SELECT * FROM radar_items
                    WHERE threat_category = ?
                    ORDER BY COALESCE(published_at, fetched_at) DESC, fetched_at DESC
                    LIMIT ?
                    """,
                    (category, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM radar_items
                    ORDER BY COALESCE(published_at, fetched_at) DESC, fetched_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_radar_item(self, item_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM radar_items WHERE id = ?", (item_id,)).fetchone()
            return dict(row) if row else None

    def link_radar_report(self, item_id: str, report_id: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE radar_items SET linked_report_id = ? WHERE id = ?",
                (report_id, item_id),
            )

    def save_investigation(self, inv_dict: dict[str, Any]) -> None:
        entity = inv_dict.get("locked_entity") or {}
        counts = inv_dict.get("counts") or {}
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO investigations (
                    id, created_at, query_name, context_hint, entity_qid, entity_label,
                    sweep_depth, final_verdict, flagged_creators_count, entity_verified_items, result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    inv_dict["id"],
                    inv_dict["created_at"],
                    inv_dict["query_name"],
                    inv_dict.get("context_hint"),
                    str(entity.get("qid") or "CUSTOM"),
                    str(entity.get("label") or inv_dict["query_name"]),
                    inv_dict.get("sweep_depth") or "fast",
                    inv_dict["final_verdict"],
                    int(counts.get("flagged_misinfo_creators_count") or 0),
                    int(counts.get("entity_verified_items") or 0),
                    json.dumps(inv_dict),
                ),
            )

    def get_investigation(self, inv_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT result_json FROM investigations WHERE id = ?",
                (inv_id,),
            ).fetchone()
            return json.loads(row["result_json"]) if row else None

    def list_investigations(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, query_name, context_hint, entity_qid, entity_label,
                       sweep_depth, final_verdict, flagged_creators_count, entity_verified_items
                FROM investigations
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- IOC TTL Cache ---

    def cache_get(self, cache_key: str) -> Any | None:
        now = utc_now_iso()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT payload_json, expires_at FROM ioc_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
            if not row:
                return None
            if str(row["expires_at"]) <= now:
                conn.execute("DELETE FROM ioc_cache WHERE cache_key = ?", (cache_key,))
                return None
            return json.loads(row["payload_json"])

    def cache_set(self, cache_key: str, provider: str, payload: Any, ttl_seconds: int = 21600) -> None:
        from datetime import timedelta

        expires = (datetime.now(timezone.utc) + timedelta(seconds=max(60, ttl_seconds))).isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO ioc_cache (cache_key, provider, payload_json, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (cache_key, provider, json.dumps(payload), expires),
            )

    # --- Threat Feed Snapshots (OpenPhish & CISA KEV) ---

    def replace_openphish_urls(self, urls: list[str]) -> int:
        now = utc_now_iso()
        cleaned = [(u.strip(), now) for u in urls if u and u.strip()][:25000]
        with self.connect() as conn:
            conn.execute("DELETE FROM openphish_urls")
            conn.executemany(
                "INSERT OR IGNORE INTO openphish_urls (url, synced_at) VALUES (?, ?)",
                cleaned,
            )
        return len(cleaned)

    def match_openphish_urls(self, candidates: list[str]) -> list[str]:
        if not candidates:
            return []
        normalized = [c.strip() for c in candidates if c and c.strip()]
        if not normalized:
            return []
        placeholders = ",".join("?" for _ in normalized)
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT url FROM openphish_urls WHERE url IN ({placeholders})",
                tuple(normalized),
            ).fetchall()
            return [str(r["url"]) for r in rows]

    def upsert_cisa_kev(self, vulns: list[dict[str, Any]]) -> int:
        now = utc_now_iso()
        records = []
        for v in vulns:
            cve = str(v.get("cveID") or "").strip().upper()
            if not cve:
                continue
            records.append(
                (
                    cve,
                    str(v.get("vendorProject") or "") or None,
                    str(v.get("product") or "") or None,
                    str(v.get("vulnerabilityName") or "") or None,
                    str(v.get("dateAdded") or "") or None,
                    str(v.get("dueDate") or "") or None,
                    str(v.get("knownRansomwareCampaignUse") or "") or None,
                    now,
                )
            )
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO cisa_kev_cves (
                    cve_id, vendor, product, vulnerability_name, date_added, due_date, known_ransomware, synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                records,
            )
        return len(records)

    def get_cisa_kev_matches(self, cves: list[str]) -> list[dict[str, Any]]:
        cleaned = [c.strip().upper() for c in cves if c and c.strip()]
        if not cleaned:
            return []
        placeholders = ",".join("?" for _ in cleaned)
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM cisa_kev_cves WHERE cve_id IN ({placeholders})",
                tuple(cleaned),
            ).fetchall()
            return [dict(r) for r in rows]

    def count_threat_feed_rows(self) -> dict[str, int]:
        with self.connect() as conn:
            op = conn.execute("SELECT COUNT(*) AS c FROM openphish_urls").fetchone()["c"]
            kev = conn.execute("SELECT COUNT(*) AS c FROM cisa_kev_cves").fetchone()["c"]
            hunts = conn.execute("SELECT COUNT(*) AS c FROM cyber_hunts").fetchone()["c"]
            wl = conn.execute("SELECT COUNT(*) AS c FROM watchlists WHERE enabled = 1").fetchone()["c"]
            unack = conn.execute("SELECT COUNT(*) AS c FROM threat_alerts WHERE acknowledged = 0").fetchone()["c"]
        return {
            "openphish_urls": int(op),
            "cisa_kev_cves": int(kev),
            "cyber_hunts": int(hunts),
            "active_watchlists": int(wl),
            "unacknowledged_alerts": int(unack),
        }

    # --- Cyber Hunts ---

    def save_cyber_hunt(self, hunt_dict: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO cyber_hunts (
                    id, created_at, target_input, input_kind, risk_score, verdict_label, ioc_count, result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hunt_dict["id"],
                    hunt_dict["created_at"],
                    hunt_dict["target_input"][:500],
                    hunt_dict["input_kind"],
                    float(hunt_dict["risk_score"]),
                    hunt_dict["verdict_label"],
                    int(hunt_dict.get("total_ioc_count") or 0),
                    json.dumps(hunt_dict),
                ),
            )

    def get_cyber_hunt(self, hunt_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT result_json FROM cyber_hunts WHERE id = ?", (hunt_id,)).fetchone()
            return json.loads(row["result_json"]) if row else None

    def list_cyber_hunts(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, target_input, input_kind, risk_score, verdict_label, ioc_count
                FROM cyber_hunts
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Watchlists & Alerts ---

    def create_watchlist(
        self,
        *,
        watchlist_id: str,
        watch_type: str,
        target_query: str,
        entity_qid: str | None = None,
        interval_minutes: int = 60,
        last_snapshot_json: str | None = None,
    ) -> dict[str, Any]:
        from datetime import timedelta

        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        next_run = (now_dt + timedelta(minutes=max(5, interval_minutes))).isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO watchlists (
                    id, watch_type, target_query, entity_qid, interval_minutes, enabled,
                    last_run_at, next_run_at, last_snapshot_json, created_at
                ) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                """,
                (
                    watchlist_id,
                    watch_type,
                    target_query.strip(),
                    entity_qid,
                    max(5, int(interval_minutes)),
                    now if last_snapshot_json else None,
                    next_run,
                    last_snapshot_json,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM watchlists WHERE id = ?", (watchlist_id,)).fetchone()
            return dict(row) if row else {}

    def list_watchlists(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM watchlists ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_due_watchlists(self) -> list[dict[str, Any]]:
        now = utc_now_iso()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM watchlists
                WHERE enabled = 1 AND (next_run_at IS NULL OR next_run_at <= ?)
                ORDER BY COALESCE(next_run_at, created_at) ASC
                """,
                (now,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_watchlist(self, watchlist_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM watchlists WHERE id = ?", (watchlist_id,)).fetchone()
            return dict(row) if row else None

    def update_watchlist_run(
        self,
        watchlist_id: str,
        *,
        interval_minutes: int,
        snapshot_json: str,
    ) -> None:
        from datetime import timedelta

        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        next_run = (now_dt + timedelta(minutes=max(5, int(interval_minutes)))).isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE watchlists
                SET last_run_at = ?, next_run_at = ?, last_snapshot_json = ?
                WHERE id = ?
                """,
                (now, next_run, snapshot_json, watchlist_id),
            )

    def toggle_watchlist(self, watchlist_id: str, enabled: bool) -> dict[str, Any] | None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE watchlists SET enabled = ? WHERE id = ?",
                (1 if enabled else 0, watchlist_id),
            )
            row = conn.execute("SELECT * FROM watchlists WHERE id = ?", (watchlist_id,)).fetchone()
            return dict(row) if row else None

    def delete_watchlist(self, watchlist_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM watchlists WHERE id = ?", (watchlist_id,))
            return cur.rowcount > 0

    def insert_threat_alert(
        self,
        *,
        alert_id: str,
        watchlist_id: str,
        severity: str,
        title: str,
        summary: str,
        evidence_url: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO threat_alerts (
                    id, watchlist_id, severity, title, summary, evidence_url, acknowledged, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (alert_id, watchlist_id, severity, title, summary, evidence_url, now),
            )
            row = conn.execute("SELECT * FROM threat_alerts WHERE id = ?", (alert_id,)).fetchone()
            return dict(row) if row else {}

    def list_threat_alerts(self, limit: int = 50, unack_only: bool = False) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if unack_only:
                rows = conn.execute(
                    "SELECT * FROM threat_alerts WHERE acknowledged = 0 ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM threat_alerts ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def ack_threat_alert(self, alert_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("UPDATE threat_alerts SET acknowledged = 1 WHERE id = ?", (alert_id,))
            return cur.rowcount > 0
