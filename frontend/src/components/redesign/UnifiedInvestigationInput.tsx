"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  FileAudio,
  FileImage,
  FileVideo,
  Link2,
  Loader2,
  Newspaper,
  Paperclip,
  ScanFace,
  ShieldAlert,
  Upload,
  UserSearch,
  X
} from "lucide-react";
import type { AnalysisMode, EntityCandidate } from "@/lib/types";
import { EntityDisambiguationModal } from "./EntityDisambiguationModal";

export type InvestigationTrack = "deepfake" | "misinformation";
type DetectedIntent = "media" | "url" | "ioc" | "person_or_claim";

export function UnifiedInvestigationInput({
  activeTrack,
  onTrackChange,
  onSubmitMedia,
  onSubmitUrl,
  onSubmitTextClaim,
  onResolveEntity,
  onLaunchEntitySweep,
  onRunCyberCheck,
  submitting
}: {
  activeTrack?: InvestigationTrack;
  onTrackChange?: (track: InvestigationTrack) => void;
  onSubmitMedia: (file: File, caption?: string, mode?: AnalysisMode) => Promise<void>;
  onSubmitUrl: (url: string, caption?: string, mode?: AnalysisMode) => Promise<void>;
  onSubmitTextClaim: (claim: string, mode?: AnalysisMode) => Promise<void>;
  onResolveEntity: (query: string, context?: string) => Promise<EntityCandidate[]>;
  onLaunchEntitySweep: (query: string, qid?: string, depth?: "fast" | "deep") => Promise<void>;
  onRunCyberCheck: (rawInput: string, file?: File | null) => Promise<void>;
  submitting: boolean;
}) {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const queryInputRef = useRef<HTMLInputElement | null>(null);

  const [internalTrack, setInternalTrack] = useState<InvestigationTrack>(activeTrack || "deepfake");
  useEffect(() => {
    if (activeTrack) setInternalTrack(activeTrack);
  }, [activeTrack]);

  const track = activeTrack ?? internalTrack;
  const selectTrack = (next: InvestigationTrack) => {
    setInternalTrack(next);
    onTrackChange?.(next);
  };

  const [queryText, setQueryText] = useState("");
  const [mediaUrlText, setMediaUrlText] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);

  const [modalOpen, setModalOpen] = useState(false);
  const [entityMatches, setEntityMatches] = useState<EntityCandidate[]>([]);
  const [selectedQid, setSelectedQid] = useState<string | null>(null);
  const [resolvingEntity, setResolvingEntity] = useState(false);

  const misinfoIntent: DetectedIntent = useMemo(() => {
    const t = queryText.trim();
    if (/^https?:\/\//i.test(t)) return "url";
    if (/(\[\.\]|hxxps?:\/\/|CVE-\d{4}-\d+|\b\d{1,3}(?:\.\d{1,3}){3}\b|^[a-f0-9]{32,64}$)/i.test(t)) {
      return "ioc";
    }
    if (selectedFile && !t) return "media";
    return "person_or_claim";
  }, [queryText, selectedFile]);

  const canSubmitDeepfake = Boolean(selectedFile || /^https?:\/\//i.test(mediaUrlText.trim()));
  const canSubmitMisinfo = Boolean(selectedFile || queryText.trim());

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();

    if (track === "deepfake") {
      if (selectedFile) {
        await onSubmitMedia(selectedFile, undefined, "deepfake");
        return;
      }
      const url = mediaUrlText.trim();
      if (/^https?:\/\//i.test(url)) {
        await onSubmitUrl(url, undefined, "deepfake");
      }
      return;
    }

    const trimmed = queryText.trim();

    if (selectedFile && !trimmed) {
      await onSubmitMedia(selectedFile, undefined, "misinformation");
      return;
    }

    if (selectedFile && trimmed) {
      await onSubmitMedia(selectedFile, trimmed, "misinformation");
      return;
    }

    if (!trimmed) return;

    if (misinfoIntent === "url") {
      await onSubmitUrl(trimmed, undefined, "misinformation");
      return;
    }

    if (misinfoIntent === "ioc") {
      await onRunCyberCheck(trimmed, null);
      return;
    }

    const wordCount = trimmed.split(/\s+/).length;
    if (wordCount <= 5 && !/[?!.]/.test(trimmed)) {
      setResolvingEntity(true);
      try {
        const matches = await onResolveEntity(trimmed);
        if (matches.length > 0) {
          setEntityMatches(matches);
          setSelectedQid(matches[0].qid);
          setModalOpen(true);
          return;
        }
      } finally {
        setResolvingEntity(false);
      }
    }

    await onSubmitTextClaim(trimmed, "misinformation");
  }

  return (
    <section className="space-y-4 min-w-0">
      <div className="space-y-1">
        <h1 className="m-0 text-xl sm:text-2xl font-semibold tracking-tight text-[var(--fg)]">
          Choose an analysis option
        </h1>
        <p className="m-0 text-xs sm:text-sm text-[var(--mut)]">
          Run dedicated multimodal deepfake forensics on media files, or verify claims and public figures with evidence analysis.
        </p>
      </div>

      {/* Explicit Two-Option Selector */}
      <div
        role="radiogroup"
        aria-label="Investigation mode"
        className="grid grid-cols-1 md:grid-cols-2 gap-3"
      >
        <button
          type="button"
          role="radio"
          aria-checked={track === "deepfake"}
          onClick={() => selectTrack("deepfake")}
          className={`cursor-pointer text-left case-card p-4 transition-all min-w-0 ${
            track === "deepfake"
              ? "border-[var(--ink)] ring-1 ring-[var(--ink)] bg-[var(--card)]"
              : "bg-[var(--sub)]/40 opacity-85 hover:opacity-100 hover:border-[var(--bd-strong)]"
          }`}
        >
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              <span
                className={`h-8 w-8 rounded-md border flex items-center justify-center shrink-0 ${
                  track === "deepfake"
                    ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                    : "bg-[var(--sub)] text-[var(--fg)] border-[var(--bd)]"
                }`}
              >
                <ScanFace className="h-4 w-4" aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <div className="text-[11px] case-mono uppercase tracking-wide text-[var(--mut)]">Option 1</div>
                <div className="text-sm font-semibold text-[var(--fg)] truncate">
                  Multimodal Deepfake Detection
                </div>
              </div>
            </div>
            <span className="case-mono text-[11px] rounded border border-[var(--bd)] bg-[var(--sub)] px-2 py-0.5 text-[var(--mut)] shrink-0">
              Image · Video · Audio
            </span>
          </div>
          <p className="m-0 mt-2.5 text-xs text-[var(--mut)] leading-relaxed">
            Upload media to see if it is AI-generated or tampered and get clear visual/audio reasons why (no web evidence clutter).
          </p>
          <div className="mt-2.5 pt-2 border-t border-[var(--bd)] case-mono text-[11px] text-[var(--mut)] truncate">
            Gemini 2.5 Vision · Face-ROI · Wav2Vec2 · ELA/FFT · C2PA
          </div>
        </button>

        <button
          type="button"
          role="radio"
          aria-checked={track === "misinformation"}
          onClick={() => selectTrack("misinformation")}
          className={`cursor-pointer text-left case-card p-4 transition-all min-w-0 ${
            track === "misinformation"
              ? "border-[var(--ink)] ring-1 ring-[var(--ink)] bg-[var(--card)]"
              : "bg-[var(--sub)]/40 opacity-85 hover:opacity-100 hover:border-[var(--bd-strong)]"
          }`}
        >
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              <span
                className={`h-8 w-8 rounded-md border flex items-center justify-center shrink-0 ${
                  track === "misinformation"
                    ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                    : "bg-[var(--sub)] text-[var(--fg)] border-[var(--bd)]"
                }`}
              >
                <Newspaper className="h-4 w-4" aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <div className="text-[11px] case-mono uppercase tracking-wide text-[var(--mut)]">Option 2</div>
                <div className="text-sm font-semibold text-[var(--fg)] truncate">
                  Misinformation &amp; Evidence Analysis
                </div>
              </div>
            </div>
            <span className="case-mono text-[11px] rounded border border-[var(--bd)] bg-[var(--sub)] px-2 py-0.5 text-[var(--mut)] shrink-0">
              Claims · News · Entities
            </span>
          </div>
          <p className="m-0 mt-2.5 text-xs text-[var(--mut)] leading-relaxed">
            Fact-check viral claims, articles, social posts, or public figures with live web receipts, OCR, and 6-agent debate.
          </p>
          <div className="mt-2.5 pt-2 border-t border-[var(--bd)] case-mono text-[11px] text-[var(--mut)] truncate">
            Fact-Check API · Grounded Web · Cross-Modal · 6-Agent Debate
          </div>
        </button>
      </div>

      {/* Mode-Specific Composer */}
      <form
        onSubmit={handleSubmit}
        onDragOver={(e) => {
          e.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragActive(false);
          const dropped = e.dataTransfer.files?.[0];
          if (dropped) {
            setSelectedFile(dropped);
            setTimeout(() => queryInputRef.current?.focus(), 50);
          }
        }}
        className={`case-card overflow-hidden transition-colors min-w-0 ${
          dragActive ? "border-[var(--acc)] ring-1 ring-[var(--acc)]" : "focus-within:border-[var(--bd-strong)]"
        }`}
      >
        <input
          ref={fileRef}
          id="investigation-file"
          name="investigationFile"
          type="file"
          accept="image/*,audio/*,video/*"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0] || null;
            setSelectedFile(f);
            if (f) setTimeout(() => queryInputRef.current?.focus(), 50);
          }}
        />

        {track === "deepfake" ? (
          <div className="p-3.5 sm:p-4 space-y-3">
            {selectedFile ? (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--bd)] bg-[var(--sub)]/70 px-3 py-2 text-xs text-[var(--fg)]">
                <div className="inline-flex items-center gap-2 min-w-0">
                  {selectedFile.type.startsWith("video") ? (
                    <FileVideo className="h-4 w-4 text-[var(--mut)] shrink-0" />
                  ) : selectedFile.type.startsWith("audio") ? (
                    <FileAudio className="h-4 w-4 text-[var(--mut)] shrink-0" />
                  ) : (
                    <FileImage className="h-4 w-4 text-[var(--mut)] shrink-0" />
                  )}
                  <span className="truncate font-medium">{selectedFile.name}</span>
                  <span className="case-mono text-[11px] text-[var(--mut)] shrink-0">
                    {(selectedFile.size / 1024).toFixed(0)} KB
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedFile(null)}
                  aria-label="Remove uploaded media"
                  className="cursor-pointer inline-flex items-center gap-1 text-[var(--mut)] hover:text-[var(--fg)]"
                >
                  <X className="h-3.5 w-3.5" />
                  <span>Remove</span>
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => fileRef.current?.click()}
                className="w-full cursor-pointer rounded-md border border-dashed border-[var(--bd-strong)] bg-[var(--sub)]/40 hover:bg-[var(--sub)]/80 px-4 py-4 flex flex-col sm:flex-row items-center justify-center gap-2.5 text-center sm:text-left transition-colors"
              >
                <Upload className="h-4 w-4 text-[var(--fg)] shrink-0" aria-hidden="true" />
                <div className="text-xs">
                  <span className="font-semibold text-[var(--fg)]">Drop an image, video, or audio file</span>
                  <span className="text-[var(--mut)]"> or click to browse for deepfake &amp; AI-generation screening</span>
                </div>
              </button>
            )}

            <div className="relative flex items-center">
              <Link2 className="h-3.5 w-3.5 text-[var(--mut)] absolute left-2.5 pointer-events-none" />
              <input
                id="deepfake-media-url"
                name="deepfakeMediaUrl"
                type="url"
                disabled={Boolean(selectedFile)}
                value={mediaUrlText}
                onChange={(e) => setMediaUrlText(e.target.value)}
                placeholder={selectedFile ? "Local file attached — ready to scan" : "Or paste direct image / video / audio URL (https://...)"}
                aria-label="Direct media URL"
                className="w-full min-w-0 rounded-md border border-[var(--bd)] bg-[var(--sub)]/50 pl-8 pr-2.5 py-1.5 text-xs text-[var(--fg)] placeholder:text-[var(--mut)] disabled:opacity-45 focus:border-[var(--acc)] focus:outline-none"
              />
            </div>
          </div>
        ) : (
          <div className="p-3.5 sm:p-4 space-y-2.5">
            {selectedFile && (
              <div className="inline-flex items-center gap-2 rounded-md border border-[var(--bd)] bg-[var(--sub)] px-2.5 py-1 text-xs text-[var(--fg)]">
                {selectedFile.type.startsWith("video") ? (
                  <FileVideo className="h-3.5 w-3.5 text-[var(--mut)] shrink-0" />
                ) : selectedFile.type.startsWith("audio") ? (
                  <FileAudio className="h-3.5 w-3.5 text-[var(--mut)] shrink-0" />
                ) : (
                  <FileImage className="h-3.5 w-3.5 text-[var(--mut)] shrink-0" />
                )}
                <span className="max-w-[240px] truncate font-medium">{selectedFile.name}</span>
                <span className="case-mono text-[11px] text-[var(--mut)]">
                  {(selectedFile.size / 1024).toFixed(0)} KB
                </span>
                <button
                  type="button"
                  onClick={() => setSelectedFile(null)}
                  aria-label="Remove attached post media"
                  className="cursor-pointer text-[var(--mut)] hover:text-[var(--fg)]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <input
              ref={queryInputRef}
              id="investigation-query"
              name="investigationQuery"
              type="text"
              value={queryText}
              onChange={(e) => setQueryText(e.target.value)}
              placeholder={
                selectedFile
                  ? "What does this post or caption claim? (OCR & speech transcript also extracted automatically)"
                  : "Paste a viral claim, news headline, article/post URL, or person/organization name..."
              }
              aria-label="Claim, news URL, or subject input"
              className="w-full bg-transparent py-1.5 text-sm text-[var(--fg)] placeholder:text-[var(--mut)] focus:outline-none min-w-0"
            />
          </div>
        )}

        {/* Composer Footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--bd)] bg-[var(--sub)]/60 px-3.5 sm:px-4 py-2">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="cursor-pointer inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--fg)] hover:border-[var(--bd-strong)] transition-colors"
            >
              <Paperclip className="h-3.5 w-3.5 text-[var(--mut)]" aria-hidden="true" />
              <span>{track === "deepfake" ? "Upload media" : "Attach post screenshot / clip"}</span>
            </button>

            <span className="hidden sm:inline text-[11px] text-[var(--mut)] truncate">
              {track === "deepfake"
                ? "Visual frames, audio tracks, C2PA credentials, and Gemini 2.5"
                : "Fact-check archives, news search, cross-modal checks, or Wikidata + 6-agent debate"}
            </span>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            {track === "misinformation" && (selectedFile || queryText.trim()) && (
              <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--mut)]">
                {misinfoIntent === "media" && <FileImage className="h-3 w-3" />}
                {misinfoIntent === "url" && <Link2 className="h-3 w-3" />}
                {misinfoIntent === "ioc" && <ShieldAlert className="h-3 w-3 text-[var(--amb)]" />}
                {misinfoIntent === "person_or_claim" && <UserSearch className="h-3 w-3" />}
                <span>
                  {misinfoIntent === "media"
                    ? "Post Media + OCR"
                    : misinfoIntent === "url"
                    ? "Article / URL"
                    : misinfoIntent === "ioc"
                    ? "Security IOC"
                    : "Claim / Entity"}
                </span>
              </span>
            )}

            {track === "deepfake" && (
              <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--mut)]">
                {selectedFile ? "Ready to scan" : /^https?:\/\//i.test(mediaUrlText.trim()) ? "Media URL ready" : "Media required"}
              </span>
            )}

            <button
              type="submit"
              disabled={
                submitting ||
                resolvingEntity ||
                (track === "deepfake" ? !canSubmitDeepfake : !canSubmitMisinfo)
              }
              className="case-btn-primary cursor-pointer inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-medium disabled:opacity-40"
            >
              {submitting || resolvingEntity ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              <span>
                {track === "deepfake"
                  ? "Detect Deepfake"
                  : misinfoIntent === "ioc"
                  ? "Inspect IOC"
                  : "Analyze Evidence"}
              </span>
            </button>
          </div>
        </div>
      </form>

      <EntityDisambiguationModal
        open={modalOpen}
        query={queryText.trim()}
        candidates={entityMatches}
        selectedQid={selectedQid}
        loading={resolvingEntity || submitting}
        onSelectQid={(qid) => setSelectedQid(qid)}
        onRefineSearch={async (ctx) => {
          setResolvingEntity(true);
          try {
            const refined = await onResolveEntity(queryText.trim(), ctx);
            setEntityMatches(refined);
            if (refined[0]) setSelectedQid(refined[0].qid);
          } finally {
            setResolvingEntity(false);
          }
        }}
        onConfirmPerson={async (qid, labelMeta) => {
          const depth = labelMeta.includes("[deep]") ? "deep" : "fast";
          setModalOpen(false);
          await onLaunchEntitySweep(queryText.trim(), qid, depth);
        }}
        onRunAsTextClaim={async () => {
          setModalOpen(false);
          await onSubmitTextClaim(queryText.trim(), "misinformation");
        }}
        onClose={() => setModalOpen(false)}
      />
    </section>
  );
}
