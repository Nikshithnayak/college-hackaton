"use client";

import type { ReactNode } from "react";

export type SemanticTone = "ok" | "warn" | "danger" | "info" | "neutral";

export function BrandMark({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className={className}>
      <rect x="3" y="3" width="18" height="18" rx="4" stroke="currentColor" strokeWidth="1.75" />
      <path d="M8 9.5h8M8 14.5h4.5" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
      <circle cx="15.5" cy="14.5" r="1.5" fill="currentColor" />
    </svg>
  );
}

export function toneClasses(tone: SemanticTone): string {
  if (tone === "ok") {
    return "border-[var(--grn)]/25 text-[var(--grn)] bg-[var(--grn-soft)]";
  }
  if (tone === "danger") {
    return "border-[var(--red)]/25 text-[var(--red)] bg-[var(--red-soft)]";
  }
  if (tone === "warn") {
    return "border-[var(--amb)]/25 text-[var(--amb)] bg-[var(--amb-soft)]";
  }
  if (tone === "info") {
    return "border-[var(--acc)]/25 text-[var(--acc)] bg-[var(--acc-soft)]";
  }
  return "border-[var(--bd)] text-[var(--mut)] bg-[var(--sub)]";
}

export function StatusPill({
  tone = "neutral",
  children,
  className = ""
}: {
  tone?: SemanticTone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium leading-tight ${toneClasses(
        tone
      )} ${className}`}
    >
      {children}
    </span>
  );
}

export function PageHeader({
  eyebrow,
  title,
  description,
  actions
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3 border-b border-[var(--bd)] pb-4">
      <div className="min-w-0 space-y-1">
        {eyebrow && (
          <div className="case-mono text-[11px] font-medium text-[var(--mut)] tracking-wide">
            {eyebrow}
          </div>
        )}
        <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-[var(--fg)] m-0 leading-snug">
          {title}
        </h1>
        {description && (
          <p className="text-sm text-[var(--mut)] m-0 max-w-[680px] leading-relaxed">
            {description}
          </p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
    </div>
  );
}

export function MetricTile({
  label,
  value,
  sub,
  tone = "neutral"
}: {
  label: string;
  value: string | number;
  sub?: string;
  tone?: SemanticTone;
}) {
  const valColor =
    tone === "danger"
      ? "text-[var(--red)]"
      : tone === "warn"
      ? "text-[var(--amb)]"
      : tone === "ok"
      ? "text-[var(--grn)]"
      : tone === "info"
      ? "text-[var(--acc)]"
      : "text-[var(--fg)]";

  return (
    <div className="case-card p-3.5 min-w-0">
      <div className="text-xs font-medium text-[var(--mut)] truncate">{label}</div>
      <div className={`case-mono text-xl sm:text-2xl font-semibold mt-1 tabular-nums ${valColor}`}>
        {value}
      </div>
      {sub && <div className="case-mono text-[11px] text-[var(--mut)] mt-0.5 truncate">{sub}</div>}
    </div>
  );
}

export interface TabOption<T extends string> {
  id: T;
  label: string;
  count?: number;
  icon?: ReactNode;
}

export function SegmentedTabs<T extends string>({
  tabs,
  activeTab,
  onChange,
  ariaLabel
}: {
  tabs: Array<TabOption<T>>;
  activeTab: T;
  onChange: (id: T) => void;
  ariaLabel: string;
}) {
  function onKeyDown(e: React.KeyboardEvent, idx: number) {
    if (e.key === "ArrowRight") {
      onChange(tabs[(idx + 1) % tabs.length].id);
    } else if (e.key === "ArrowLeft") {
      onChange(tabs[(idx - 1 + tabs.length) % tabs.length].id);
    }
  }

  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className="flex flex-wrap items-center gap-1 border-b border-[var(--bd)] pb-2.5"
    >
      {tabs.map((t, idx) => {
        const active = activeTab === t.id;
        return (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(t.id)}
            onKeyDown={(e) => onKeyDown(e, idx)}
            className={`cursor-pointer inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              active
                ? "bg-[var(--ink)] text-[var(--bg)]"
                : "text-[var(--mut)] hover:text-[var(--fg)] hover:bg-[var(--sub)]"
            }`}
          >
            {t.icon}
            <span>{t.label}</span>
            {t.count !== undefined && (
              <span
                className={`case-mono text-[11px] tabular-nums ${
                  active ? "opacity-80" : "text-[var(--mut)]"
                }`}
              >
                {t.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

export function parseSubmittedContext(raw?: string | null): {
  primaryClaim: string;
  platformNote: string | null;
  extractedTranscriptSnippet: string | null;
} {
  if (!raw || !raw.trim()) {
    return { primaryClaim: "", platformNote: null, extractedTranscriptSnippet: null };
  }
  let working = raw.trim();
  let extractedTranscriptSnippet: string | null = null;
  let platformNote: string | null = null;

  const transcriptIdx = working.indexOf("Transcript:");
  if (transcriptIdx !== -1) {
    extractedTranscriptSnippet = working.slice(transcriptIdx + "Transcript:".length).trim();
    working = working.slice(0, transcriptIdx).trim();
  }

  const channelIdx = working.indexOf("Channel:");
  if (channelIdx !== -1) {
    const channelPart = working.slice(channelIdx).trim();
    const match = channelPart.match(/^Channel:\s*([^\s/|]+(?:\s+[^\s/|]+)?)/i);
    platformNote = match ? `Channel: ${match[1].trim()}` : channelPart.slice(0, 48).trim();
    working = working.slice(0, channelIdx).trim();
  }

  working = working
    .replace(/\b00:00\b.*$/i, "")
    .replace(/https?:\/\/\S+/gi, "")
    .replace(/\s+/g, " ")
    .trim();

  if (working.length > 180) {
    working = `${working.slice(0, 177).trim()}...`;
  }

  return {
    primaryClaim: working,
    platformNote,
    extractedTranscriptSnippet
  };
}

export function formatShortDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

export function getScoreRate(
  score?: number | null,
  scale: "100" | "1" = "100"
): {
  pct: number | null;
  label: string;
  tone: SemanticTone;
  barClass: string;
} {
  if (score === null || score === undefined || Number.isNaN(score)) {
    return { pct: null, label: "N/A", tone: "neutral", barClass: "bg-[var(--bd-strong)]" };
  }
  const rawPct = scale === "1" ? score * 100 : score;
  const pct = Math.max(0, Math.min(100, Math.round(rawPct)));
  if (pct >= 72) {
    return { pct, label: "HIGH RATE", tone: "danger", barClass: "bg-[var(--red)]" };
  }
  if (pct >= 45) {
    return { pct, label: "MEDIUM RATE", tone: "warn", barClass: "bg-[var(--amb)]" };
  }
  return { pct, label: "LOW RATE", tone: "ok", barClass: "bg-[var(--grn)]" };
}

export function toShortCaption(raw?: string | null, maxLen = 120): string {
  if (!raw || !raw.trim()) return "";
  const cleaned = raw
    .replace(/\bObserved cues:.*$/i, "")
    .replace(/\s+/g, " ")
    .trim();
  if (cleaned.length <= maxLen) return cleaned;
  const firstSentence = cleaned.split(/(?<=[.!?])\s+/)[0] || cleaned;
  if (firstSentence.length <= maxLen) return firstSentence;
  const cut = firstSentence.slice(0, maxLen - 1);
  const lastSpace = cut.lastIndexOf(" ");
  const safe = lastSpace > Math.floor(maxLen * 0.6) ? cut.slice(0, lastSpace) : cut;
  return `${safe.trim()}...`;
}
