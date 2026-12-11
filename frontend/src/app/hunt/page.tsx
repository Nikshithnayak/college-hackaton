"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  BellPlus,
  Bot,
  Download,
  ExternalLink,
  FileWarning,
  Globe,
  Loader2,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Upload
} from "lucide-react";
import { AgentConsensusGrid } from "@/components/redesign/AgentConsensusGrid";
import {
  MetricTile,
  PageHeader,
  SegmentedTabs,
  StatusPill
} from "@/components/ui/WorkbenchPrimitives";
import {
  createWatchlist,
  deleteWatchlist,
  fetchCyberDoctor,
  fetchCyberHuntDetail,
  fetchCyberHunts,
  fetchWatchlists,
  getCyberHuntStixUrl,
  runCyberHunt,
  syncCyberFeeds,
  triggerWatchlistRun
} from "@/lib/api";
import type {
  CyberDoctorResponse,
  CyberHuntReport,
  CyberHuntSummary,
  WatchlistItem
} from "@/lib/types";

type HuntTab = "infra" | "feeds" | "council" | "watchlists";

function sanitizeProviderStatus(raw: string): { label: string; active: boolean } {
  const clean = raw
    .replace(/\(set\s+[A-Z0-9_]+\s+in\s+\.env\)/gi, "(optional API key unset)")
    .replace(/\b[A-Z0-9_]+_API_KEY\b|\bABUSECH_AUTH_KEY\b/g, "API key")
    .trim();
  const active = !clean.startsWith("skipped");
  return { label: clean, active };
}

function HuntWorkbenchInner() {
  const searchParams = useSearchParams();
  const initialQ = searchParams.get("q") || "";
  const requestedId = searchParams.get("id") || "";

  const [targetInput, setTargetInput] = useState(initialQ);
  const [file, setFile] = useState<File | null>(null);
  const [includeTyposquats, setIncludeTyposquats] = useState(true);
  const [runDebate, setRunDebate] = useState(true);
  const [running, setRunning] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [report, setReport] = useState<CyberHuntReport | null>(null);
  const [activeTab, setActiveTab] = useState<HuntTab>("infra");
  const [recentHunts, setRecentHunts] = useState<CyberHuntSummary[]>([]);
  const [doctor, setDoctor] = useState<CyberDoctorResponse | null>(null);
  const [watchlists, setWatchlists] = useState<WatchlistItem[]>([]);
  const [syncing, setSyncing] = useState(false);
  const [roundFilter, setRoundFilter] = useState<number>(0);

  const [wlDomain, setWlDomain] = useState("");
  const [wlInterval, setWlInterval] = useState(60);
  const [wlBusy, setWlBusy] = useState(false);
  const [wlStatus, setWlStatus] = useState<string | null>(null);

  const loadWorkspace = async (selectId?: string) => {
    try {
      const [hList, doc, wList] = await Promise.all([
        fetchCyberHunts(12),
        fetchCyberDoctor(),
        fetchWatchlists()
      ]);
      setRecentHunts(hList);
      setDoctor(doc);
      setWatchlists(wList);
      const targetId = selectId || hList[0]?.id;
      if (targetId) {
        fetchCyberHuntDetail(targetId).then(setReport).catch(() => {});
      }
    } catch {
      // ignore offline
    }
  };

  useEffect(() => {
    loadWorkspace(requestedId || undefined);
  }, [requestedId]);

  useEffect(() => {
    if (initialQ) setTargetInput(initialQ);
  }, [initialQ]);

  const handleRunHunt = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!targetInput.trim() && !file) {
      setErrorMsg("Enter text, defanged IOCs, domain, IP, hash, CVE, or upload a screenshot/QR image.");
      return;
    }
    setErrorMsg(null);
    setRunning(true);
    try {
      const res = await runCyberHunt({
        target_input: targetInput.trim(),
        include_typosquats: includeTyposquats,
        run_agent_debate: runDebate,
        file
      });
      setReport(res);
      setActiveTab("infra");
      if (res.extracted_iocs.domains.length > 0) setWlDomain(res.extracted_iocs.domains[0]);
      setRecentHunts(await fetchCyberHunts(12));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Security audit failed.");
    } finally {
      setRunning(false);
    }
  };

  const handleSyncFeeds = async () => {
    setSyncing(true);
    try {
      await syncCyberFeeds();
      setDoctor(await fetchCyberDoctor());
    } finally {
      setSyncing(false);
    }
  };

  const handleAddWatchlist = async (dom: string) => {
    const clean = dom.trim();
    if (!clean) return;
    setWlBusy(true);
    setWlStatus(null);
    try {
      await createWatchlist({
        watch_type: "domain_brand",
        target_query: clean,
        interval_minutes: wlInterval
      });
      setWatchlists(await fetchWatchlists());
      setWlStatus(`Added 24/7 monitor for ${clean}.`);
    } catch (err) {
      setWlStatus(err instanceof Error ? err.message : "Failed to create watchlist.");
    } finally {
      setWlBusy(false);
    }
  };

  const handleRunWatchlistNow = async (wid: string) => {
    setWlBusy(true);
    try {
      const res = await triggerWatchlistRun(wid);
      setWatchlists(await fetchWatchlists());
      setWlStatus(`Completed check (${res.alerts_created} new alert(s) triggered).`);
    } finally {
      setWlBusy(false);
    }
  };

  const handleDeleteWatchlist = async (wid: string) => {
    await deleteWatchlist(wid);
    setWatchlists(await fetchWatchlists());
  };

  return (
    <div className="space-y-5 min-w-0">
      <PageHeader
        eyebrow="Threat Infrastructure & STIX 2.1"
        title="Cyber Hunt & IOCs"
        description="Extract obfuscated URLs, domains, IPs, hashes, CVEs, and QR codes. Inspect RDAP age, certificates, resolving lookalikes, and CISA KEV / OpenPhish posture."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {doctor && (
              <StatusPill tone="ok" className="case-mono">
                KEV {doctor.feed_counts.cisa_kev_cves ?? 0} · OpenPhish {doctor.feed_counts.openphish_urls ?? 0}
              </StatusPill>
            )}
            <button
              type="button"
              onClick={handleSyncFeeds}
              disabled={syncing}
              className="cursor-pointer inline-flex items-center gap-1.5 rounded-lg border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--acc)]"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              {syncing ? "Syncing Feeds" : "Sync Feeds"}
            </button>
          </div>
        }
      />

      {/* Intake Card */}
      <form onSubmit={handleRunHunt} className="case-card p-5 space-y-4">
        <div className="grid grid-cols-1 lg:grid-cols-[1.5fr_1fr] gap-4">
          <div className="min-w-0">
            <label htmlFor="hunt-input" className="block text-xs font-medium text-[var(--mut)] mb-1">
              Message, link, domain, IP address, CVE, or hash
            </label>
            <textarea
              id="hunt-input"
              rows={4}
              value={targetInput}
              onChange={(e) => setTargetInput(e.target.value)}
              placeholder="Paste text, hxxps[:]//example[.]com/login, 1.1.1.1, or a SHA-256 hash"
              className="case-mono w-full rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 text-xs text-[var(--fg)] focus:border-[var(--acc)] focus:outline-none"
            />
          </div>

          <div className="space-y-3 min-w-0">
            <label className="block text-xs font-medium text-[var(--mut)]">
              Screenshot or QR image (optional)
            </label>
            <label className="cursor-pointer flex items-center justify-center gap-2 rounded-lg border border-dashed border-[var(--bd-strong)] bg-[var(--sub)] p-4 text-xs text-[var(--mut)] hover:border-[var(--acc)] transition-colors">
              <Upload className="h-4 w-4 shrink-0" />
              <span className="truncate">{file ? file.name : "Upload chat screenshot or QR code"}</span>
              <input
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
              />
            </label>

            <div className="flex flex-wrap gap-3 text-xs text-[var(--fg-sec)]">
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeTyposquats}
                  onChange={(e) => setIncludeTyposquats(e.target.checked)}
                />
                <span>Check lookalike domains</span>
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={runDebate}
                  onChange={(e) => setRunDebate(e.target.checked)}
                />
                <span>Run 6-agent threat panel</span>
              </label>
            </div>
          </div>
        </div>

        {errorMsg && (
          <div role="alert" className="flex items-center gap-2 rounded-lg border border-[var(--red)] bg-[var(--red-soft)] p-2.5 text-xs text-[var(--red)]">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="submit"
            disabled={running}
            className="case-btn-primary cursor-pointer inline-flex items-center gap-1.5 rounded-md px-4 py-2 text-xs sm:text-sm font-medium disabled:opacity-50"
          >
            {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
            {running ? "Running Security Audit" : "Run Security Audit"}
          </button>
        </div>
      </form>

      {/* Archived Checks */}
      {recentHunts.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-medium text-[var(--mut)]">Recent audits:</span>
          {recentHunts.map((h) => (
            <button
              key={h.id}
              type="button"
              onClick={() => fetchCyberHuntDetail(h.id).then(setReport)}
              className={`cursor-pointer rounded-md border px-2.5 py-1 font-medium transition-colors max-w-[260px] truncate ${
                report?.id === h.id
                  ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                  : "border-[var(--bd)] bg-[var(--card)] text-[var(--fg)] hover:border-[var(--bd-strong)]"
              }`}
            >
              {h.target_input.slice(0, 32)} ({h.risk_score.toFixed(0)}/100)
            </button>
          ))}
        </div>
      )}

      {report && (
        <div className="space-y-4 min-w-0">
          {/* Risk Verdict Strip */}
          <div className="case-card p-5 space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg font-semibold m-0 text-[var(--fg)]">{report.verdict_label}</h2>
                  <StatusPill tone="neutral" className="case-mono">
                    {report.total_ioc_count} indicators
                  </StatusPill>
                </div>
                <p className="text-xs sm:text-sm text-[var(--mut)] m-0 max-w-[780px] leading-relaxed">
                  {report.executive_summary}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <StatusPill
                  tone={report.risk_score >= 65 ? "danger" : report.risk_score >= 30 ? "warn" : "ok"}
                  className="case-mono text-xs px-3 py-1 font-semibold"
                >
                  RISK {report.risk_score.toFixed(0)}/100
                </StatusPill>
                <a
                  href={getCyberHuntStixUrl(report.id)}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 rounded-md bg-[var(--ink)] px-3 py-1.5 text-xs font-medium text-[var(--bg)] hover:opacity-90"
                >
                  <Download className="h-3.5 w-3.5" />
                  Export STIX 2.1
                </a>
                {report.extracted_iocs.domains[0] && (
                  <button
                    type="button"
                    disabled={wlBusy}
                    onClick={() => handleAddWatchlist(report.extracted_iocs.domains[0])}
                    className="cursor-pointer inline-flex items-center gap-1 rounded-md border border-[var(--bd)] bg-[var(--sub)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--acc)]"
                  >
                    <BellPlus className="h-3.5 w-3.5 text-[var(--acc)]" />
                    Monitor Domain
                  </button>
                )}
              </div>
            </div>

            {report.ocr_or_qr_extracted && (
              <div className="case-mono text-xs bg-[var(--sub)] border border-[var(--bd)] rounded-lg p-3 break-words">
                <strong>OCR / QR Decoded:</strong> {report.ocr_or_qr_extracted}
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <MetricTile
              label="Links & Domains"
              value={`${report.extracted_iocs.urls.length} / ${report.extracted_iocs.domains.length}`}
              sub={report.extracted_iocs.domains.slice(0, 2).join(", ") || "None"}
            />
            <MetricTile
              label="IPs & CVEs"
              value={`${report.extracted_iocs.ipv4s.length} / ${report.extracted_iocs.cves.length}`}
              sub={[...report.extracted_iocs.ipv4s, ...report.extracted_iocs.cves].slice(0, 2).join(", ") || "None"}
            />
            <MetricTile
              label="Hashes & Wallets"
              value={`${report.extracted_iocs.sha256s.length + report.extracted_iocs.md5s.length} / ${report.extracted_iocs.crypto_addresses.length}`}
              sub={(report.extracted_iocs.crypto_addresses[0] || report.extracted_iocs.sha256s[0]) ?? "None"}
            />
            <MetricTile
              label="Lure & QR Matches"
              value={`${report.yara_matches.length} / ${report.extracted_iocs.qr_payloads.length}`}
              tone={report.yara_matches.length > 0 ? "danger" : "neutral"}
            />
          </div>

          <SegmentedTabs
            activeTab={activeTab}
            onChange={setActiveTab}
            ariaLabel="Security audit sections"
            tabs={[
              { id: "infra", label: "Infrastructure & Domains", count: report.domain_profiles.length },
              {
                id: "feeds",
                label: "Rules, Feeds & Lookalikes",
                count: report.yara_matches.length + report.threat_intel_hits.length + report.typosquats.length
              },
              { id: "council", label: "6-Agent Threat Council", count: report.agent_analyses.length },
              { id: "watchlists", label: "24/7 Watchlists", count: watchlists.length }
            ]}
          />

          {activeTab === "infra" && (
            <div className="case-card p-4 space-y-3">
              <h3 className="m-0 text-sm font-semibold text-[var(--fg)] flex items-center gap-2">
                <Globe className="h-4 w-4 text-[var(--acc)]" />
                Domain Registration, Certificates &amp; Hosting Profiles
              </h3>
              {report.domain_profiles.length === 0 ? (
                <p className="text-xs text-[var(--mut)] m-0">No domains extracted in this audit.</p>
              ) : (
                <div className={report.domain_profiles.length > 1 ? "grid grid-cols-1 md:grid-cols-2 gap-3" : "grid grid-cols-1 gap-3"}>
                  {report.domain_profiles.map((prof) => (
                    <div key={prof.domain} className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3.5 space-y-2 text-xs min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <strong className="case-mono text-sm text-[var(--fg)] truncate">{prof.domain}</strong>
                        <StatusPill
                          tone={
                            prof.domain_age_days !== null && prof.domain_age_days !== undefined && prof.domain_age_days <= 30
                              ? "danger"
                              : "neutral"
                          }
                          className="case-mono shrink-0"
                        >
                          {prof.domain_age_days !== null && prof.domain_age_days !== undefined
                            ? `Age: ${prof.domain_age_days}d`
                            : "RDAP N/A"}
                        </StatusPill>
                      </div>
                      <div className="case-mono text-[11px] text-[var(--mut)] space-y-0.5 break-words">
                        <div>Registrar: {prof.registrar || "unknown"}</div>
                        <div>
                          A: {prof.a_records.join(", ") || "none"} · ASN: {prof.asn || "?"} ({prof.asn_org || "—"})
                        </div>
                        <div>
                          SPF={prof.has_spf ? "Yes" : "No"} · DMARC={prof.has_dmarc ? "Yes" : "No"} · CT Subdomains={prof.ct_subdomains_count}
                        </div>
                        {prof.shodan_ports.length > 0 && <div>Open Ports: {prof.shodan_ports.join(", ")}</div>}
                        {prof.kev_matches.length > 0 && (
                          <div className="text-[var(--red)] font-semibold">
                            CISA KEV: {prof.kev_matches.map((k) => `${k.cve_id} (EPSS ${k.epss_score ?? "?"})`).join(", ")}
                          </div>
                        )}
                      </div>
                      {prof.flags.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-1">
                          {prof.flags.map((f, i) => (
                            <StatusPill key={i} tone="warn" className="text-[10px]">
                              {f}
                            </StatusPill>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {activeTab === "feeds" && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="case-card p-4 space-y-3 min-w-0">
                <h3 className="m-0 text-sm font-semibold text-[var(--fg)] flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-[var(--red)]" />
                  YARA Rules &amp; Threat Feeds
                </h3>
                {report.yara_matches.map((ym) => (
                  <div key={ym.rule_name} className="rounded-lg border border-[var(--red)]/40 bg-[var(--red-soft)] p-3 text-xs space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <strong className="case-mono text-[var(--red)]">{ym.rule_name}</strong>
                      <StatusPill tone="danger" className="uppercase text-[10px]">{ym.severity}</StatusPill>
                    </div>
                    <p className="m-0 text-[var(--fg-sec)]">{ym.description}</p>
                    {ym.matched_strings.length > 0 && (
                      <div className="case-mono text-[10px] text-[var(--fg)] break-words">
                        Triggers: {ym.matched_strings.join(" | ")}
                      </div>
                    )}
                  </div>
                ))}

                {report.threat_intel_hits.map((hit, i) => (
                  <div key={i} className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 text-xs space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <strong className="text-[var(--fg)]">{hit.provider}</strong>
                      <StatusPill
                        tone={hit.verdict === "malicious" ? "danger" : hit.verdict === "suspicious" ? "warn" : "ok"}
                        className="case-mono uppercase text-[10px]"
                      >
                        {hit.verdict}
                      </StatusPill>
                    </div>
                    <p className="m-0 text-[var(--mut)]">{hit.summary}</p>
                    {hit.reference_url && (
                      <a href={hit.reference_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[var(--acc)] hover:underline">
                        Reference <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </div>
                ))}

                <div className="pt-2 border-t border-[var(--bd)] space-y-1.5">
                  <div className="text-[11px] font-medium text-[var(--mut)]">Threat Intelligence Coverage</div>
                  <div className="flex flex-wrap gap-1.5">
                    {Object.entries(report.provider_diagnostics).map(([k, v]) => {
                      const info = sanitizeProviderStatus(v);
                      return (
                        <StatusPill key={k} tone={info.active ? "ok" : "neutral"} className="text-[10px]">
                          <span className="font-semibold">{k}:</span> {info.label}
                        </StatusPill>
                      );
                    })}
                  </div>
                </div>
              </div>

              <div className="case-card p-4 space-y-3 min-w-0">
                <h3 className="m-0 text-sm font-semibold text-[var(--fg)] flex items-center gap-2">
                  <FileWarning className="h-4 w-4 text-[var(--amb)]" />
                  Resolving Lookalike Domains ({report.typosquats.length})
                </h3>
                {report.typosquats.length === 0 ? (
                  <p className="text-xs text-[var(--mut)] m-0">
                    No active resolving lookalike domains detected in bounded permutation sweep.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="border-b border-[var(--bd)] text-[var(--mut)]">
                          <th className="py-1.5 pr-2">Domain</th>
                          <th className="py-1.5 pr-2">Mutation</th>
                          <th className="py-1.5 pr-2">IPv4</th>
                          <th className="py-1.5">Registered</th>
                        </tr>
                      </thead>
                      <tbody>
                        {report.typosquats.slice(0, 14).map((t) => (
                          <tr key={t.domain} className="border-b border-[var(--bd)]/60 last:border-b-0">
                            <td className="py-1.5 pr-2 case-mono font-medium">{t.domain}</td>
                            <td className="py-1.5 pr-2 text-[var(--mut)]">{t.fuzzer}</td>
                            <td className="py-1.5 pr-2 case-mono">{t.ipv4 || "—"}</td>
                            <td className="py-1.5 case-mono">{t.rdap_created_at?.slice(0, 10) || "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}

          {activeTab === "council" && report.agent_analyses.length > 0 && (
            <div className="space-y-4">
              <div className="case-card p-4">
                <AgentConsensusGrid customAgents={report.agent_analyses} />
              </div>

              <div className="case-card p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="m-0 text-sm font-semibold text-[var(--fg)] flex items-center gap-2">
                    <Bot className="h-4 w-4 text-[var(--acc)]" />
                    Debate Rounds Transcript
                  </h3>
                  <div className="flex flex-wrap gap-1.5 text-xs">
                    {[0, 1, 2, 3].map((r) => (
                      <button
                        key={r}
                        type="button"
                        onClick={() => setRoundFilter(r)}
                        className={`cursor-pointer rounded-md border px-2.5 py-1 font-medium ${
                          roundFilter === r
                            ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                            : "border-[var(--bd)] bg-[var(--sub)] text-[var(--mut)] hover:text-[var(--fg)]"
                        }`}
                      >
                        {r === 0 ? "All Rounds" : `Round ${r}`}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="space-y-2">
                  {report.debate_transcript
                    .filter((t) => roundFilter === 0 || t.round_num === roundFilter)
                    .map((t, idx) => (
                      <div key={idx} className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 text-xs space-y-1">
                        <div className="flex flex-wrap items-center justify-between gap-2 font-semibold text-[var(--fg)]">
                          <span>
                            <span className="case-mono text-[var(--acc)] mr-1.5">R{t.round_num}</span>
                            {t.speaker}
                            {t.target_agent ? ` → ${t.target_agent}` : ""}
                          </span>
                          <StatusPill tone="neutral" className="text-[10px]">{t.stance}</StatusPill>
                        </div>
                        <p className="m-0 text-[var(--mut)] leading-relaxed">{t.argument}</p>
                      </div>
                    ))}
                </div>
              </div>
            </div>
          )}

          {activeTab === "watchlists" && (
            <div className="case-card p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="m-0 text-sm font-semibold text-[var(--fg)] flex items-center gap-2">
                    <Activity className="h-4 w-4 text-[var(--grn)]" />
                    Automated Domain &amp; Brand Monitors
                  </h3>
                  <p className="text-xs text-[var(--mut)] m-0 mt-0.5">
                    Re-checks impersonator domains and tracked subjects on schedule.
                  </p>
                </div>
                {wlStatus && (
                  <span className="text-xs text-[var(--grn)] inline-flex items-center gap-1">
                    <ShieldCheck className="h-3.5 w-3.5" />
                    {wlStatus}
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-end gap-2 text-xs">
                <div className="flex-1 min-w-[200px]">
                  <label htmlFor="wl-domain" className="block font-medium text-[var(--mut)] mb-1">
                    Domain or brand
                  </label>
                  <input
                    id="wl-domain"
                    type="text"
                    value={wlDomain}
                    onChange={(e) => setWlDomain(e.target.value)}
                    placeholder="yourcompany.com"
                    className="case-mono w-full rounded-lg border border-[var(--bd)] bg-[var(--sub)] px-3 py-1.5 text-xs text-[var(--fg)]"
                  />
                </div>
                <div>
                  <label htmlFor="wl-int" className="block font-medium text-[var(--mut)] mb-1">
                    Interval (min)
                  </label>
                  <input
                    id="wl-int"
                    type="number"
                    min={5}
                    max={1440}
                    value={wlInterval}
                    onChange={(e) => setWlInterval(Number(e.target.value))}
                    className="case-mono w-24 rounded-lg border border-[var(--bd)] bg-[var(--sub)] px-2.5 py-1.5 text-xs text-[var(--fg)]"
                  />
                </div>
                <button
                  type="button"
                  disabled={wlBusy || !wlDomain.trim()}
                  onClick={() => handleAddWatchlist(wlDomain)}
                  className="cursor-pointer inline-flex items-center gap-1 rounded-lg bg-[var(--ink)] px-3.5 py-1.5 text-xs font-medium text-[var(--bg)] disabled:opacity-50"
                >
                  <BellPlus className="h-3.5 w-3.5" />
                  Add Monitor
                </button>
              </div>

              {watchlists.length > 0 && (
                <div className="space-y-2">
                  {watchlists.map((w) => (
                    <div key={w.id} className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div>
                        <span className="case-mono font-semibold text-[var(--fg)]">{w.target_query}</span>
                        <StatusPill tone="neutral" className="ml-2 case-mono text-[10px]">
                          {w.watch_type}{w.entity_qid ? ` (${w.entity_qid})` : ""} · every {w.interval_minutes}m
                        </StatusPill>
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={wlBusy}
                          onClick={() => handleRunWatchlistNow(w.id)}
                          className="cursor-pointer inline-flex items-center gap-1 rounded-md border border-[var(--bd)] bg-[var(--card)] px-2.5 py-1 hover:border-[var(--acc)]"
                        >
                          <Play className="h-3 w-3 text-[var(--acc)]" /> Run
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteWatchlist(w.id)}
                          aria-label="Delete monitor"
                          className="cursor-pointer inline-flex items-center gap-1 rounded-md border border-[var(--bd)] bg-[var(--card)] p-1 text-[var(--red)] hover:border-[var(--red)]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function CyberHuntPage() {
  return (
    <Suspense fallback={<div className="p-8 text-sm text-[var(--mut)]">Loading Cyber Hunt Workspace</div>}>
      <HuntWorkbenchInner />
    </Suspense>
  );
}
