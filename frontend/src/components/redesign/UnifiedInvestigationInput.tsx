"use client";

import { useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  FileAudio,
  FileImage,
  FileVideo,
  Link2,
  Loader2,
  Paperclip,
  ShieldAlert,
  UserSearch,
  X
} from "lucide-react";
import type { EntityCandidate } from "@/lib/types";
import { EntityDisambiguationModal } from "./EntityDisambiguationModal";

type DetectedIntent = "media" | "url" | "ioc" | "person_or_claim";

export function UnifiedInvestigationInput({
  onSubmitMedia,
  onSubmitUrl,
  onSubmitTextClaim,
  onResolveEntity,
  onLaunchEntitySweep,
  onRunCyberCheck,
  submitting
}: {
  onSubmitMedia: (file: File, caption?: string) => Promise<void>;
  onSubmitUrl: (url: string, caption?: string) => Promise<void>;
  onSubmitTextClaim: (claim: string) => Promise<void>;
  onResolveEntity: (query: string, context?: string) => Promise<EntityCandidate[]>;
  onLaunchEntitySweep: (query: string, qid?: string, depth?: "fast" | "deep") => Promise<void>;
  onRunCyberCheck: (rawInput: string, file?: File | null) => Promise<void>;
  submitting: boolean;
}) {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const queryInputRef = useRef<HTMLInputElement | null>(null);
  const claimInputRef = useRef<HTMLInputElement | null>(null);

  const [queryText, setQueryText] = useState("");
  const [claimText, setClaimText] = useState("");
  const [skipClaim, setSkipClaim] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);

  const [modalOpen, setModalOpen] = useState(false);
  const [entityMatches, setEntityMatches] = useState<EntityCandidate[]>([]);
  const [selectedQid, setSelectedQid] = useState<string | null>(null);
  const [resolvingEntity, setResolvingEntity] = useState(false);

  const intent: DetectedIntent = useMemo(() => {
    if (selectedFile) return "media";
    const t = queryText.trim();
    if (/^https?:\/\//i.test(t)) return "url";
    if (/(\[\.\]|hxxps?:\/\/|CVE-\d{4}-\d+|\b\d{1,3}(?:\.\d{1,3}){3}\b|^[a-f0-9]{32,64}$)/i.test(t)) {
      return "ioc";
    }
    return "person_or_claim";
  }, [queryText, selectedFile]);

  const showClaimPrompt = intent === "media" || intent === "url";

  async function handlePrimarySubmit(e: React.FormEvent) {
    e.preventDefault();
    const effectiveClaim = skipClaim ? undefined : claimText.trim() || undefined;

    if (selectedFile) {
      await onSubmitMedia(selectedFile, effectiveClaim);
      return;
    }

    const trimmed = queryText.trim();
    if (!trimmed) return;

    if (intent === "url") {
      await onSubmitUrl(trimmed, effectiveClaim);
      return;
    }

    if (intent === "ioc") {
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

    await onSubmitTextClaim(trimmed);
  }

  return (
    <section className="space-y-4 min-w-0">
      <div className="space-y-1">
        <h1 className="m-0 text-xl sm:text-2xl font-semibold tracking-tight text-[var(--fg)]">
          What would you like to verify?
        </h1>
        <p className="m-0 text-xs sm:text-sm text-[var(--mut)]">
          Inspect media authenticity, verify factual claims, disambiguate entities, or audit network IOCs.
        </p>
      </div>

      <form
        onSubmit={handlePrimarySubmit}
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
            setTimeout(() => claimInputRef.current?.focus(), 50);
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
            if (f) setTimeout(() => claimInputRef.current?.focus(), 50);
          }}
        />

        <div className="p-3 sm:p-4 space-y-2.5">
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
                aria-label="Remove attached file"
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
                ? "File attached — add claim context below or run verification"
                : "Drop media here, paste a public URL, or type a claim, person name, or IOC..."
            }
            aria-label="Investigation input"
            className="w-full bg-transparent py-1.5 text-sm text-[var(--fg)] placeholder:text-[var(--mut)] focus:outline-none min-w-0"
          />

          {showClaimPrompt && (
            <div className="flex flex-col sm:flex-row sm:items-center gap-2 pt-1">
              <input
                ref={claimInputRef}
                id="investigation-claim"
                name="investigationClaim"
                type="text"
                value={claimText}
                disabled={skipClaim}
                onChange={(e) => setClaimText(e.target.value)}
                placeholder="Claim or caption associated with this media (optional)"
                aria-label="Claim or caption associated with this media"
                className="flex-1 min-w-0 rounded-md border border-[var(--bd)] bg-[var(--sub)]/50 px-2.5 py-1.5 text-xs text-[var(--fg)] placeholder:text-[var(--mut)] disabled:opacity-45 focus:border-[var(--acc)] focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setSkipClaim((v) => !v)}
                aria-pressed={skipClaim}
                className={`cursor-pointer rounded-md border px-2.5 py-1.5 text-xs font-medium shrink-0 transition-colors ${
                  skipClaim
                    ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                    : "border-[var(--bd)] bg-[var(--card)] text-[var(--mut)] hover:text-[var(--fg)]"
                }`}
              >
                {skipClaim ? "Authenticity only" : "Skip claim"}
              </button>
            </div>
          )}
        </div>

        {/* Clean Composer Footer Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--bd)] bg-[var(--sub)]/60 px-3 sm:px-4 py-2">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="cursor-pointer inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--fg)] hover:border-[var(--bd-strong)] transition-colors"
            >
              <Paperclip className="h-3.5 w-3.5 text-[var(--mut)]" aria-hidden="true" />
              <span>Attach file</span>
            </button>

            <span className="hidden sm:inline text-[11px] text-[var(--mut)] truncate">
              Images, video, audio, URLs, claims, or domains
            </span>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            {(selectedFile || queryText.trim()) && (
              <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--mut)]">
                {intent === "media" && <FileImage className="h-3 w-3" />}
                {intent === "url" && <Link2 className="h-3 w-3" />}
                {intent === "ioc" && <ShieldAlert className="h-3 w-3 text-[var(--amb)]" />}
                {intent === "person_or_claim" && <UserSearch className="h-3 w-3" />}
                <span>
                  {intent === "media"
                    ? "Media"
                    : intent === "url"
                    ? "URL"
                    : intent === "ioc"
                    ? "Security IOC"
                    : "Subject / Claim"}
                </span>
              </span>
            )}

            <button
              type="submit"
              disabled={submitting || resolvingEntity || (!selectedFile && !queryText.trim())}
              className="case-btn-primary cursor-pointer inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-medium disabled:opacity-40"
            >
              {submitting || resolvingEntity ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              <span>
                {intent === "person_or_claim"
                  ? "Analyze"
                  : intent === "ioc"
                  ? "Inspect IOC"
                  : "Verify"}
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
          await onSubmitTextClaim(queryText.trim());
        }}
        onClose={() => setModalOpen(false)}
      />
    </section>
  );
}
