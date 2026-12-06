import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Clock,
  ExternalLink,
  Eye,
  Flame,
  Loader2,
  RefreshCw,
  Scissors,
  Sparkles,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import { api, Candidate, fmtDuration, fmtNumber, Settings } from "../api";

export default function TrendingPage() {
  const [tab, setTab] = useState<"new" | "queued" | "clipped" | "dismissed">("new");
  const [url, setUrl] = useState("");
  const [notice, setNotice] = useState("");
  const qc = useQueryClient();

  const { data: settings } = useQuery<Settings>({
    queryKey: ["settings"],
    queryFn: () => api("/api/settings"),
  });

  const { data: scanStatus } = useQuery<{ running: boolean }>({
    queryKey: ["discover-status"],
    queryFn: () => api("/api/discover/status"),
    refetchInterval: 3000,
  });

  const scanning = Boolean(scanStatus?.running);

  const { data: candidates = [], isLoading } = useQuery<Candidate[]>({
    queryKey: ["candidates", tab],
    queryFn: () => api(`/api/candidates?status=${tab}`),
    refetchInterval: scanning ? 3000 : 10000,
  });

  const modeMut = useMutation({
    mutationFn: (mode: "auto" | "manual") =>
      api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify({ mode }) }),
    onSuccess: (s) => {
      qc.setQueryData(["settings"], s);
      setNotice(
        s.mode === "auto"
          ? "Switched to Automatic Mode: AI will pick the highest-scoring trending videos on its own."
          : "Switched to Manual Mode: AI finds trending videos, and you choose which ones to clip."
      );
    },
  });

  const discoverMut = useMutation({
    mutationFn: () => api("/api/discover", { method: "POST" }),
    onSuccess: () => {
      setNotice("Scanning YouTube trending charts & AI-learned search keywords...");
      setTimeout(() => qc.invalidateQueries({ queryKey: ["candidates"] }), 4000);
    },
  });

  const clipMut = useMutation({
    mutationFn: (id: number) => api(`/api/candidates/${id}/clip`, { method: "POST" }),
    onSuccess: () => {
      setNotice("Added to the AI clipping queue! Watch progress in Clips Studio.");
      qc.invalidateQueries({ queryKey: ["candidates"] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (e: Error) => {
      setNotice(e.message);
      qc.invalidateQueries({ queryKey: ["candidates"] });
    },
  });

  const dismissMut = useMutation({
    mutationFn: (id: number) => api(`/api/candidates/${id}/dismiss`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["candidates"] }),
  });

  const clipUrlMut = useMutation({
    mutationFn: (u: string) => api("/api/clip-url", { method: "POST", body: JSON.stringify({ url: u }) }),
    onSuccess: () => {
      setUrl("");
      setNotice("Custom YouTube URL queued for AI clipping!");
      qc.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (e: Error) => setNotice(e.message),
  });

  const mode = settings?.mode ?? "auto";

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl lg:text-3xl font-bold tracking-tight flex items-center gap-2.5">
            <Flame className="h-7 w-7 text-orange-400" />
            <span>Trending Discovery & Video Selection</span>
          </h1>
          <p className="text-sm text-ink-400 mt-1">
            Gemini scans trending videos and ranks them by what viewers want to watch right now.
          </p>
        </div>
        <button
          onClick={() => discoverMut.mutate()}
          disabled={discoverMut.isPending || scanning}
          className="btn-primary shrink-0"
        >
          <RefreshCw className={`h-4 w-4 ${discoverMut.isPending || scanning ? "animate-spin" : ""}`} />
          <span>{scanning ? "Scanning Trending..." : "Scan Trending Now"}</span>
        </button>
      </div>

      {/* Auto vs Manual Selection Card */}
      <div className="card grid md:grid-cols-2 gap-4 items-center">
        <div className="space-y-1">
          <div className="text-sm font-semibold">Who chooses which video gets clipped?</div>
          <p className="text-xs text-ink-400 leading-relaxed">
            In <strong className="text-white">Automatic Mode</strong>, Gemini automatically clips top-ranked
            trending videos every day. In <strong className="text-white">Manual Mode</strong>, you pick any
            trending video below or paste your own YouTube link.
          </p>
        </div>
        <div className="grid grid-cols-2 gap-2.5">
          <button
            onClick={() => modeMut.mutate("auto")}
            className={`p-3 rounded-xl border text-left transition ${
              mode === "auto"
                ? "border-violet-400 bg-violet-500/20"
                : "border-white/10 bg-white/[0.02] hover:bg-white/5"
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-bold">Automatic AI</span>
              {mode === "auto" && <CheckCircle2 className="h-4 w-4 text-violet-300" />}
            </div>
            <div className="text-[11px] text-ink-400 mt-0.5">AI picks &amp; clips daily</div>
          </button>
          <button
            onClick={() => modeMut.mutate("manual")}
            className={`p-3 rounded-xl border text-left transition ${
              mode === "manual"
                ? "border-pink-400 bg-pink-500/20"
                : "border-white/10 bg-white/[0.02] hover:bg-white/5"
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-bold">Manual Choice</span>
              {mode === "manual" && <CheckCircle2 className="h-4 w-4 text-pink-300" />}
            </div>
            <div className="text-[11px] text-ink-400 mt-0.5">You click Clip on videos</div>
          </button>
        </div>
      </div>

      {/* Paste Any YouTube Link */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (url.trim()) clipUrlMut.mutate(url.trim());
        }}
        className="card flex flex-col sm:flex-row gap-2.5 items-stretch sm:items-center"
      >
        <input
          className="input flex-1"
          placeholder="Manual override: paste any YouTube video URL to clip immediately..."
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
        <button type="submit" disabled={clipUrlMut.isPending || !url.trim()} className="btn-ghost shrink-0">
          <Scissors className="h-4 w-4 text-violet-400" />
          <span>Clip URL</span>
        </button>
      </form>

      {notice && (
        <div className="rounded-xl bg-violet-500/15 border border-violet-400/25 px-4 py-2.5 text-xs text-violet-200">
          {notice}
        </div>
      )}

      {/* Status Tabs */}
      <div className="flex flex-wrap gap-2">
        {(["new", "queued", "clipped", "dismissed"] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-3.5 py-1.5 rounded-xl text-xs font-semibold capitalize transition ${
              tab === t ? "bg-violet-500 text-white" : "bg-white/5 text-ink-400 hover:text-white"
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      {/* Candidate Grid */}
      {isLoading ? (
        <div className="py-16 flex justify-center text-ink-400">
          <Loader2 className="h-5 w-5 animate-spin" />
        </div>
      ) : candidates.length === 0 ? (
        <div className="card text-center py-12 space-y-3">
          {scanning ? (
            <>
              <Loader2 className="h-8 w-8 text-violet-400 mx-auto animate-spin" />
              <div className="font-semibold">Gemini is scanning trending videos right now...</div>
              <p className="text-xs text-ink-400 max-w-md mx-auto">
                Fetching YouTube&apos;s trending chart and ranking the best viral moments. Videos will appear
                automatically in a few seconds.
              </p>
            </>
          ) : (
            <>
              <Flame className="h-8 w-8 text-ink-400 mx-auto" />
              <div className="font-semibold">No videos in &ldquo;{tab}&rdquo;</div>
              <p className="text-xs text-ink-400 max-w-md mx-auto">
                Click &ldquo;Scan Trending Now&rdquo; to pull fresh high-velocity videos from YouTube and
                rank them with Gemini AI.
              </p>
            </>
          )}
        </div>
      ) : (
        <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-5">
          {candidates.map((c) => (
            <div key={c.id} className="card p-0 overflow-hidden flex flex-col">
              <div className="relative aspect-video bg-black">
                {c.thumbnail && (
                  <img src={c.thumbnail} alt={c.title} className="w-full h-full object-cover" loading="lazy" />
                )}
                <div className="absolute top-2.5 left-2.5 px-2.5 py-1 rounded-full bg-black/80 backdrop-blur text-xs font-bold flex items-center gap-1 text-violet-300">
                  <Sparkles className="h-3 w-3" />
                  <span>{c.score}</span>
                </div>
                {c.license === "creativeCommon" && (
                  <div className="absolute top-2.5 right-2.5 px-2 py-0.5 rounded-md bg-emerald-500/90 text-[10px] font-bold text-black">
                    CC LICENSE
                  </div>
                )}
                <div className="absolute bottom-2 right-2 px-2 py-0.5 rounded bg-black/80 text-[11px] font-medium flex items-center gap-1">
                  <Clock className="h-3 w-3" />
                  {fmtDuration(c.duration_s)}
                </div>
              </div>

              <div className="p-4 flex-1 flex flex-col gap-3">
                <div>
                  <h3 className="font-semibold text-sm line-clamp-2 leading-snug">{c.title}</h3>
                  <div className="text-xs text-ink-400 mt-1">{c.channel_title}</div>
                </div>

                <div className="flex items-center gap-4 text-xs text-slate-300">
                  <span className="flex items-center gap-1">
                    <Eye className="h-3.5 w-3.5 text-ink-400" />
                    {fmtNumber(c.views)}
                  </span>
                  <span className="flex items-center gap-1">
                    <ThumbsUp className="h-3.5 w-3.5 text-ink-400" />
                    {fmtNumber(c.likes)}
                  </span>
                  <a
                    href={`https://www.youtube.com/watch?v=${c.video_id}`}
                    target="_blank"
                    rel="noreferrer"
                    className="ml-auto text-ink-400 hover:text-white flex items-center gap-1"
                  >
                    Watch <ExternalLink className="h-3 w-3" />
                  </a>
                </div>

                {c.ai_reason && (
                  <div className="rounded-xl bg-violet-500/10 border border-violet-500/20 p-2.5 text-xs text-violet-200 leading-relaxed">
                    <span className="font-semibold text-violet-300">Gemini: </span>
                    {c.ai_reason}
                  </div>
                )}

                {tab === "new" && (
                  <div className="mt-auto pt-2 flex gap-2">
                    <button
                      onClick={() => clipMut.mutate(c.id)}
                      disabled={clipMut.isPending}
                      className="btn-primary flex-1 text-xs"
                    >
                      <Scissors className="h-3.5 w-3.5" />
                      <span>Clip Now</span>
                    </button>
                    <button
                      onClick={() => dismissMut.mutate(c.id)}
                      className="btn-ghost px-3 text-xs"
                      title="Skip video"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
