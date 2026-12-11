# Casefile (VeriLens)

Casefile is a local-first verification and threat-hunting application for images, audio clips, videos, web links, public-figure rumors, and phishing indicators.

Instead of printing an uncalibrated fake/real label, every audit computes provenance records, signal disagreement scores, compression stress tests, and external fact-checks in a reproducible dossier.

## Core Modules

- **New Investigation (`/`):** Unified intake hub for uploaded images, videos, audio clips, URLs, person/organization names (inline Wikidata entity resolver), claims, and IOCs. Computes Content Credentials (C2PA), EXIF/ffprobe dates, compression and frequency maps, tight face-crop deepfake ML scores, windowed audio spoof timelines, offline OCR/QR extraction, 3-hop forwarding stress tests, Dual-Axis Verdicts, 4-tab Casefile dossiers, SHA-256 hash-chained ledger proofs, PNG proof cards, and PDF dossiers.
- **Case Library (`/cases`):** Full searchable archive of Casefile dossiers (`FTS5`), Target Watch entity sweeps, and Cyber Hunt dossiers with verdict filters and cryptographic ledger verification.
- **Compare Media (`/compare`):** Synchronized zoom/pan (`1.0x–4.0x`) side-by-side structural similarity, 64-bit perceptual distance, diff heatmap, plain-English delta summary, and forensic score shift between an original image and a suspect copy.
- **Live Radar & Watchlists (`/radar`):** Unified trending fact-check radar, 24/7 APScheduler watchlists & threat alerts, inline Entity Target Watch (`/investigate`), and Link/IOC Cyber Threat Hunt (`/hunt` with `RDAP`, `crt.sh`, `BGPView`, `Shodan InternetDB`, `CISA KEV`, `EPSS`, `OpenPhish`, `YARA`, `dnstwist`, and STIX 2.1 bundle export).
- **Chrome Extension (`extension/`):** Manifest V3 context menu and popup scanner for pages behind social logins.

## Quick Start

### 1. Backend

```powershell
cd d:\ceaton\backend
copy .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

All keyless forensic pipelines, `RDAP`/`crt.sh`/`BGPView`/`Shodan InternetDB`/`CISA KEV`/`OpenPhish` checks, and `evidence_deterministic` 6-agent panels run without cloud keys. Add `GEMINI_API_KEY`, `FACTCHECK_API_KEY`, or optional threat-intel keys to `backend\.env` to enable cloud search grounding and keyed lookups.

### 2. Frontend

```powershell
cd d:\ceaton\frontend
npm install
npm run build
npm run start
```

Open [http://localhost:3000](http://localhost:3000).

### 3. Tests

```powershell
cd d:\ceaton\backend
.\.venv\Scripts\python.exe -m pytest -v
```
