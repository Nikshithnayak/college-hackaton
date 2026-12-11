export type VerdictLabel =
  | "Verified Authentic"
  | "Synthetic / Deepfake"
  | "Out-of-Context / Cheapfake"
  | "Compound Misinformation"
  | "Unverified / Inconclusive";

export interface KeyTakeaway {
  statement: string;
  receipt_ids: string[];
}

export interface SignalReading {
  name: string;
  score: number;
  reading: "flag" | "unclear" | "quiet";
}

export interface ProvenanceLink {
  stage: "Capture" | "Edit" | "Platform" | "Recipient";
  status: "ok" | "no" | "bad";
  detail: string;
}

export interface ForwardHopResult {
  hop: number;
  hop_label: string;
  resolution_note: string;
  verdict_stamp: string;
  stamp_tone: "red" | "amb" | "grn" | "gry";
  evidence_sufficiency: number;
  signal_agreement: number;
  provenance_integrity: number;
  signals: SignalReading[];
}

export interface EvidenceReceipt {
  id: string;
  modality: "provenance" | "visual" | "audio" | "cross_modal" | "external";
  severity: "info" | "warning" | "critical";
  title: string;
  explanation: string;
  artifact_url?: string | null;
  source_url?: string | null;
  timestamp_range?: string | null;
  metric_value?: string | null;
}

export interface FrameTimelinePoint {
  frame_index: number;
  timestamp_sec: number;
  fake_probability: number;
  thumbnail_url: string;
  ela_url?: string | null;
  heatmap_url?: string | null;
}

export interface AudioChunkPoint {
  chunk_index: number;
  start_sec: number;
  end_sec: number;
  spoof_probability: number;
  transcript_snippet?: string | null;
}

export interface ProvenanceInfo {
  c2pa_present: boolean;
  c2pa_status: "valid_camera" | "ai_asserted" | "present_unverified" | "absent" | "error";
  claim_generator?: string | null;
  ai_generated_asserted: boolean;
  actions: string[];
  metadata_flags: string[];
  exif_summary: Record<string, string>;
}

export interface VisualForensicsInfo {
  analyzed: boolean;
  ml_fake_probability?: number | null;
  model_used?: string | null;
  ela_anomaly_score?: number | null;
  fft_anomaly_score?: number | null;
  original_preview_url?: string | null;
  ela_url?: string | null;
  fft_url?: string | null;
  saliency_url?: string | null;
  gemini_visual_probability?: number | null;
  gemini_visual_verdict?: "real" | "fake" | "uncertain" | null;
  gemini_visual_category?: string | null;
  gemini_visual_artifacts?: string[];
  gemini_visual_summary?: string | null;
  multimodal_branch_status?: string | null;
  frame_timeline: FrameTimelinePoint[];
}

export interface AudioForensicsInfo {
  analyzed: boolean;
  has_audio_stream: boolean;
  duration_sec?: number | null;
  ml_spoof_probability?: number | null;
  peak_chunk_probability?: number | null;
  model_used?: string | null;
  spectrogram_url?: string | null;
  chunk_timeline: AudioChunkPoint[];
  transcript?: string | null;
}

export interface GroundedSource {
  title: string;
  url: string;
  publisher?: string | null;
  rating?: string | null;
  snippet?: string | null;
  source_kind:
    | "factcheck_api"
    | "google_search"
    | "gdelt"
    | "rss"
    | "wikipedia"
    | "commons"
    | "exa"
    | "reddit"
    | "wayback";
}

export interface NearDuplicateMatch {
  report_id: string;
  hamming_distance: number;
  verdict_stamp: string;
  created_at: string;
  input_caption?: string | null;
}

export interface LedgerProof {
  seq: number;
  entry_hash: string;
  prev_hash: string;
  verified: boolean;
}

export interface UrlRedirectHop {
  url: string;
  domain: string;
  status_code: number;
}

export interface ClaimAnalysisInfo {
  analyzed: boolean;
  extracted_claims: string[];
  ocr_text?: string | null;
  cross_modal_mismatch?: string | null;
  cross_modal_risk_score?: number | null;
  search_queries_used: string[];
  sources: GroundedSource[];
  factcheck_verdict_summary?: string | null;
}

export interface VerdictAxisSummary {
  verdict_label: VerdictLabel;
  verdict_stamp: string;
  stamp_tone: "red" | "amb" | "grn" | "gry";
  media_authenticity_score?: number | null;
  claim_veracity_score?: number | null;
  confidence: number;
  evidence_sufficiency: number;
  signal_agreement: number;
  provenance_integrity: number;
  signal_matrix: SignalReading[];
  provenance_chain: ProvenanceLink[];
  provenance_note: string;
  counterfactuals: string[];
  plain_english_summary: string;
  key_takeaways: KeyTakeaway[];
}

export type AnalysisMode = "auto" | "deepfake" | "misinformation";

export interface AnalysisReport {
  id: string;
  created_at: string;
  analysis_mode?: AnalysisMode;
  source_type: "upload" | "url" | "extension" | "radar";
  media_type: "image" | "audio" | "video" | "text";
  media_meta_summary?: string | null;
  input_caption?: string | null;
  input_url?: string | null;
  sha256_hash: string;
  report_url: string;
  proof_card_url: string;
  dossier_pdf_url?: string | null;
  source_media_url?: string | null;
  verdict: VerdictAxisSummary;
  provenance: ProvenanceInfo;
  visual: VisualForensicsInfo;
  audio: AudioForensicsInfo;
  claims: ClaimAnalysisInfo;
  receipts: EvidenceReceipt[];
  forward_stress_test: ForwardHopResult[];
  redirect_hops?: UrlRedirectHop[];
  near_duplicates?: NearDuplicateMatch[];
  ledger_proof?: LedgerProof | null;
  scraping_method?: string | null;
  processing_notes: string[];
  analyst_status?: "needs_review" | "verified_by_analyst";
  analyst_note?: string | null;
}

export interface JobStatusResponse {
  job_id: string;
  status: "queued" | "running" | "completed" | "failed";
  current_step: string;
  progress_pct: number;
  report_id?: string | null;
  error_message?: string | null;
  updated_at: string;
}

export interface ReportSummary {
  id: string;
  created_at: string;
  source_type: string;
  input_caption?: string | null;
  input_url?: string | null;
  media_type: string;
  verdict_label: VerdictLabel;
  verdict_stamp?: string | null;
  media_authenticity_score?: number | null;
  claim_veracity_score?: number | null;
  confidence: number;
  thumbnail_url?: string | null;
}

export interface LedgerVerifyResult {
  valid: boolean;
  checked_entries: number;
  latest_hash: string;
  broken_at_seq?: number | null;
  reason?: string | null;
}

export interface CorpusStats {
  total_reports: number;
  total_fingerprints: number;
  total_radar_items: number;
  verdict_counts: Record<string, number>;
  modality_counts: Record<string, number>;
  ledger: LedgerVerifyResult;
}

export interface CompareResult {
  compare_id: string;
  created_at: string;
  file_a_name: string;
  file_b_name: string;
  file_a_dims: string;
  file_b_dims: string;
  ssim_score: number;
  psnr_db: number;
  dhash_a?: string | null;
  dhash_b?: string | null;
  dhash_hamming_distance?: number | null;
  changed_area_pct: number;
  similarity_verdict: string;
  preview_a_url: string;
  preview_b_url: string;
  diff_heatmap_url: string;
  file_a_fake_prob: number;
  file_b_fake_prob: number;
  file_a_ela: number;
  file_b_ela: number;
  provenance_a: ProvenanceInfo;
  provenance_b: ProvenanceInfo;
  notes: string[];
}

export interface RadarItem {
  id: string;
  external_url: string;
  publisher: string;
  source_kind: string;
  title: string;
  claim_text: string;
  rating_raw?: string | null;
  threat_category: string;
  thumbnail_url?: string | null;
  published_at?: string | null;
  fetched_at: string;
  linked_report_id?: string | null;
}

export interface ScraperChannelInfo {
  channel: string;
  label: string;
  tier: string;
  status: "ready" | "public_fallback" | "missing";
  auth: string;
  detail: string;
  live_ok?: boolean;
}

export interface ScraperDoctorReport {
  agent_reach_version: string;
  tools: {
    xreach_cli: boolean;
    opencli: boolean;
    yt_dlp: boolean;
    xreach_auth_configured: boolean;
  };
  channels: ScraperChannelInfo[];
}

export interface HealthStatus {
  status: string;
  cuda_available: boolean;
  gpu_name?: string | null;
  ffmpeg_available: boolean;
  c2pa_available: boolean;
  ocr_available?: boolean;
  gemini_configured: boolean;
  gemini_key_invalid?: boolean;
  factcheck_api_configured: boolean;
  radar_items_cached: number;
  recent_reports_count: number;
  ledger_valid?: boolean;
  ledger_entries?: number;
  agent_reach_version?: string;
  scraper_channels?: ScraperChannelInfo[];
  scheduler_active?: boolean;
  cyber_feeds?: Record<string, number>;
}

export interface EntityCandidate {
  qid: string;
  label: string;
  description?: string | null;
  wikipedia_url?: string | null;
  thumbnail_url?: string | null;
  occupations: string[];
  offices_held: string[];
  country?: string | null;
  official_x_handle?: string | null;
  aliases: string[];
  anchor_terms: string[];
  match_score: number;
}

export interface DisambiguateResponse {
  query: string;
  context_hint?: string | null;
  candidates: EntityCandidate[];
}

export type PostClassification =
  | "Debunked / False Claim"
  | "Suspected Synthetic / Deepfake Media"
  | "Unverified Viral / Misleading Narrative"
  | "Verified / Primary Reporting";

export interface HarvestedPost {
  id: string;
  title: string;
  url: string;
  platform: string;
  creator: string;
  creator_domain: string;
  published_at?: string | null;
  snippet: string;
  classification: PostClassification;
  entity_match_score: number;
  matched_anchors: string[];
  factcheck_rating?: string | null;
  thumbnail_url?: string | null;
  media_fake_probability?: number | null;
  notes: string[];
}

export interface CreatorBreakdown {
  creator: string;
  platform: string;
  total_posts: number;
  flagged_posts: number;
  categories: string[];
  sample_url: string;
}

export interface MisinformationSummaryCounts {
  total_raw_candidates: number;
  rejected_homonyms: number;
  entity_verified_items: number;
  debunked_false_count: number;
  suspected_deepfake_count: number;
  unverified_viral_count: number;
  verified_reporting_count: number;
  unique_creators_total: number;
  flagged_misinfo_creators_count: number;
}

export interface AgentAnalysisCard {
  agent_id: string;
  agent_name: string;
  role: string;
  stance: string;
  confidence: number;
  key_finding: string;
  evidence_cited: string[];
}

export interface DebateTurn {
  round_num: number;
  speaker: string;
  target_agent?: string | null;
  stance: string;
  argument: string;
}

export interface InvestigationReport {
  id: string;
  created_at: string;
  query_name: string;
  context_hint?: string | null;
  sweep_depth: "fast" | "deep";
  locked_entity: EntityCandidate;
  anchored_queries: string[];
  counts: MisinformationSummaryCounts;
  top_flagged_creators: CreatorBreakdown[];
  harvested_posts: HarvestedPost[];
  agent_analyses: AgentAnalysisCard[];
  debate_transcript: DebateTurn[];
  final_verdict: string;
  final_confidence: number;
  consensus_summary: string;
  dissent_notes: string[];
  llm_mode: "llm_backed" | "evidence_deterministic";
}

export interface InvestigationSummary {
  id: string;
  created_at: string;
  query_name: string;
  context_hint?: string | null;
  entity_qid: string;
  entity_label: string;
  sweep_depth: string;
  final_verdict: string;
  flagged_creators_count: number;
  entity_verified_items: number;
}

export interface ExtractedIOCs {
  urls: string[];
  domains: string[];
  ipv4s: string[];
  ipv6s: string[];
  sha256s: string[];
  md5s: string[];
  emails: string[];
  cves: string[];
  crypto_addresses: string[];
  qr_payloads: string[];
}

export interface CisaKevMatch {
  cve_id: string;
  vendor?: string | null;
  product?: string | null;
  vulnerability_name?: string | null;
  date_added?: string | null;
  due_date?: string | null;
  known_ransomware?: string | null;
  epss_score?: number | null;
}

export interface DomainInfraProfile {
  domain: string;
  rdap_created_at?: string | null;
  domain_age_days?: number | null;
  registrar?: string | null;
  a_records: string[];
  mx_records: string[];
  has_spf: boolean;
  has_dmarc: boolean;
  asn?: string | null;
  asn_org?: string | null;
  ct_subdomains_count: number;
  ct_sample_subdomains: string[];
  shodan_ports: number[];
  shodan_tags: string[];
  shodan_cves: string[];
  kev_matches: CisaKevMatch[];
  flags: string[];
}

export interface TyposquatHit {
  domain: string;
  fuzzer: string;
  ipv4?: string | null;
  mx?: string | null;
  rdap_created_at?: string | null;
}

export interface ThreatIntelHit {
  provider: string;
  indicator: string;
  indicator_type: string;
  verdict: "malicious" | "suspicious" | "clean" | "info" | "skipped";
  confidence: number;
  malware_family?: string | null;
  reference_url?: string | null;
  summary: string;
}

export interface YaraMatch {
  rule_name: string;
  severity: "high" | "medium" | "low";
  tags: string[];
  description: string;
  matched_strings: string[];
}

export interface CyberAgentCard {
  agent_id: string;
  agent_name: string;
  role: string;
  stance: string;
  confidence: number;
  key_finding: string;
  evidence_cited: string[];
}

export interface CyberHuntReport {
  id: string;
  created_at: string;
  target_input: string;
  input_kind: string;
  ocr_or_qr_extracted?: string | null;
  extracted_iocs: ExtractedIOCs;
  total_ioc_count: number;
  domain_profiles: DomainInfraProfile[];
  typosquats: TyposquatHit[];
  threat_intel_hits: ThreatIntelHit[];
  provider_diagnostics: Record<string, string>;
  yara_matches: YaraMatch[];
  agent_analyses: CyberAgentCard[];
  debate_transcript: DebateTurn[];
  risk_score: number;
  verdict_label: string;
  executive_summary: string;
  dissent_notes: string[];
  llm_mode: "llm_backed" | "evidence_deterministic";
  stix_bundle_url: string;
}

export interface CyberHuntSummary {
  id: string;
  created_at: string;
  target_input: string;
  input_kind: string;
  risk_score: number;
  verdict_label: string;
  ioc_count: number;
}

export interface WatchlistItem {
  id: string;
  watch_type: "target_qid" | "domain_brand" | string;
  target_query: string;
  entity_qid?: string | null;
  interval_minutes: number;
  enabled: boolean;
  last_run_at?: string | null;
  next_run_at?: string | null;
  created_at: string;
}

export interface ThreatAlertItem {
  id: string;
  watchlist_id: string;
  severity: "high" | "medium" | "low";
  title: string;
  summary: string;
  evidence_url?: string | null;
  acknowledged: boolean;
  created_at: string;
}

export interface CyberDoctorResponse {
  keyless_providers: Record<string, { status: string; auth: string; role: string }>;
  keyed_providers: Record<string, { configured: boolean; env: string }>;
  feed_counts: Record<string, number>;
  scheduler_active: boolean;
}
