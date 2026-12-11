# Casefile — Minimalist Forensics Design System (`DESIGN.md`)

**Style Alignment:** Precision Studio Daylight (`light`, Default) + Monochrome Noir (`dark` Toggle)  
**Grounded Stitch System References:** `vercel` + `linear-app` + `minimal` + `minimalist-skill`  
**Anti-AI Discipline:** Zero gradients, zero glassmorphism glows, zero clipart hero banners, zero sample/demo presets.

---

## 1. Visual Theme & Restraint

### Light Mode (Default Studio Porcelain)
- **Canvas Background (`--bg`):** `#FAFAFA`
- **Navigation Rail (`--rail`):** `#F4F4F5`
- **Primary Surface / Card (`--card`):** `#FFFFFF` with `1px solid #E4E4E7` hairline border
- **Secondary Inset Surface (`--sub`):** `#F4F4F5`
- **Borders (`--bd`, `--bd-strong`):** `#E4E4E7`, `#D4D4D8`
- **Ink (`--fg`, `--fg-sec`, `--mut`):** `#171717`, `#3F3F46`, `#71717A`
- **Primary Action Fill (`--ink`):** `#171717` (Text `#FFFFFF`, solid, zero gradient, zero shadow glow)
- **Technical Focus Accent (`--acc`):** `#0A72EF` (Used sparingly for input focus rings and subtle links)
- **Semantic Muted Status Tones:**
  - Verified / Authentic (`--grn`): Text `#15803D`, Surface `#EDF3EC`, Border `#BBF7D0`
  - Caution / Uncertain (`--amb`): Text `#A16207`, Surface `#FEF9C3`, Border `#FDE68A`
  - Flagged / Refuted (`--red`): Text `#B91C1C`, Surface `#FEE2E2`, Border `#FECACA`

### Dark Mode (Monochrome Obsidian via `[data-theme="dark"]`)
- **Canvas (`--bg`):** `#0A0A0B`
- **Navigation Rail (`--rail`):** `#0D0D0F`
- **Card (`--card`):** `#121214`
- **Inset (`--sub`):** `#18181B`
- **Borders (`--bd`, `--bd-strong`):** `rgba(255, 255, 255, 0.09)`, `rgba(255, 255, 255, 0.17)`
- **Ink (`--fg`, `--fg-sec`, `--mut`):** `#F4F4F5`, `#D4D4D8`, `#A1A1AA`
- **Primary Action Fill (`--ink`):** `#F4F4F5` (Text `#09090B`)

---

## 2. Typography
- **UI & Headings:** `Geist` (`letter-spacing: -0.025em` on headings, weight `500`/`600`, strict sentence case)
- **Telemetry & Hashes:** `Geist Mono` (`tabular-nums`, ligatures enabled, strictly for IDs, timestamps, SHA-256 digests, scores, and `<kbd>` hints)

---

## 3. Spatial Hierarchy & Interactive Restraint
- **Left Fixed Sidebar (`216px` desktop, slide-over drawer `< lg`):** Flat workspace navigation (`Investigate`, `Cases`, `Compare`, `Radar`, `Entities`, `Threat Hunt`), subtle utility row (`Settings`, `Documentation`, `Extension`), and single footer ledger status line.
- **Top Bar (`48px`):** Compact `⌘K`/`Ctrl+K` dossier search input alongside quiet `Ready` telemetry status button, alert indicator, and theme toggle.
- **Primary Workspace (`/`):** Direct entry composer (`New investigation`) with inline file drop/upload, URL/claim/entity/IOC detection, crisp Recent Dossiers list rows, and expandable 4-Tab Casefile Inspector directly below — zero marketing fluff, zero demo presets.
