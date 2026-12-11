# Casefile (VeriLens) — Full Project Architecture & Implementation Report

**Project Name:** Casefile (VeriLens Engine)  
**Problem Statement:** Multimodal Deepfake and Misinformation Detection with Evidence Analysis  
**Workspace Root:** `d:\ceaton`

---

## 1. Executive Summary & What Has Been Built

**Casefile (VeriLens)** is a working, end-to-end multimodal verification platform for images, audio clips, videos, plain-text claims, public URLs, social posts (via Chrome Extension MV3), and live trending fact-check feeds.

Instead of outputting an uncalibrated `"97% fake"` or binary `"Real"` label, every analysis produces an evidence-grounded, reproducible Casefile containing:
- **Calibrated Verdict & Abstention Stamp:** Classifies across `Verified Authentic` (`SUPPORTED` / `NO MANIPULATION SIGNALS`), `Synthetic / Deepfake` (`MANIPULATION INDICATED`), `Out-of-Context / Cheapfake` (`REFUTED` / `AUTHENTIC MEDIA · FALSE CONTEXT`), `Compound Misinformation` (`COMPOUND MISINFORMATION`), and `Unverified / Inconclusive` (`INSUFFICIENT EVIDENCE` abstention when signals disagree or evidence is weak).
- **Two Independent Evaluation Axes + Calibration Bars:** Media Authenticity Risk vs. Claim Misleading Risk, plus `Evidence sufficiency`, `Signal agreement`, and `Provenance integrity`.
- **Signal Disagreement Matrix & Provenance Chain:** Individual signal readings (`flag`, `unclear`, `quiet`) across visual, compression, frequency, voice, lip-sync, provenance, and web context, paired with a 4-stage `Capture -> Edit -> Platform -> Recipient` chain and actionable **Counterfactuals** (*"What would change this verdict?"*).
- **Real Re-Compression Stress Test:** Runs real 3-hop WhatsApp/social-style image/video/audio re-compression (`Hop 1`, `Hop 2`, `Hop 3`) through the real ML/ELA/FFT detectors on disk to demonstrate signal degradation and abstention thresholds.
- **Persistent Forensic Database & Hash Ledger:** Stores reports in SQLite WAL with a SHA-256 hash-chained audit ledger (`ledger_entries`), 64-bit perceptual `dHash` near-duplicate indexing (`media_fingerprints`), and full-text SQLite FTS5 search (`reports_fts`).
- **Side-by-Side Image Comparator (`/compare`), Exports & Extension:** Provides structural pixel comparison (`SSIM`, `PSNR`, `dHash` distance, pixel diff heatmap), downloadable PNG Proof Cards, printable PDF Casefile Dossiers, JSON export, and a Manifest V3 Chrome Extension.

---

## 2. End-to-End System Architecture

```mermaid
flowchart TB
    subgraph Client ["Presentation & Capture Clients"]
        UI["Next.js 15 App Router UI (Port 3000): /, /compare, /report/[id]"]
        EXT["Chrome Extension MV3 (Context Menu & Active-Tab DOM Scanner)"]
    end

    subgraph API ["FastAPI REST & SSE API Layer (Port 8000)"]
        ROUTES["routes.py (/analyze, /analyze/url, /jobs/events SSE, /reports, /compare, /radar, /ledger, /dossier.pdf)"]
        EXEC["ThreadPoolExecutor Background Pipeline"]
    end

    subgraph L1 ["Layer 1: Ingestion & Deterministic Forensics"]
        ING["ingestor.py: NAT64-Aware SSRF Guard, Redirect Tracer, yt-dlp, Trafilatura, Wikipedia REST, ffmpeg"]
        SCR["scraper_router.py (Agent-Reach 1.6.1): Jina Reader, YouTube Captions, Reddit Public-Web, xreach/FxTwitter, Exa"]
        PROV["provenance.py: c2pa-python Reader, PIL EXIF/PNG Tags, Creation-vs-Claim Date Check"]
        VISF["visual_signals.py: EXIF Preview Alignment, ELA Heatmap, 2D FFT Spectrum, 64-bit dHash"]
        SYNC["av_sync.py: Haar Frontal-Face Mouth ROI Motion vs. Speech RMS"]
    end

    subgraph L2 ["Layer 2: Local PyTorch ML & Offline Extractors (CUDA / CPU)"]
        REG["model_registry.py: Vision Classifier + Input-Gradient Saliency Overlay"]
        AUD["model_registry.py: 4s Sliding-Window Audio Classifier + Mel-Spectrogram + Whisper ASR"]
        OCR["ocr_extractor.py: RapidOCR ONNX Offline Meme/Screenshot Text Extractor"]
    end

    subgraph L3 ["Layer 3: External Context, Fact-Checks & Grounding (Parallel Pool)"]
        EXTAPI["factcheck.py: Fact Check API, Exa MCP, Reddit, GDELT Doc 2.0, Google News RSS, Wikipedia, Commons, Wayback"]
        RADAR["feed_sync.py: 8 Fact-Check RSS/Atom Feeds + GDELT + Unverified Social Signals"]
        GEM["gemini_reasoner.py: Optional Gemini 2.5 Flash Multimodal Extraction & Google Search Grounding"]
    end

    subgraph L4 ["Layer 4: Calibration, Persistence & Forensics Utilities"]
        VER["verdict_engine.py: 2-Axis Scoring, Signal Matrix, Provenance Chain, Counterfactuals"]
        STR["stress_test.py: 3-Hop JPEG / H.264 / OGG Recompression Battery"]
        CMP["comparator.py: SSIM, PSNR, dHash Hamming Distance & Diff Heatmap"]
        OUT["proof_card.py (1200x630 PNG) & dossier_pdf.py (fpdf2 Multi-Page PDF)"]
        DB["database.py: SQLite WAL (reports, report_jobs, radar_items, media_fingerprints, ledger_entries, reports_fts)"]
    end

    UI <-->|"HTTP / SSE"| ROUTES
    EXT -->|"POST /api/analyze/url"| ROUTES
    ROUTES --> EXEC
    EXEC --> L1
    ING <--> SCR
    L1 --> L2
    L2 --> L3
    L3 --> VER
    VER --> OUT
    VER --> DB
    ROUTES --> STR
    ROUTES --> CMP
    RADAR --> DB
```

---

## 3. Pipeline Execution Walkthrough (`backend/app/services/pipeline.py`)

When a user submits a file, public URL, text claim, radar audit, or Chrome Extension capture:

1. **Multi-Tier Ingestion, Agent-Reach Routing & SSRF Protection (`ingestor.py`, `scraper_router.py`):**
   - Uploaded files are size-capped (`max_upload_mb = 100`) and hashed (`SHA-256`).
   - URLs pass `validate_public_url()` / `_is_blocked_ip()`, blocking `localhost`, loopback, link-local (`169.254.x.x`), RFC-1918 private, multicast, and reserved IP ranges (while properly unwrapping RFC-6052 `64:ff9b::/96` NAT64 IPv6 prefixes to validate the underlying public IPv4 destination).
   - Multi-Tier URL Cascade:
     - **X / Twitter (`x.com` / `twitter.com`):** Runs configured `xreach` CLI -> zero-cookie `api.fxtwitter.com` -> Jina Reader, downloading attached photos/videos when present.
     - **YouTube (`youtube.com` / `youtu.be`):** Extracts WebVTT captions/transcripts & metadata via Agent-Reach `YouTubeChannel` alongside `<720p` video clip downloads via `yt-dlp`.
     - **Reddit (`reddit.com` / `redd.it`):** Renders threads & comments via Agent-Reach `Jina Reader` -> `RedditChannel` (`only_backend="public-web"`).
     - **General Web / Articles:** Fast `httpx` + `trafilatura` + OpenGraph/redirect-hop tracing, automatically escalating JS shells or HTTP `401`/`403`/`429` soft-blocks to Agent-Reach **Jina Reader (`r.jina.ai`)** before prompting Chrome Extension capture.
2. **Deterministic Provenance & Signal Forensics (`provenance.py`, `visual_signals.py`, `av_sync.py`):**
   - `c2pa.Reader` inspects embedded C2PA manifests (`valid_camera`, `ai_asserted`, `present_unverified`, `absent`) and generator actions.
   - `PIL` EXIF/PNG info and `ffprobe` extract camera metadata, transcoding signatures (`Lavf`), and AI generator software strings (`firefly`, `midjourney`, `sora`, `elevenlabs`, `comfyui`, etc.), while `check_creation_vs_claim_date()` flags old media falsely claimed as recent breaking events (`R-DATE`).
   - Visual assets undergo aligned RGB preview export, Error Level Analysis (`generate_ela_artifact` recompression contrast heatmap), 2D FFT log-magnitude spectral analysis (`generate_fft_artifact`), and 64-bit perceptual `dHash` computation (`compute_dhash_hex`).
   - Video files extract up to 8 smart keyframes + audio WAV via `ffmpeg`; `analyze_av_mouth_sync()` compares frontal-face lower-third mouth ROI movement against RMS speech energy (`R-SYNC`).
3. **Deepfake ML & Local Extraction (`model_registry.py`, `ocr_extractor.py`):**
   - **Vision Classifier:** Runs `king1oo1/deepfake-model` (with fallback `prithivMLmods/Deep-Fake-Detector-v2-Model`) on GPU/CPU and backpropagates target logits to render a JET input-gradient saliency overlay (`R-VIS`).
   - **Audio Classifier:** Resamples audio to `16 kHz`, scans 4-second windows (2-second stride, up to 25 windows) through `abhishtagatya/wav2vec2-base-960h-itw-deepfake` (fallback `Vansh180/deepfake-audio-wav2vec2`), and plots a `magma` Mel-Spectrogram highlighting synthetic spans >= `0.55` (`R-AUD`).
   - **Local Fallbacks (No Cloud Key Required):** `openai/whisper-tiny` transcribes speech segments locally onto the chunk timeline, and `RapidOCR` ONNX extracts embedded text from screenshots/memes (`R-OCR`) whenever Gemini extraction is unavailable.
   - **Perceptual Near-Duplicate Lookup:** Matches current `dHash` values against stored `media_fingerprints` (Hamming distance `<= 8`) and records receipt `R-DUP`.
4. **Parallel External Verification & Calibration (`factcheck.py`, `gemini_reasoner.py`, `verdict_engine.py`):**
   - Runs a concurrent `ThreadPoolExecutor(max_workers=8)` querying Google Fact Check Tools API (when key set), Agent-Reach **Exa Neural Web Search** (`mcp.exa.ai`), Agent-Reach **Reddit public-web search**, GDELT Doc 2.0, Google News RSS, Wikipedia API, Wikimedia Commons API, Internet Archive Wayback Availability API, local synced Radar items, and optional Gemini 2.5 Flash grounding.
   - Optionally invokes `gemini-2.5-flash` (`google-genai`) for multimodal extraction, Google Search grounding, and receipt-cited synthesis (`R-VIS`, `R-AUD`, `R-C2PA`, `R-WEB-*`). Gracefully degrades to purely local + keyless verification when `GEMINI_API_KEY` is unset or invalid.
   - `evaluate_calibrated_case()` computes composite media/claim scores, checks signal spread across detectors (`signal_agreement < 48%` triggers `INSUFFICIENT EVIDENCE` abstention unless AI is C2PA-asserted), constructs the 4-stage provenance chain, generates counterfactuals, persists the casefile + hash ledger entry, and saves `dHash` fingerprints.

---

## 4. Tech Stack & Exact Dependencies Used

### Compute & Runtime Environment (Verified on Machine)
- **Python Environment:** Python `3.12.10` (`d:\ceaton\backend\.venv`)
- **GPU Acceleration:** `torch==2.14.1+cu126`, `torchaudio==2.11.0+cu126`, `CUDA Available: True` (`NVIDIA GeForce GTX 1650`)
- **Node.js Runtime:** Node `v26.7.0`, npm `11.19.0`
- **System Media Tools:** `ffmpeg` & `ffprobe` (active in `PATH`)

### Backend Python Packages (`backend/requirements.txt` & `.venv`)
| Package | Version | Role |
|---|---|---|
| `fastapi` / `uvicorn` | `0.166.0` / `0.56.0` | Async REST endpoints, static artifact serving, CORS |
| `sse-starlette` | `>=2.1.3` | Live Server-Sent Events (`/api/jobs/{job_id}/events`) |
| `pydantic` / `pydantic-settings` | `2.14.4` / `>=2.6.0` | Strict payload/report validation & `.env` configuration |
| `torch` / `transformers` | `2.14.1+cu126` / `5.27.0` | Local Hugging Face vision/audio/ASR inference & saliency gradients |
| `c2pa-python` | `0.39.1` | Cryptographic Content Credentials (C2PA) inspection |
| `rapidocr-onnxruntime` | `1.4.4` | Offline CPU ONNX OCR for meme & chat screenshot text |
| `opencv-python-headless` / `pillow` | `5.1.0.95` / `13.0.0` | Image alignment, ELA, FFT, SSIM diffing, Haar lip ROI, PNG cards |
| `librosa` / `soundfile` / `matplotlib` | `1.0.1` / `>=0.12.1` / `>=3.9.2` | WAV resampling, Mel-spectrogram rendering, chunk audio timeline |
| `fpdf2` | `2.9.0` | Formal multi-section downloadable PDF Casefile Dossiers |
| `agent-reach` / `xreach-cli` / `@jackwener/opencli` | `1.6.1` / `0.3.3` / `2.1.0` | Multi-tier social/web scraping router (Jina, Exa MCP, YouTube captions, Reddit, X CLI + public fallback) |
| `google-genai` | `3.9.0` | Optional Gemini 2.5 Flash multimodal & Google Search grounding |
| `httpx` / `feedparser` / `trafilatura` / `yt-dlp` / `beautifulsoup4` | `latest installed` | SSRF-guarded downloads, RSS/Atom parsing, web extraction, video fetching |

### ML Models Configured (`backend/app/core/config.py`, `model_registry.py`)
- **Primary Vision Deepfake Classifier:** `king1oo1/deepfake-model` (Fallback: `prithivMLmods/Deep-Fake-Detector-v2-Model`)
- **Primary Audio Deepfake Classifier:** `abhishtagatya/wav2vec2-base-960h-itw-deepfake` (Fallback: `Vansh180/deepfake-audio-wav2vec2`)
- **Local Speech-to-Text Fallback:** `openai/whisper-tiny`
- **Local OCR Model:** `RapidOCR` ONNX (`rapidocr-onnxruntime`)
- **Optional Multimodal LLM & Web Grounder:** `gemini-2.5-flash`

### External Public APIs & Market Radar Feeds
- **8 Active Fact-Check RSS/Atom Feeds (`feed_sync.py`):** PolitiFact, Snopes, AltNews, FactCheck.org, FullFact, LeadStories, BoomLive, CheckYourFact.
- **Keyless Public APIs & Agent-Reach Channels:** Exa Hosted MCP (`mcp.exa.ai/mcp`), Jina Reader (`r.jina.ai`), Agent-Reach `YouTubeChannel` & `RedditChannel`, `api.fxtwitter.com` public X post fallback, GDELT Project Doc 2.0 API (`api.gdeltproject.org`), Google News RSS (`news.google.com/rss/search`), Wikipedia Action & REST Summary APIs (`en.wikipedia.org`), Wikimedia Commons File Search API (`commons.wikimedia.org`), Internet Archive Wayback Availability API (`archive.org/wayback/available`).
- **Radar Defamation Safeguard:** Social signals pulled from Reddit / Exa / X are quarantined under `Unverified Viral Signal` with rating `"Needs Audit"` until forensic auditing runs.
- **Optional Keyed Google APIs:** Google Fact Check Tools API (`factchecktools.googleapis.com/v1alpha1/claims:search`), Gemini API (`GEMINI_API_KEY`).

### Frontend Stack (`frontend/package.json`)
- **Framework:** `next` (`15.5.29` runtime build / `^15.1.0` manifest), `react` & `react-dom` (`^19.0.0`), TypeScript (`^5.7.2`)
- **Styling & UI:** `tailwindcss` (`^3.4.15`), `lucide-react` (`^0.468.0`), `motion` (`^15.0.2`), Google Fonts (`Inter`, `Newsreader`, `JetBrains Mono`)
- **Theme Tokens (`globals.css`):** Custom Paper/Ink light theme (`--bg: #f6f4ef`, `--card: #fffdf8`) and Dark archival theme (`--bg: #13130f`, `--card: #1c1b16`) toggled cleanly via `ThemeToggle.tsx`.

---

## 5. Database Architecture (`backend/storage/verilens.db`)

Managed in `backend/app/db/database.py` using SQLite 3 in **WAL mode** (`PRAGMA journal_mode=WAL;`) with foreign keys enabled:

| Table / Virtual Table | Purpose | Key Columns |
|---|---|---|
| `reports` | Persisted case dossiers | `id`, `created_at`, `source_type`, `input_caption`, `input_url`, `media_type`, `verdict_label`, `media_authenticity_score`, `claim_veracity_score`, `confidence`, `sha256_hash`, `thumbnail_url`, `result_json` |
| `report_jobs` | Async SSE pipeline progress state | `job_id`, `created_at`, `updated_at`, `status`, `current_step`, `progress_pct`, `report_id`, `error_message` |
| `radar_items` | Cached trending misinformation & fact-checks | `id`, `external_url` (UNIQUE), `publisher`, `source_kind`, `title`, `claim_text`, `rating_raw`, `threat_category`, `thumbnail_url`, `published_at`, `fetched_at`, `linked_report_id` |
| `media_fingerprints` | Perceptual `dHash` index for near-duplicate tracking | `id`, `report_id`, `frame_index`, `dhash_hex`, `created_at` |
| `ledger_entries` | Append-only SHA-256 hash-chained audit ledger | `seq` (PK), `report_id` (UNIQUE), `media_sha256`, `verdict_stamp`, `prev_hash`, `entry_hash`, `created_at` |
| `reports_fts` | Native SQLite FTS5 full-text search index | `report_id`, `caption`, `ocr_text`, `transcript`, `verdict_stamp`, `source_url`, `source_domain` |

**Tamper-Evident Chain Formula:**  
Each committed report computes:
`entry_hash = SHA-256(f"{seq}|{prev_hash}|{report_id}|{media_sha256}|{verdict_stamp}|{created_at}")`  
Calling `GET /api/ledger/verify` walks `seq ASC` from genesis (`GENESIS_000...`), recomputing every `entry_hash` and verifying `reports.sha256_hash` and `verdict_stamp` match the ledger record.

---

## 6. REST & SSE Endpoints (`backend/app/api/routes.py`)

| Method & Endpoint | Function |
|---|---|
| `GET /api/health` | Runtime diagnostics (CUDA GPU, `ffmpeg`, `c2pa`, `RapidOCR`, Agent-Reach channels, Gemini/FactCheck key flags, radar/report/ledger counts) |
| `GET /api/scraper/doctor` | Agent-Reach channel diagnostics (`web_jina`, `exa_search`, `youtube`, `reddit`, `x_twitter`) with optional `?live=true` connectivity probe |
| `POST /api/analyze` | Submit uploaded image/audio/video/caption job |
| `POST /api/analyze/url` | Submit public web/article/media URL or Chrome Extension capture |
| `GET /api/jobs/{job_id}` & `/events` | Poll job state or stream real-time progress via Server-Sent Events |
| `GET /api/reports` | List/search reports with optional `?q=`, `?verdict=`, `?modality=`, `?limit=` |
| `GET /api/reports/{report_id}` | Retrieve full `AnalysisReport` JSON dossier |
| `GET /api/reports/{report_id}/media` | Stream original playable audio/video artifact |
| `GET /api/reports/{report_id}/proof-card.png` | Generate & return `1200x630` shareable PNG Proof Card |
| `GET /api/reports/{report_id}/dossier.pdf` | Generate & download formal multi-section PDF Casefile Dossier |
| `POST /api/reports/{report_id}/stress-test` | Execute & cache 3-hop real re-compression forward battery |
| `POST /api/compare` | Side-by-side comparison (2 uploaded images or `case_id_a` vs upload B) |
| `PATCH /api/reports/{report_id}/review` | Persist human analyst sign-off (`needs_review` / `verified_by_analyst`) and note in `result_json` without altering `ledger_entries` |
| `GET /api/stats` | Corpus totals, verdict/modality counts, and ledger integrity status |
| `GET /api/ledger` & `/ledger/verify` | View ledger entries and cryptographically audit chain integrity |
| `GET /api/radar`, `POST /api/radar/refresh`, `POST /api/radar/{item_id}/audit` | Query trending threat feed, force RSS/GDELT sync, or one-click audit into full Casefile |

---

## 7. Frontend Routes, Components & Chrome Extension

### Next.js App Router (`frontend/src/`)
- **Layout & Navigation (`app/layout.tsx`, `HeaderNav.tsx`, `SystemStatusPopover.tsx`, `globals.css`):** Persistent 4-workspace top navigation (`New Investigation`, `Case Library` at `/cases`, `Compare Media` at `/compare`, `Live Radar & Watchlists` at `/radar`), clickable `System Status` popover, `ThreatAlertsBadge`, `ThemeToggle`, `#faf9f6` / `#ffffff` / `#e5e2dc` / `#18181b` palette with crisp dark mode, and `Inter` + `JetBrains Mono` typography.
- **Unified Investigation Hub (`app/page.tsx`, `UnifiedInvestigationInput.tsx`, `EntityDisambiguationModal.tsx`):** Single intent-detecting input supporting uploaded media, public URLs, claims, IOCs, or person/organization names with inline Wikidata disambiguation, 3 1-click starter samples, SSE job progress, and compact recent-case links.
- **Case Library (`app/cases/page.tsx`):** Dedicated searchable archive (`FTS5`) covering Casefiles, Entity Target Watch dossiers, Cyber Threat Hunt runs, and cryptographic hash-chain verification.
- **Side-by-Side Comparator (`app/compare/page.tsx`):** Dual-copy forensics view with synchronized `1.0x–4.0x` zoom and drag/pan across Reference A, Copy B, and Pixel Diff Heatmap, plus plain-English change summary cards.
- **Live Radar & Watchlists (`app/radar/page.tsx`):** Unified hub consolidating Trending Fact-Check Radar, 24/7 Watchlists & Alerts, Entity Target Watch, and Link/IOC Cyber Threat Hunt tabs.
- **Standalone Permalink Report (`app/report/[id]/page.tsx`):** Direct shareable permalink for any audited Casefile (`CaseFileView.tsx` + `TabbedCasefileReport.tsx`).
- **Core Interactive UI Components (`src/components/` & `src/components/redesign/`):**
  - `CaseFileView.tsx` & `TabbedCasefileReport.tsx`: 4-tab progressive-disclosure dossier container (`Overview & 6-Agent Synthesis`, `Media Forensics & Visuals`, `Sources, Timeline & Spread`, `Audit Trail & Export`).
  - `DualVerdictHeader.tsx`: Two-dimension assessment header splitting **Media Authenticity** from **Claim & Context Accuracy**, calibration metric tooltips, and actionable Next Steps buttons.
  - `AgentConsensusGrid.tsx`: Horizontal expandable 6-pillar / 6-agent consensus scorecard.
  - `ForensicCompareSlider.tsx`: Interactive before/after forensic slider (`Visual` / `ELA` / `FFT`), WhatsApp `0–3x` forwarding stress test, visual signal bars, and keyframe/audio timelines.
  - `EvidenceTimeline.tsx`: Earliest-appearance vs submission timeline + source reliability filters (`Fact-Check Debunk`, `Primary News`, `Archive / Reference`, `Unverified Social Post`).
  - `AuditExportDrawer.tsx`: 4-stage Chain of Custody pipeline, human analyst sign-off toggle (`PATCH /api/reports/{id}/review`), SHA-256 ledger proof, sanitized forensic receipts, and PDF/PNG/JSON/Compare/Cyber-Hunt actions.
  - `LiveRadarGrid.tsx`, `HeatmapCompareSlider.tsx`, `TimelinePanel.tsx`, `AnalysisProgressCard.tsx`, `VerdictBadge.tsx`: Supporting visual timeline, radar, and SSE progress components.

### Companion Chrome Extension (`extension/`)
- **Manifest V3 (`manifest.json`):** Permissions `contextMenus`, `activeTab`, `scripting`, `tabs`; host access to `http://localhost:8000/*` and `http://127.0.0.1:8000/*`.
- **Context Menu (`background.js`):** Adds *"Verify Deepfake & Context with VeriLens"* on images, videos, audio, selected text, and pages, posting directly to `/api/analyze/url` and opening the live SSE job tab.
- **Popup & DOM Scraper (`popup.html`, `popup.js`, `content.js`):** Extracts active-tab headlines/tweets/OpenGraph captions and large candidate images/videos straight from the browser DOM (bypassing backend scraping walls), uploads blob bytes when accessible, and opens the Casefile UI.

---

## 8. Complete Workspace File Inventory

```text
d:\ceaton\
|-- start-app.bat & start-app.ps1          # One-command launchers for backend (:8000) & frontend (:3000)
|-- .agents/skills.json & .agents/skills/  # Workspace skill manifest & custom/installed skills
|-- skills-collection/                     # Cloned GitHub skill & reference repositories (Gravitas, ECC, gstack, react-frontend-skills, ui-ux-pro-max-skill, motion, Agent-Reach, TruthLens-public, Multi-Agent-Debates-LangGraph, spaCy-entity-linker, etc.)
|-- backend/
|   |-- requirements.txt & pyproject.toml
|   |-- app/main.py & app/api/routes.py
|   |-- app/core/config.py
|   |-- app/db/database.py
|   |-- app/schemas/{analysis.py, cyber.py, investigation.py}
|   |-- app/services/pipeline.py
|   |-- app/services/cyber/{__init__.py, cyber_council.py, hunt_runner.py, infra_intel.py, ioc_parser.py, stix_exporter.py, yara_scanner.py, rules/phishing_lures.yar}
|   |-- app/services/forensics/{av_sync.py, comparator.py, ocr_extractor.py, provenance.py, stress_test.py, visual_signals.py}
|   |-- app/services/investigation/{__init__.py, entity_resolver.py, target_harvester.py, debate_council.py, runner.py}
|   |-- app/services/media/ingestor.py
|   |-- app/services/ml/model_registry.py
|   |-- app/services/radar/feed_sync.py
|   |-- app/services/reports/{dossier_pdf.py, proof_card.py}
|   |-- app/services/scheduler/{__init__.py, watchlist_daemon.py}
|   |-- app/services/scraping/scraper_router.py
|   |-- app/services/scoring/verdict_engine.py
|   |-- app/services/verification/{factcheck.py, gemini_reasoner.py}
|   |-- storage/verilens.db
|   `-- tests/{test_cyber_hunt.py, test_verilens.py}
|-- frontend/
|   |-- package.json, next.config.mjs, tailwind.config.ts, tsconfig.json
|   `-- src/
|       |-- app/{globals.css, layout.tsx, page.tsx, cases/page.tsx, compare/page.tsx, hunt/page.tsx, investigate/page.tsx, radar/page.tsx, report/[id]/page.tsx}
|       |-- components/{AnalysisProgressCard.tsx, AppShell.tsx, BackendHealthBadge.tsx, CaseFileView.tsx, HeaderNav.tsx, HeatmapCompareSlider.tsx, LiveRadarGrid.tsx, MotionProvider.tsx, SystemStatusPopover.tsx, ThemeToggle.tsx, ThreatAlertsBadge.tsx, TimelinePanel.tsx, VerdictBadge.tsx}
|       |-- components/ui/WorkbenchPrimitives.tsx
|       |-- components/redesign/{AgentConsensusGrid.tsx, AuditExportDrawer.tsx, DualVerdictHeader.tsx, EntityDisambiguationModal.tsx, EvidenceTimeline.tsx, ForensicCompareSlider.tsx, TabbedCasefileReport.tsx, UnifiedInvestigationInput.tsx}
|       `-- lib/{api.ts, types.ts}
|-- kaggle/batch_deepfake_eval.py
|-- .github/workflows/feed_sync.yml
`-- extension/
    |-- manifest.json, background.js, content.js, popup.html, popup.js
    `-- icons/{icon16.png, icon48.png, icon128.png}
```

---

## 9. Latest Verification State & Environment Notes

- **Backend Automated Tests (`d:\ceaton\backend\tests\test_verilens.py` & `test_cyber_hunt.py`):** `pytest -v` passed **18 / 18** tests (`34.23s`, 1 warning), covering all core forensic/ledger/OCR/Compare/PDF/Agent-Reach/Target-Watch checks, Cyber Hunt IOC/YARA/STIX/watchlist/face-ROI checks, Gemini invalid-key suppression (`test_gemini_reasoner_hides_key_errors_from_notes`), and analyst review persistence without breaking ledger integrity (`test_analyst_review_endpoint_preserves_ledger`).
- **Frontend Lint & Build:** `npm --prefix d:\ceaton\frontend run lint` passed with zero warnings/errors (`✔ No ESLint warnings or errors`); `npm --prefix d:\ceaton\frontend run build` compiled cleanly in `22.1s` (Next.js 15.5.29: `/` `8.37 kB`, `/_not-found` `993 B`, `/cases` `4.19 kB`, `/compare` `7.34 kB`, `/hunt` `10.1 kB`, `/investigate` `9.67 kB`, `/radar` `6.63 kB`, `/report/[id]` `3.93 kB`).
- **Industrial App Shell Browser & CDP Verification (`http://127.0.0.1:3000`):** Verified via headless Microsoft Edge DevTools Protocol across all 7 routes (`/`, `/cases`, `/compare`, `/radar`, `/investigate`, `/hunt`, `/report/036d07c3-1a6`): strict `375px` mobile viewport reported `scrollWidth === 375` with zero horizontal overflow, dark theme toggle verified visually, and `0` JavaScript runtime exceptions.
- **UX Redesign Live HTTP & API Verification (`http://127.0.0.1:8000` & `http://127.0.0.1:3000`):**
  - Verified `HTTP 200` SSR across `/`, `/cases`, `/compare`, `/radar`, `/investigate`, `/hunt`, and `/report/<id>` with all 4 navigation labels present (`New Investigation`, `Case Library`, `Compare Media`, `Live Radar & Watchlists`).
  - Verified `PATCH /api/reports/7bf7d077-bbb/review` roundtrip persisted `analyst_status` and `analyst_note` cleanly while keeping `GET /api/ledger/verify` valid.
  - Verified fresh YouTube audit `036d07c3-1a6` (`Me at the zoo`): `processing_notes` had zero `GEMINI_API_KEY` or raw invalid-key leaks, `GET /api/health` cleanly reported `gemini_key_invalid: True` to `SystemStatusPopover`, `SSR /report/036d07c3-1a6` returned `200`, and `GET /api/ledger/verify` verified `valid: True` (`checked_entries: 9`).
- **Live End-to-End API Smoke Verification (`http://127.0.0.1:8000`):**
  - Core pipeline checks: Verified `GET /api/health`, `GET /api/stats`, `GET /api/scraper/doctor?live=true` (`web_jina` & `exa_search` `live_ok: True`), `POST /api/radar/refresh` (`fetched_total: 69`, `errors: []`, `10` `Unverified Viral Signal` items badged `"Needs Audit"`), live X/Twitter post ingestion (`7f7c00d3-7c0`, `fxtwitter_public_api`), live YouTube clip + WebVTT transcript extraction (`7bf7d077-bbb`, `agent_reach_youtube`, sources across `exa`, `rss`, `reddit`, `wayback`, `wikipedia`), `GET /api/reports/{id}/dossier.pdf` (`298,896` bytes & `23,651` bytes), `POST /api/compare`, live `RapidOCR` upload (`49966008-2c1`), perceptual near-duplicate matching (`5bd57a87-d55`), FTS5 search (`q=FLOOD`), and `GET /api/ledger/verify`.
  - Target Watch (`/investigate`) checks: Verified `GET /api/investigate/disambiguate` separating `"Michael Jordan"` into `Q41421` (`Michael Jordan`, `American basketball player and businessman (born 1963)`, `jumpman23`), `Q3308007` (`Michael B. Jordan`, `American actor (born 1987)`, `michaelb4jordan`), and `Q3308285` (`Michael I. Jordan`, `American computer scientist, University of California, Berkeley`) alongside `Q6831716`, `Q6831719`, and `Q1928047`, and resolving `"Rahul Gandhi"` (`Q10218`, `Rahul Gandhi`, `Indian politician (1970-present)`, `RahulGandhi`, confidence `1.0`). Verified live investigation job `0ec17cc1-7c4a-46c4-878f-261d2a127d20` producing `21` entity-verified items (`0` rejected homonyms, `3` suspected deepfakes, `5` unverified viral, `13` verified reporting) across `16` unique creators (`5` flagged misinfo creators; top creators including `r/india`, `BoomLive`, `newschecker.in`, `Khadeeja Saniyya`, and `r/IndianModerate`), `6` agent cards, `11` debate turns across rounds `[1, 2, 3]`, final verdict `Targeted Deepfake & Disinformation Activity` (`82.0`, `evidence_deterministic` mode), and persisted archive lookup (`SAVED_LIST_COUNT: 1`).
  - Cyber Hunt (`/hunt`) & 24/7 Watchlist checks: Verified `GET /api/health` (`scheduler_active: True`), `GET /api/cyber/doctor` (`8` keyless providers ready), live `POST /api/cyber/sync` syncing `300` OpenPhish URLs and `1,825` CISA KEV CVEs (`errors: []`), live `POST /api/hunt/run` (`0cc06139-7646-43f3-aac9-59f3bd0afa9c`: `example.com` `11442`d RDAP age, `22` resolving `dnstwist` typosquats, YARA `Phishing_Urgency_Credential_Lure`, `urlscan.io` `ok (5 public scans, 0 malicious)`, `6` Cyber Council agents, `9` debate turns, verdict `Suspicious Infrastructure & Lure Posture` at `Risk 47.0/100`), strict `stix2.parse` verification (`13` STIX 2.1 objects), and HTTP `200` SSR response on `http://127.0.0.1:3000/hunt`.
- **Live UI Browser Check Note:** Automated interactive browser verification of `/`, `/compare`, `/investigate`, and `/hunt` did not execute because navigation/click tools were disabled on `chrome_devtools` in the subagent context; both servers remain running locally for interactive use at `http://localhost:3000` and `http://127.0.0.1:8000`.
- **Optional Cloud Keys:** Local GPU deepfake classification, tight face-ROI cropping, saliency heatmaps, ELA, 2D FFT, C2PA, RapidOCR, QR decoding, Whisper transcription, GDELT/Wikipedia/Commons/Wayback/Wikidata lookups, 8 RSS feeds, `RDAP`/`crt.sh`/`BGPView`/`Shodan InternetDB`/`CISA KEV`/`EPSS`/`OpenPhish`/`urlscan.io` search/`dnstwist`/`YARA`/`STIX 2.1`, `APScheduler` watchlists, PDF dossier generation, comparison diffing, hash ledger, and `evidence_deterministic` 6-agent debates operate without cloud keys. Configuring valid `GEMINI_API_KEY`, `FACTCHECK_API_KEY`, `URLSCAN_API_KEY`, `ABUSECH_AUTH_KEY`, `OTX_API_KEY`, `VT_API_KEY`, `GREYNOISE_API_KEY`, `ABUSEIPDB_API_KEY`, or `WATCHLIST_WEBHOOK_URL` values in `backend/.env` activates the corresponding optional enhancements.

---

## 10. Target Watch (`/investigate`): Entity Disambiguation, Live Harvesting & 6-Agent LangGraph Debate

To support keyword/person investigations (such as ambiguous political or public-figure names), prevent same-name collisions, quantify fake-content creators across platforms, and synthesize a structured multi-agent verdict:

- **Reference Patterns Integrated (`d:\ceaton\skills-collection\`):**
  - `Zyxac24/TruthLens-public`
  - `NishantkSingh0/Multi-Agent-Debates-LangGraph`
  - `egerber/spaCy-entity-linker`
- **Wikidata Entity Disambiguation & Homonym Gate (`backend/app/services/investigation/entity_resolver.py`):**
  - `search_entity_candidates` and `resolve_locked_entity` query Wikidata (`wbsearchentities` + `wbgetentities` for properties `P31`, `P106`, `P39`, `P27`, `P102`, `P2002`, and `enwiki`) plus Wikipedia REST thumbnails to present exact candidate cards and lock an entity `QID`.
  - `build_anchored_queries` constructs disambiguated queries using locked occupation/office/party/handle anchors, while `score_post_entity_relevance` filters out homonyms post-scrape.
- **Multi-Platform Harvester & Creator Attribution (`backend/app/services/investigation/target_harvester.py`):**
  - `harvest_target_evidence` runs parallel sweeps across Agent-Reach (`Exa`, `Reddit`, `YouTube`, `xreach`/X), `Google Fact Check`, `GDELT`, `Google News RSS`, and local `radar_items`, optionally scans visual thumbnails with deepfake ML, classifies each item via `_classify_harvested_item` (`Debunked / False Claim`, `Suspected Synthetic / Deepfake Media`, `Unverified Viral / Misleading Narrative`, `Verified / Primary Reporting`), builds per-creator/platform breakdowns (`CreatorBreakdown`, `MisinformationSummaryCounts`), and runs copypasta + shared-ASN/RDAP domain-age clustering.
- **LangGraph 6-Agent Debate Council (`backend/app/services/investigation/debate_council.py`):**
  - Compiled `langgraph==1.3.2` `StateGraph(DebateGraphState)` (`_COMPILED_COUNCIL`, entry point `run_six_agent_debate`).
  - **Round 1 Parallel Analysis:** `forensic_analyst`, `factcheck_investigator`, `network_tracker`, `adversarial_skeptic`, and `context_defender` evaluate the evidence from distinct angles and log independent `AgentAnalysisCard` findings.
  - **Round 2 Cross-Examination & Round 3 Judgment:** `round2_debate` records structured inter-agent arguments/rebuttals before `arbiter_judge` issues the adjudicated verdict, score, executive summary, and dissenting notes. Automatically runs in `llm_backed` mode (`gemini-2.5-flash`) when a valid key is available, falling back cleanly to `evidence_deterministic` synthesis otherwise.
- **Persistence, API & Frontend (`runner.py`, `database.py`, `routes.py`, `frontend/src/app/investigate/page.tsx`):**
  - Stored in the SQLite `investigations` table (`idx_inv_created_at`; `save_investigation`, `get_investigation`, `list_investigations`) and exposed via `GET /api/investigate/disambiguate`, `POST /api/investigate/start`, `GET /api/investigations`, and `GET /api/investigations/{inv_id}`.
  - The `/investigate` page (`Target watch` in `layout.tsx`) provides search + optional context anchor inputs, Fast vs. Deep+ML sweep selection, Wikidata candidate picker cards, SSE progress tracking, archived dossiers, homonym-exclusion badge, 5 KPI counters, Top Flagged Creators table, 6-Agent Council cards grid, Round 1/2/3 transcript filters, Dissenting Notes, Harvested Posts filters, one-click `Monitor Target 24/7`, and `Deep Audit in Casefile` handoff.

---

## 11. Cyber Threat Hunt (`/hunt`), 24/7 Watchlists, STIX 2.1 & Forensic Precision Upgrades

- **Modular Cyber Hunt Engine (`backend/app/services/cyber/` & `backend/app/schemas/cyber.py`):**
  - **`ioc_parser.py`:** Refangs and extracts obfuscated URLs, domains, IPv4/IPv6, MD5/SHA-256 hashes, emails (`iocextract`), CVEs, BTC/ETH/TRON crypto wallets, plus OpenCV `cv2.QRCodeDetector` + RapidOCR payloads from uploaded screenshots/memes.
  - **`infra_intel.py`:** Runs SQLite TTL-cached lookups (`ioc_cache`) across `dnspython` (A, MX, SPF, DMARC), `rdap.org` (domain creation age & registrar), `crt.sh` (CT subdomains), `api.bgpview.io` (ASN & prefix ownership), `internetdb.shodan.io` (ports, hostnames, tags, CVEs), synced local **CISA KEV** & **OpenPhish Community** feeds, `FIRST EPSS`, `urlscan.io` public search, and bounded `dnstwist.Fuzzer` permutations, with graceful optional keyed enrichers (`ABUSECH_AUTH_KEY`, `OTX_API_KEY`, `VT_API_KEY` with 4/min token-bucket lock, `GREYNOISE_API_KEY`, `ABUSEIPDB_API_KEY`).
  - **`yara_scanner.py` & `rules/phishing_lures.yar`:** Scans lure text and scripts using `yara-python==4.5.4`.
  - **`stix_exporter.py`:** Generates OpenCTI/MISP-compatible STIX 2.1 JSON Bundles (`/api/hunts/{id}/stix.json`) via `stix2==3.0.2`.
  - **`cyber_council.py` & `hunt_runner.py`:** 6-agent LangGraph Cyber Threat Council (`payload_yara`, `threat_intel`, `infra_tracker`, `redteam_prosecutor`, `fp_defender`, `arbiter_judge`) persisted in `cyber_hunts`.
- **24/7 Watchlist Daemon vs. Kaggle Batch Worker (`watchlist_daemon.py`, `kaggle/batch_deepfake_eval.py`, `.github/workflows/feed_sync.yml`):**
  - FastAPI [`main.py`](file:///d:/ceaton/backend/app/main.py) starts an in-process `APScheduler` `BackgroundScheduler` refreshing CISA KEV + OpenPhish + Radar feeds every 6h and sweeping `watchlists` (`target_qid` / `domain_brand`) every 15m to create `threat_alerts` and fire optional `WATCHLIST_WEBHOOK_URL` webhooks.
  - `kaggle/batch_deepfake_eval.py` provides the Kaggle T4 GPU batch threshold-calibration template designed around Kaggle's `<=12h` Commit / `~30h/week` GPU quotas, while `.github/workflows/feed_sync.yml` mirrors KEV/OpenPhish snapshots on GitHub Actions every 6 hours.
- **Forensic Precision Upgrades (`model_registry.py`, `pipeline.py`):**
  - Added tight +25%-margin frontal face cropping (`_detect_face_crops`) inside `ModelRegistry.analyze_image` (`face_crop_probability`, `faces_detected`) and `R-QR` embedded IOC receipts in `pipeline.py` with direct pivot links to `/hunt`.

---

## 12. UX Architecture Redesign (`DualVerdictHeader`, 4-Workspace Nav & 4-Tab Casefile)

- **4-Workspace Navigation & System Health Isolation (`HeaderNav.tsx`, `SystemStatusPopover.tsx`, `gemini_reasoner.py`, `routes.py`):**
  - Consolidated the top navigation into **New Investigation (`/`), Case Library (`/cases`), Compare Media (`/compare`), and Live Radar & Watchlists (`/radar`)**, with GPU/tool/feed/ledger diagnostics and `gemini_key_invalid` telemetry tucked into the clickable **System Status** header popover instead of public Casefile `processing_notes`.
- **Unified Investigation Intake (`UnifiedInvestigationInput.tsx`, `EntityDisambiguationModal.tsx`):**
  - Replaces multi-form ambiguity with automatic intent detection (`media`, `url`, `ioc`, `person_or_claim`), inline Wikidata entity resolution, optional claim prompt + `Skip — check media authenticity only`, and 3 starter samples.
- **Two-Dimension Assessment & Tabbed Dossiers (`DualVerdictHeader.tsx`, `TabbedCasefileReport.tsx`, `database.py`):**
  - Separates **Card A · Media Authenticity** from **Card B · Claim & Context Accuracy**, includes human-friendly calibration metric tooltips + Next Steps CTA buttons, and groups evidence into 4 tabs (**Overview & 6-Agent Synthesis**, **Media Forensics & Visuals**, **Sources, Timeline & Spread**, and **Audit Trail & Export**) with persistent `PATCH /api/reports/{report_id}/review` analyst sign-off.

---

## 13. Industrial App Shell & Cross-Route Visual Consistency (`AppShell.tsx`, `WorkbenchPrimitives.tsx`)

- **Fixed Sidebar Rail & Command Bar (`AppShell.tsx`, `HeaderNav.tsx`):** Unified all routes under one enterprise layout (`236px` navigation rail, collapsible `< lg` mobile drawer, top breadcrumb, global saved-dossier search bar, `ThreatAlertsBadge`, `SystemStatusPopover`, and `ThemeToggle`).
- **Shared Primitive Tokens & Bug Fixes:** Standardized `PageHeader`, `MetricTile`, `StatusPill`, `SegmentedTabs`, and `parseSubmittedContext`; eliminated `0%` consistent-context confidence inversion, `.env` variable hints in `/hunt`, dense/table view with thumbnail previews & `?id=` deep links in `/cases`, and mobile `375px` horizontal overflow across every route.

---

## 14. Minimalist Precision UI/UX Redesign (`DESIGN.md` / Figma Tokens / Zero-Demo Workspace)

- **Stitch & Figma Design Specifications (`d:\ceaton\design-system\casefile\`):**
  - Replaced decorative neon/glow styling with grounded **Vercel + Linear + Minimalist** tokens in [`DESIGN.md`](file:///d:/ceaton/design-system/casefile/DESIGN.md) and W3C DTCG [`figma-tokens.json`](file:///d:/ceaton/design-system/casefile/figma-tokens.json): `#FAFAFA` / `#FFFFFF` Daylight Studio default + `#0A0A0B` / `#121214` Monochrome Noir Dark toggle, `1px` hairline structural borders, and crisp `Geist` + `Geist Mono` typography ([`layout.tsx`](file:///d:/ceaton/frontend/src/app/layout.tsx), [`globals.css`](file:///d:/ceaton/frontend/src/app/globals.css)).
- **Removal of Demo Presets & Decorative Clutter:**
  - Deleted the AI shield hero illustration, orbiting tiles, marketing eyebrow pills, Chrome promotion banner, and starter demo sample buttons (`Quick samples`, `Load Phishing Sample`) across [`UnifiedInvestigationInput.tsx`](file:///d:/ceaton/frontend/src/components/redesign/UnifiedInvestigationInput.tsx), [`page.tsx`](file:///d:/ceaton/frontend/src/app/page.tsx), and [`hunt/page.tsx`](file:///d:/ceaton/frontend/src/app/hunt/page.tsx).
  - Compacted recent items into a clean list ([`RecentInvestigationsStrip.tsx`](file:///d:/ceaton/frontend/src/components/redesign/RecentInvestigationsStrip.tsx)) and eliminated oversized hatched placeholders for text-only dossiers in [`TabbedCasefileReport.tsx`](file:///d:/ceaton/frontend/src/components/redesign/TabbedCasefileReport.tsx), bringing `/` First Load JS down to `8.2 kB / 133 kB`.
- **Minimal Navigation & Workspace Shell ([`AppShell.tsx`](file:///d:/ceaton/frontend/src/components/AppShell.tsx), [`HeaderNav.tsx`](file:///d:/ceaton/frontend/src/components/HeaderNav.tsx), [`UtilityModals.tsx`](file:///d:/ceaton/frontend/src/components/UtilityModals.tsx)):**
  - Streamlined the sidebar (`216px` rail: `Investigate`, `Cases`, `Compare`, `Radar`, `Entities`, `Threat Hunt`, plus utility dialogs `Extension & docs`, `Settings`, `Audit ledger`) and `48px` top command bar (`Ctrl+K` dossier search, `SystemStatusPopover`, `ThreatAlertsBadge`, and `ThemeToggle`).
- **Latest Verification Results:**
  - `npm --prefix d:\ceaton\frontend run lint` (`✔ No ESLint warnings or errors`) and `npm --prefix d:\ceaton\frontend run build` (`✓ Compiled successfully`, `9/9` routes: `/` `8.2 kB`, `/cases` `6.95 kB`, `/compare` `7.32 kB`, `/hunt` `7.46 kB`, `/investigate` `7.23 kB`, `/radar` `9.33 kB`, `/report/[id]` `896 B`).
  - Headless Edge CDP verification passed across Light default, Dark Noir toggle, `/cases`, `/hunt`, and `375px` mobile viewports (`sw: 375, cw: 375` across all 7 routes, `CONSOLE_EXCEPTIONS: 0 []`).
