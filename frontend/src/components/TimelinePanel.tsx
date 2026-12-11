"use client";

import { useRef, useState } from "react";
import { Film, Play, Volume2 } from "lucide-react";
import type { AudioForensicsInfo, VisualForensicsInfo } from "@/lib/types";

export function TimelinePanel({
  mediaType,
  sourceMediaUrl,
  visual,
  audio
}: {
  mediaType: string;
  sourceMediaUrl?: string | null;
  visual: VisualForensicsInfo;
  audio: AudioForensicsInfo;
}) {
  const [selectedFrameIdx, setSelectedFrameIdx] = useState<number>(0);
  const [selectedChunkIdx, setSelectedChunkIdx] = useState<number>(0);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const hasFrames = visual.frame_timeline && visual.frame_timeline.length > 0;
  const activeFrame = hasFrames
    ? visual.frame_timeline[Math.min(selectedFrameIdx, visual.frame_timeline.length - 1)]
    : null;

  function seekTo(seconds: number) {
    if (videoRef.current) {
      videoRef.current.currentTime = seconds;
      videoRef.current.play().catch(() => {});
    }
    if (audioRef.current) {
      audioRef.current.currentTime = seconds;
      audioRef.current.play().catch(() => {});
    }
  }

  return (
    <div className="space-y-4">
      {sourceMediaUrl && mediaType === "video" && (
        <div className="case-card p-4">
          <div className="case-sans text-xs font-medium text-[var(--mut)] mb-2">
            Video playback (select any frame below to jump to that second)
          </div>
          <video
            ref={videoRef}
            src={sourceMediaUrl}
            controls
            preload="metadata"
            className="w-full max-h-[360px] rounded-lg bg-black border border-[var(--bd)]"
          />
        </div>
      )}

      {sourceMediaUrl && mediaType === "audio" && (
        <div className="case-card p-4">
          <div className="case-sans text-xs font-medium text-[var(--mut)] mb-2">
            Audio playback (select any clip below to jump to that segment)
          </div>
          <audio ref={audioRef} src={sourceMediaUrl} controls preload="metadata" className="w-full" />
        </div>
      )}

      {hasFrames && (
        <div className="case-card p-4">
          <div className="mb-3">
            <h3 className="case-sans text-[13px] font-medium text-[var(--mut)] flex items-center gap-1.5 m-0">
              <Film className="h-3.5 w-3.5 text-[var(--acc)]" aria-hidden="true" />
              Video frame timeline ({visual.frame_timeline.length} sampled frames)
            </h3>
            <p className="text-xs text-[var(--mut)] mt-1">
              Select a frame to inspect its focus map, compression map, and video timestamp
            </p>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-8 gap-2">
            {visual.frame_timeline.map((frame, idx) => {
              const pct = Math.round(frame.fake_probability * 100);
              const isSelected = idx === selectedFrameIdx;
              const tone =
                pct >= 60
                  ? "text-[var(--red)] border-[var(--red)]"
                  : pct <= 30
                  ? "text-[var(--grn)] border-[var(--grn)]"
                  : "text-[var(--amb)] border-[var(--amb)]";
              return (
                <button
                  key={frame.frame_index}
                  type="button"
                  onClick={() => {
                    setSelectedFrameIdx(idx);
                    seekTo(frame.timestamp_sec);
                  }}
                  className={`case-sans cursor-pointer rounded-lg border p-1.5 text-left transition ${
                    isSelected
                      ? "border-[var(--acc)] ring-1 ring-[var(--acc)] bg-[var(--bg)]"
                      : "border-[var(--bd)] bg-[var(--card)] hover:border-[var(--ink)]"
                  }`}
                >
                  <img
                    src={frame.thumbnail_url}
                    alt={`Video keyframe at ${frame.timestamp_sec.toFixed(1)}s`}
                    className="h-14 w-full rounded object-cover"
                  />
                  <div className="mt-1.5 flex items-center justify-between gap-1 text-[11px]">
                    <span className="case-mono text-[var(--mut)] inline-flex items-center gap-0.5">
                      <Play className="h-2.5 w-2.5 text-[var(--acc)]" aria-hidden="true" />
                      {frame.timestamp_sec.toFixed(1)}s
                    </span>
                    <span className={`rounded border px-1 font-semibold tabular-nums ${tone}`}>
                      {pct}%
                    </span>
                  </div>
                </button>
              );
            })}
          </div>

          {activeFrame && (
            <div className="mt-4 grid grid-cols-1 md:grid-cols-3 gap-3 pt-3 border-t border-[var(--bd)]">
              <div className="rounded-lg border border-[var(--bd)] overflow-hidden">
                <div className="case-sans px-2.5 py-1 text-[11px] font-medium text-[var(--mut)] border-b border-[var(--bd)]">
                  Frame @ {activeFrame.timestamp_sec.toFixed(1)}s
                </div>
                <img src={activeFrame.thumbnail_url} alt="Selected keyframe" className="w-full h-40 object-contain" />
              </div>
              {activeFrame.heatmap_url && (
                <div className="rounded-lg border border-[var(--bd)] overflow-hidden">
                  <div className="case-sans px-2.5 py-1 text-[11px] font-medium text-[var(--mut)] border-b border-[var(--bd)]">
                    AI Saliency ({(activeFrame.fake_probability * 100).toFixed(0)}%)
                  </div>
                  <img src={activeFrame.heatmap_url} alt="Keyframe saliency" className="w-full h-40 object-contain" />
                </div>
              )}
              {activeFrame.ela_url && (
                <div className="rounded-lg border border-[var(--bd)] overflow-hidden">
                  <div className="case-sans px-2.5 py-1 text-[11px] font-medium text-[var(--mut)] border-b border-[var(--bd)]">
                    Frame ELA Map
                  </div>
                  <img src={activeFrame.ela_url} alt="Keyframe ELA" className="w-full h-40 object-contain" />
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {audio.analyzed && audio.has_audio_stream && (
        <div className="case-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h3 className="case-sans text-[13px] font-medium text-[var(--mut)] flex items-center gap-1.5 m-0">
                <Volume2 className="h-3.5 w-3.5 text-[var(--acc)]" aria-hidden="true" />
                Voice and audio timeline
              </h3>
              <p className="text-xs text-[var(--mut)] mt-1">
                {audio.duration_sec ? `${audio.duration_sec.toFixed(1)}s total. ` : ""}
                Red regions mark voice clips that scored as likely synthetic
              </p>
            </div>
            {audio.peak_chunk_probability != null && (
              <span className="case-mono rounded border border-[var(--bd)] px-2.5 py-1 text-xs font-semibold">
                Peak segment: {(audio.peak_chunk_probability * 100).toFixed(0)}%
              </span>
            )}
          </div>

          {audio.spectrogram_url && (
            <img
              src={audio.spectrogram_url}
              alt="Audio mel-spectrogram with highlighted spoof intervals"
              className="w-full rounded-lg border border-[var(--bd)] mb-3"
            />
          )}

          {audio.chunk_timeline.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-3 md:grid-cols-5 gap-2 mb-3">
              {audio.chunk_timeline.map((chunk, idx) => {
                const pct = Math.round(chunk.spoof_probability * 100);
                const flagged = pct >= 60;
                const active = idx === selectedChunkIdx;
                return (
                  <button
                    key={chunk.chunk_index}
                    type="button"
                    onClick={() => {
                      setSelectedChunkIdx(idx);
                      seekTo(chunk.start_sec);
                    }}
                    className={`case-sans cursor-pointer min-h-[44px] rounded-lg border px-2.5 py-2 text-left text-xs transition ${
                      flagged
                        ? "border-[var(--red)] text-[var(--red)]"
                        : "border-[var(--bd)] text-[var(--fg)]"
                    } ${active ? "ring-1 ring-[var(--acc)]" : "hover:border-[var(--ink)]"}`}
                  >
                    <div className="case-mono text-[11px] text-[var(--mut)] flex items-center justify-between">
                      <span>
                        {chunk.start_sec.toFixed(1)}s – {chunk.end_sec.toFixed(1)}s
                      </span>
                      <Play className="h-3 w-3 text-[var(--acc)]" aria-hidden="true" />
                    </div>
                    <div className="mt-1 font-semibold tabular-nums">{pct}% spoof</div>
                    {chunk.transcript_snippet && (
                      <p className="mt-1 text-[11px] text-[var(--mut)] line-clamp-2 italic">
                        &ldquo;{chunk.transcript_snippet}&rdquo;
                      </p>
                    )}
                  </button>
                );
              })}
            </div>
          )}

          {audio.transcript && (
            <div className="rounded-lg border border-[var(--bd)] bg-[var(--bg)] p-3">
              <div className="case-sans text-[12px] font-medium text-[var(--mut)] mb-1">
                Speech transcript
              </div>
              <p className="text-sm leading-relaxed whitespace-pre-wrap">{audio.transcript}</p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
