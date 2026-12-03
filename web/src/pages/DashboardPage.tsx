import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  Brain,
  CalendarClock,
  Eye,
  Film,
  Flame,
  Loader2,
  Scissors,
  Sparkles,
  ThumbsUp,
  Upload,
} from "lucide-react";
import { api, apiUrl, DashboardData, fmtDateTime, fmtNumber, fmtRelative } from "../api";

export default function DashboardPage() {
  const [url, setUrl] = useState("");
  const [feedback, setFeedback] = useState("");
  const [uploading, setUploading] = useState(false);
  const qc = useQueryClient();

  const { data, isLoading } = useQuery<DashboardData>({
    queryKey: ["dashboard"],
    queryFn: () => api("/api/dashboard"),
    refetchInterval: 3000,
  });

  const clipUrlMut = useMutation({
    mutationFn: (u: string) => api("/api/clip-url", { method: "POST", body: JSON.stringify({ url: u }) }),
    onSuccess: () => {
      setUrl("");
      setFeedback("Queued! Gemini is downloading, transcribing, and clipping this video.");
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  const discoverMut = useMutation({
    mutationFn: () => api("/api/discover", { method: "POST" }),
    onSuccess: () => {
      setFeedback("Trending scan started in background.");
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });

  const learnMut = useMutation({
    mutationFn: () => api("/api/learning/run", { method: "POST" }),
    onSuccess: () => {
      setFeedback("Daily AI self-training started. Gemini is researching today's trends.");
      qc.invalidateQueries({ queryKey: ["learning"] });
    },
  });

  async function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploading(true);
    setFeedback(`Uploading "${file.name}" for Gemini AI clipping...`);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await fetch(apiUrl("/api/clip-upload"), {
        method: "POST",
        credentials: "include",
        body: fd,
      });
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        throw new Error(d.detail || `Upload failed (${res.status})`);
      }
      setFeedback(`Uploaded "${file.name}"! Gemini is transcribing, picking viral moments, and rendering clips.`);
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  if (isLoading || !data) {
    return (
      <div className="flex items-center justify-center py-24 text-ink-400 gap-2">
        <Loader2 className="h-5 w-5 animate-spin" />
        <span>Loading ClipMind studio...</span>
      </div>
    );
  }

  const readyCount = data.counts.ready || 0;
  const scheduledCount = data.counts.scheduled || 0;
  const publishedCount = data.counts.published || 0;

  return (
    <div className="space-y-6">
      {/* Header & Quick Actions */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl lg:text-3xl font-bold tracking-tight">Autopilot Command Center</h1>
          <p className="text-sm text-ink-400 mt-0.5">
            Mode:{" "}
            <span className="text-white font-semibold">
              {data.settings.mode === "auto" ? "Full Automation (AI chooses videos)" : "Manual Video Selection"}
            </span>{" "}
            · Auto-Post:{" "}
            <span className={data.settings.auto_upload ? "text-emerald-400 font-semibold" : "text-amber-300"}>
              {data.settings.auto_upload ? "ON (Peak Time)" : "Review First"}
            </span>
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => discoverMut.mutate()}
            disabled={discoverMut.isPending}
            className="btn-ghost"
          >
            <Flame className="h-4 w-4 text-orange-400" />
            <span>Scan Trending</span>
          </button>
          <button
            onClick={() => learnMut.mutate()}
            disabled={learnMut.isPending}
            className="btn-primary"
          >
            <Brain className="h-4 w-4" />
            <span>Train AI Today</span>
          </button>
        </div>
      </div>

      {/* Quick Clip Any YouTube Link or Upload a Video */}
      <div className="card space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Scissors className="h-4 w-4 text-violet-400" />
            <span>Instant Clip — Paste a YouTube URL or Upload a Video</span>
          </div>
          <label className={`btn-ghost text-xs py-1.5 cursor-pointer ${uploading ? "opacity-50 pointer-events-none" : ""}`}>
            {uploading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5 text-pink-400" />}
            <span>{uploading ? "Uploading..." : "Upload Video File (MP4)"}</span>
            <input
              type="file"
              accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.mkv,.webm"
              className="hidden"
              onChange={handleFileUpload}
              disabled={uploading}
            />
          </label>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (url.trim()) clipUrlMut.mutate(url.trim());
          }}
          className="flex flex-col sm:flex-row gap-2.5"
        >
          <input
            className="input flex-1"
            placeholder="https://www.youtube.com/watch?v=..."
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
          <button type="submit" disabled={clipUrlMut.isPending || !url.trim()} className="btn-primary shrink-0">
            {clipUrlMut.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
            <span>Clip with Gemini AI</span>
          </button>
        </form>
        {feedback && <p className="text-xs text-violet-300">{feedback}</p>}
      </div>

      {/* Stats Grid */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard icon={Film} label="Clips Ready" value={String(readyCount)} sub={`${scheduledCount} scheduled`} color="text-violet-400" />
        <StatCard icon={Flame} label="Trending Queue" value={String(data.candidates_new)} sub="AI-ranked videos" color="text-orange-400" />
        <StatCard icon={Eye} label="Channel Views" value={fmtNumber(data.total_views)} sub={`${publishedCount} live clips`} color="text-emerald-400" />
        <StatCard icon={ThumbsUp} label="Total Likes" value={fmtNumber(data.total_likes)} sub={`Brain Day ${data.brain.day}`} color="text-pink-400" />
      </div>

      {/* Active Jobs */}
      {data.active_jobs.length > 0 && (
        <div className="card space-y-3 border-violet-500/30">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Loader2 className="h-4 w-4 text-violet-400 animate-spin" />
              <span>AI Pipeline Working ({data.active_jobs.length})</span>
            </div>
            <Link to="/clips" className="text-xs text-violet-300 hover:underline flex items-center gap-1">
              Open Studio <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          <div className="space-y-2.5">
            {data.active_jobs.map((j) => (
              <div key={j.id} className="rounded-xl bg-ink-950/70 p-3 space-y-2">
                <div className="flex items-center justify-between text-xs gap-2">
                  <span className="font-medium truncate">{j.title || j.source_url || j.video_id}</span>
                  <span className="text-violet-300 shrink-0">{j.progress}%</span>
                </div>
                <div className="h-2 rounded-full bg-white/10 overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-violet-500 to-pink-500 transition-all duration-500"
                    style={{ width: `${Math.max(4, j.progress)}%` }}
                  />
                </div>
                <div className="text-[11px] text-ink-400">{j.message}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Two columns: AI Brain Summary + Upcoming Peak Posts */}
      <div className="grid lg:grid-cols-2 gap-6">
        <div className="card space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <Brain className="h-4 w-4 text-pink-400" />
              <span>Today&apos;s AI Self-Training (Day {data.brain.day})</span>
            </div>
            <Link to="/brain" className="text-xs text-violet-300 hover:underline flex items-center gap-1">
              Full Brain <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          <p className="text-sm text-slate-300 leading-relaxed">
            {data.brain.summary ||
              "Gemini hasn't completed its first daily internet research yet. Click 'Train AI Today' above to start learning current trends, hooks, and posting hours."}
          </p>
          {data.brain.trending_topics.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {data.brain.trending_topics.map((t) => (
                <span key={t} className="px-2.5 py-1 rounded-full bg-violet-500/15 text-violet-200 text-xs">
                  {t}
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="card space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <CalendarClock className="h-4 w-4 text-emerald-400" />
              <span>Upcoming Peak-Time Posts</span>
            </div>
            <Link to="/schedule" className="text-xs text-violet-300 hover:underline flex items-center gap-1">
              Heatmap <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          {data.upcoming.length === 0 ? (
            <p className="text-sm text-ink-400">
              No scheduled uploads yet. Create clips in Trending or enable Auto-Post in Settings.
            </p>
          ) : (
            <div className="space-y-2.5">
              {data.upcoming.map((c) => (
                <div key={c.id} className="flex items-center justify-between gap-3 rounded-xl bg-white/[0.03] p-3">
                  <div className="min-w-0">
                    <div className="text-sm font-medium truncate">{c.title}</div>
                    <div className="text-xs text-ink-400">
                      Style: {c.style?.palette} · {c.style?.animation}
                    </div>
                  </div>
                  <div className="text-xs font-semibold text-emerald-300 shrink-0">
                    {fmtDateTime(c.publish_at)}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Live Activity Feed */}
      <div className="card space-y-3">
        <div className="flex items-center gap-2 font-semibold text-sm">
          <Activity className="h-4 w-4 text-violet-400" />
          <span>Recent AI Activity</span>
        </div>
        {data.activity.length === 0 ? (
          <p className="text-xs text-ink-400">No activity recorded yet.</p>
        ) : (
          <div className="divide-y divide-white/5">
            {data.activity.map((a) => (
              <div key={a.id} className="py-2.5 flex items-start justify-between gap-4 text-xs">
                <div className="flex items-start gap-2.5">
                  <span
                    className={`mt-1 h-2 w-2 rounded-full shrink-0 ${
                      a.kind.includes("error") || a.kind.includes("fail")
                        ? "bg-red-400"
                        : a.kind === "upload"
                        ? "bg-emerald-400"
                        : "bg-violet-400"
                    }`}
                  />
                  <span className="text-slate-200">{a.message}</span>
                </div>
                <span className="text-ink-400 shrink-0">{fmtRelative(a.created_at)}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function StatCard({
  icon: Icon,
  label,
  value,
  sub,
  color,
}: {
  icon: React.ComponentType<{ className?: string }>;
  label: string;
  value: string;
  sub: string;
  color: string;
}) {
  return (
    <div className="card p-4 space-y-2">
      <div className="flex items-center justify-between text-xs text-ink-400">
        <span>{label}</span>
        <Icon className={`h-4 w-4 ${color}`} />
      </div>
      <div className="text-2xl font-bold">{value}</div>
      <div className="text-[11px] text-ink-400">{sub}</div>
    </div>
  );
}
