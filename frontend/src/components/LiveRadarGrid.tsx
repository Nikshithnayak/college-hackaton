"use client";

import { useEffect, useState } from "react";
import { Clock, ExternalLink, Loader2, Radio, RefreshCw, SearchCheck } from "lucide-react";
import { StatusPill, formatShortDate } from "@/components/ui/WorkbenchPrimitives";
import { auditRadarItem, fetchRadarFeed, refreshRadarFeed } from "@/lib/api";
import type { RadarItem } from "@/lib/types";

const CATEGORIES = [
  "All",
  "Unverified Viral Signal",
  "Out-of-Context Media",
  "AI Image",
  "Voice / Video Deepfake",
  "Viral Claim"
];

export function LiveRadarGrid({
  onJobStarted,
  onSelectReport
}: {
  onJobStarted: (jobId: string) => void;
  onSelectReport: (reportId: string) => void;
}) {
  const [category, setCategory] = useState<string>("All");
  const [items, setItems] = useState<RadarItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [auditingId, setAuditingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchRadarFeed(category)
      .then((data) => {
        if (active) {
          setItems(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load threat radar.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [category]);

  async function handleRefresh() {
    setRefreshing(true);
    setError(null);
    try {
      const res = await refreshRadarFeed();
      setItems(category === "All" ? res.items : res.items.filter((i) => i.threat_category === category));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to sync live fact-check feeds.");
    } finally {
      setRefreshing(false);
    }
  }

  async function handleAudit(item: RadarItem) {
    if (item.linked_report_id) {
      onSelectReport(item.linked_report_id);
      return;
    }
    setAuditingId(item.id);
    setError(null);
    try {
      const res = await auditRadarItem(item.id);
      if (res.already_audited) {
        onSelectReport(res.report_id);
      } else if (res.job_id) {
        onJobStarted(res.job_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start audit.");
      setAuditingId(null);
    }
  }

  const latestSynced = items[0]?.fetched_at
    ? new Date(items[0].fetched_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : null;

  return (
    <section className="space-y-4 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter radar category">
          {CATEGORIES.map((cat) => (
            <button
              key={cat}
              type="button"
              aria-pressed={category === cat}
              onClick={() => setCategory(cat)}
              className={`cursor-pointer rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                category === cat
                  ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                  : "border-[var(--bd)] bg-[var(--card)] text-[var(--mut)] hover:text-[var(--fg)] hover:border-[var(--bd-strong)]"
              }`}
            >
              {cat === "Unverified Viral Signal" ? "Needs Review" : cat}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {latestSynced && (
            <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--card)] px-2.5 py-1 text-[11px] text-[var(--mut)]">
              <Clock className="h-3 w-3 text-[var(--grn)]" aria-hidden="true" />
              Synced {latestSynced} · {items.length} shown
            </span>
          )}
          <button
            type="button"
            onClick={handleRefresh}
            disabled={refreshing}
            className="cursor-pointer inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--bd-strong)] disabled:opacity-50 transition-colors"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} aria-hidden="true" />
            {refreshing ? "Syncing" : "Refresh Feeds"}
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="case-card border-[var(--red)] p-3 text-xs text-[var(--red)]">
          {error}
        </div>
      )}

      {loading ? (
        <div className="case-card p-6 flex items-center gap-2 text-xs text-[var(--mut)]">
          <Loader2 className="h-4 w-4 animate-spin text-[var(--acc)]" />
          Loading latest fact-checks and viral claims...
        </div>
      ) : items.length === 0 ? (
        <div className="case-card p-6 text-center text-sm text-[var(--mut)]">
          No cached radar entries in this category yet. Click <strong>Refresh Feeds</strong> to sync live sources.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
          {items.map((item) => {
            const needsReview =
              item.threat_category === "Unverified Viral Signal" || item.rating_raw === "Needs Audit";
            return (
              <article
                key={item.id}
                className="case-card flex flex-col justify-between overflow-hidden min-w-0"
              >
                <div className="min-w-0">
                  {item.thumbnail_url ? (
                    <div className="h-36 w-full overflow-hidden border-b border-[var(--bd)] bg-black/5">
                      <img
                        src={item.thumbnail_url}
                        alt={item.title}
                        referrerPolicy="no-referrer"
                        onError={(e) => {
                          (e.currentTarget.parentElement as HTMLElement).style.display = "none";
                        }}
                        className="h-full w-full object-cover"
                      />
                    </div>
                  ) : (
                    <div className="h-14 px-4 border-b border-[var(--bd)] bg-[var(--sub)] flex items-center justify-between text-xs text-[var(--mut)]">
                      <span className="inline-flex items-center gap-1.5 font-medium truncate">
                        <Radio className="h-3.5 w-3.5 text-[var(--acc)] shrink-0" aria-hidden="true" />
                        {item.publisher}
                      </span>
                      <span className="case-mono text-[11px] shrink-0">
                        {formatShortDate(item.published_at || item.fetched_at)}
                      </span>
                    </div>
                  )}

                  <div className="p-4 space-y-2 min-w-0">
                    <div className="flex items-center justify-between gap-2 text-[11px]">
                      <StatusPill tone={needsReview ? "info" : "warn"}>
                        {needsReview ? "Needs review" : item.threat_category}
                      </StatusPill>
                      <span className="text-[var(--mut)] truncate max-w-[140px]">{item.publisher}</span>
                    </div>

                    <h2 className="text-sm font-semibold text-[var(--fg)] line-clamp-2 leading-snug m-0">
                      {item.title}
                    </h2>

                    {item.claim_text && (
                      <p className="text-xs text-[var(--mut)] line-clamp-2 m-0 leading-relaxed">
                        {item.claim_text}
                      </p>
                    )}
                  </div>
                </div>

                <div className="px-4 py-2.5 border-t border-[var(--bd)] bg-[var(--sub)]/50 flex items-center justify-between gap-2 text-xs">
                  <a
                    href={item.external_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 font-medium text-[var(--acc)] hover:underline"
                  >
                    Source <ExternalLink className="h-3 w-3" aria-hidden="true" />
                  </a>

                  <button
                    type="button"
                    disabled={auditingId === item.id}
                    onClick={() => handleAudit(item)}
                    className="cursor-pointer inline-flex items-center gap-1.5 rounded-md bg-[var(--ink)] px-3 py-1.5 text-xs font-medium text-[var(--bg)] hover:opacity-90 disabled:opacity-50"
                  >
                    {auditingId === item.id ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    ) : (
                      <SearchCheck className="h-3.5 w-3.5" aria-hidden="true" />
                    )}
                    {item.linked_report_id ? "Open Case File" : "Verify Claim"}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
