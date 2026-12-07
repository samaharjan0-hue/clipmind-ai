// API client & shared TypeScript types for ClipMind AI

const SERVER_KEY = "clipmind_server_url";

export function getApiBase(): string {
  const saved = localStorage.getItem(SERVER_KEY)?.trim().replace(/\/+$/, "");
  if (saved) return saved;
  const env = (import.meta.env.VITE_API_BASE as string | undefined)?.trim().replace(/\/+$/, "");
  return env || "";
}

export function setApiBase(url: string): void {
  const clean = url.trim().replace(/\/+$/, "");
  if (clean) localStorage.setItem(SERVER_KEY, clean);
  else localStorage.removeItem(SERVER_KEY);
}

export function apiUrl(path: string): string {
  const base = getApiBase();
  return `${base}${path.startsWith("/") ? path : `/${path}`}`;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T = unknown>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiUrl(path), {
    credentials: "include",
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers || {}),
    },
    ...init,
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      msg = data.detail || data.message || msg;
    } catch {
      const txt = await res.text().catch(() => "");
      if (txt) msg = txt.slice(0, 200);
    }
    throw new ApiError(res.status, msg);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export function isNativeApp(): boolean {
  const w = window as unknown as { Capacitor?: { isNativePlatform?: () => boolean } };
  return Boolean(w.Capacitor?.isNativePlatform?.());
}

export async function startGoogleLogin(): Promise<void> {
  const base = getApiBase();
  if (isNativeApp()) {
    const loginUrl = `${base}/api/auth/login?app_login=1`;
    const { Browser } = await import("@capacitor/browser");
    await Browser.open({ url: loginUrl });
    return;
  }
  window.location.href = apiUrl("/api/auth/login");
}

// ------------------------------------------------------------------ types
export interface ServerConfig {
  google_configured: boolean;
  server_gemini_key: boolean;
  public_url: string;
  redirect_uri: string;
  open_worldwide?: boolean;
}

export interface WorldMeta {
  regions: { code: string; name: string }[];
  languages: { code: string; name: string }[];
}

export interface UserProfile {
  id: string;
  email: string;
  name?: string;
  picture?: string;
  channel_id?: string | null;
  channel_title?: string | null;
  channel_thumb?: string | null;
  can_upload: boolean;
  drive_connected?: boolean;
}

export interface Settings {
  mode: "auto" | "manual";
  niche: string;
  keywords: string[];
  region: string;
  language: string;
  timezone: string;
  audience_timezone: string;
  categories: string[];
  cc_only: boolean;
  min_views: number;
  min_source_minutes: number;
  max_source_minutes: number;
  daily_videos: number;
  clips_per_video: number;
  daily_upload_limit: number;
  min_gap_hours: number;
  clip_min_seconds: number;
  clip_max_seconds: number;
  format: "short" | "landscape";
  auto_upload: boolean;
  drive_backup: boolean;
  discovery_interval_hours: number;
  learning_hour: number;
  made_for_kids: boolean;
  credit_original: boolean;
  gemini_api_key: string;
  gemini_api_key_set?: boolean;
  youtube_cookies?: string;
  youtube_cookies_set?: boolean;
  download_proxy?: string;
  download_proxy_set?: boolean;
  upload_proxy?: string;
  upload_proxy_set?: boolean;
}

export interface HistoryItem {
  video_id: string;
  title?: string | null;
  channel_title?: string | null;
  thumbnail?: string | null;
  clip_count: number;
  uploaded_count: number;
  youtube_ids: string[];
  created_at: number;
  updated_at: number;
}

export interface ProxyTestResult {
  ok: boolean;
  ip?: string;
  detail?: string;
}

export interface DriveSyncSummary {
  synced: boolean;
  file_id?: string;
  history_count?: number;
  reason?: string;
}

export interface DriveRestoreSummary {
  restored: boolean;
  file_id?: string;
  reason?: string;
  restored_settings?: boolean;
  restored_history?: number;
  restored_memory?: boolean;
  restored_slot_stats?: number;
}

export interface DriveSyncResult {
  ok: boolean;
  message?: string;
  synced?: DriveSyncSummary;
  restored?: DriveRestoreSummary;
}

export interface Candidate {
  id: number;
  video_id: string;
  title: string;
  channel_title: string;
  thumbnail: string;
  duration_s: number;
  views: number;
  likes: number;
  comments: number;
  published_at: string;
  license: string;
  score: number;
  ai_reason: string;
  source: string;
  status: string;
  created_at: number;
}

export interface Job {
  id: number;
  candidate_id?: number;
  video_id?: string;
  source_url?: string;
  title?: string;
  trigger: string;
  status: string;
  progress: number;
  message?: string;
  error?: string;
  created_at: number;
  updated_at: number;
}

export interface ClipStyle {
  palette?: string;
  font?: string;
  animation?: string;
  position?: string;
  layout?: string;
  grade?: string;
  uppercase?: boolean;
  progress_bar?: boolean;
  text?: string;
  accent?: string;
  outline?: string;
  bg?: string;
}

export interface ClipStats {
  views: number;
  likes: number;
  comments: number;
  privacy?: string;
}

export interface Clip {
  id: number;
  job_id?: number;
  video_id?: string;
  source_title?: string;
  source_channel?: string;
  start: number;
  end: number;
  title: string;
  description: string;
  hashtags: string[];
  hook?: string;
  mood?: string;
  viral_score?: number;
  why?: string;
  style: ClipStyle;
  style_sig?: string;
  drive_file_id?: string | null;
  youtube_id?: string | null;
  status: "ready" | "scheduled" | "published" | "rejected";
  publish_at?: string | null;
  stats?: ClipStats | null;
  error?: string | null;
  created_at: number;
  video_url: string;
  thumb_url?: string | null;
}

export interface ActivityItem {
  id: number;
  kind: string;
  message: string;
  created_at: number;
}

export interface DashboardData {
  counts: Record<string, number>;
  total_views: number;
  total_likes: number;
  candidates_new: number;
  active_jobs: Job[];
  upcoming: Clip[];
  activity: ActivityItem[];
  brain: {
    summary?: string;
    day: number;
    learned_at?: string;
    trending_topics: string[];
  };
  settings: Settings;
}

export interface ScheduleData {
  region?: string;
  user_timezone?: string;
  audience_timezone: string;
  next_peak?: string | null;
  heatmap: number[][];
  scheduled: Clip[];
  published: Clip[];
}

export interface BrainEntry {
  id: number;
  created_at: number;
  data: {
    day?: number;
    learned_at?: string;
    summary?: string;
    trending_topics?: string[];
    search_keywords?: string[];
    hook_formulas?: string[];
    title_tips?: string[];
    editing_trends?: string[];
    style_preferences?: Record<string, string[]>;
    best_posting_hours_local?: number[];
    viewer_insights?: string[];
    avoid?: string[];
    policy_notes?: string[];
  };
  sources: { title?: string; url: string }[];
}

export interface LearningData {
  history: BrainEntry[];
  running: boolean;
  last_error?: string | null;
}

export interface ChatMessage {
  id: number;
  role: "user" | "model";
  content: string;
  created_at: number;
}

// ---------------------------------------------------------------- helpers
export function fmtNumber(n?: number | null): string {
  if (!n) return "0";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

export function fmtDuration(sec?: number | null): string {
  if (!sec || sec < 0) return "0:00";
  const s = Math.round(sec);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  return `${m}:${String(r).padStart(2, "0")}`;
}

export function fmtRelative(ts?: number | null): string {
  if (!ts) return "";
  const diff = Math.max(0, Math.floor(Date.now() / 1000 - ts));
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

export function fmtDateTime(iso?: string | null): string {
  if (!iso) return "Not scheduled";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}
