import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ExternalLink,
  Film,
  History,
  Loader2,
  RefreshCw,
  RotateCcw,
  Search,
  Shield,
  Upload,
  Video,
} from "lucide-react";
import { api, fmtNumber, fmtRelative, HistoryItem } from "../api";

function fmtDate(ts?: number | null): string {
  if (!ts) return "Unknown date";
  try {
    return new Date(ts * 1000).toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return "Unknown date";
  }
}

export default function HistoryPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<"all" | "uploaded" | "clipped">("all");
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [notice, setNotice] = useState("");

  const { data, isLoading, isFetching, refetch } = useQuery<HistoryItem[]>({
    queryKey: ["history"],
    queryFn: () => api<HistoryItem[]>("/api/history"),
    refetchInterval: 20000,
  });

  const reclipMut = useMutation({
    mutationFn: (videoId: string) =>
      api<{ ok: boolean }>(`/api/history/${encodeURIComponent(videoId)}`, { method: "DELETE" }),
    onSuccess: (_, videoId) => {
      setConfirmId(null);
      setNotice(`Removed ${videoId} from duplicate guard — you can now re-clip this video if needed.`);
      qc.invalidateQueries({ queryKey: ["history"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      setTimeout(() => setNotice(""), 4500);
    },
    onError: (e: Error) => {
      setConfirmId(null);
      setNotice(`Failed to update history: ${e.message}`);
    },
  });

  const items = useMemo(() => (Array.isArray(data) ? data : []), [data]);

  const stats = useMemo(() => {
    let totalClips = 0;
    let totalUploads = 0;
    for (const item of items) {
      totalClips += item.clip_count || 0;
      totalUploads += Math.max(item.uploaded_count || 0, (item.youtube_ids || []).length);
    }
    return {
      uniqueVideos: items.length,
      totalClips,
      totalUploads,
    };
  }, [items]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((item) => {
      const uploads = Math.max(item.uploaded_count || 0, (item.youtube_ids || []).length);
      if (filter === "uploaded" && uploads === 0) return false;
      if (filter === "clipped" && uploads > 0) return false;
      if (!q) return true;
      return (
        (item.title || "").toLowerCase().includes(q) ||
        (item.channel_title || "").toLowerCase().includes(q) ||
        item.video_id.toLowerCase().includes(q)
      );
    });
  }, [items, search, filter]);

  if (isLoading) {
    return (
      <div className="py-20 flex justify-center text-ink-400">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl lg:text-3xl font-bold tracking-tight flex items-center gap-2.5">
            <History className="h-7 w-7 text-violet-400" />
            <span>Clipped Video History</span>
          </h1>
          <p className="text-sm text-ink-400 mt-1">
            Permanent record of every video clipped under your Gmail account. Duplicate protection ensures no source
            video is clipped twice automatically.
          </p>
        </div>
        <button
          type="button"
          onClick={() => refetch()}
          disabled={isFetching}
          className="btn-ghost shrink-0 text-xs"
        >
          <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} />
          <span>Refresh</span>
        </button>
      </div>

      {notice && (
        <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/25 px-4 py-2.5 text-xs text-emerald-200 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{notice}</span>
        </div>
      )}

      {/* Summary Stats */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="card flex items-center gap-4">
          <div className="h-11 w-11 rounded-xl bg-violet-500/15 border border-violet-400/20 flex items-center justify-center shrink-0">
            <Video className="h-5 w-5 text-violet-400" />
          </div>
          <div>
            <div className="text-xs text-ink-400">Unique Videos Clipped</div>
            <div className="text-2xl font-bold tracking-tight">{fmtNumber(stats.uniqueVideos)}</div>
          </div>
        </div>

        <div className="card flex items-center gap-4">
          <div className="h-11 w-11 rounded-xl bg-pink-500/15 border border-pink-400/20 flex items-center justify-center shrink-0">
            <Film className="h-5 w-5 text-pink-400" />
          </div>
          <div>
            <div className="text-xs text-ink-400">Total Clips Created</div>
            <div className="text-2xl font-bold tracking-tight">{fmtNumber(stats.totalClips)}</div>
          </div>
        </div>

        <div className="card flex items-center gap-4">
          <div className="h-11 w-11 rounded-xl bg-emerald-500/15 border border-emerald-400/20 flex items-center justify-center shrink-0">
            <Upload className="h-5 w-5 text-emerald-400" />
          </div>
          <div>
            <div className="text-xs text-ink-400">Total YouTube Uploads</div>
            <div className="text-2xl font-bold tracking-tight">{fmtNumber(stats.totalUploads)}</div>
          </div>
        </div>
      </div>

      {/* Search & Filter Bar */}
      <div className="card p-4 flex flex-col md:flex-row md:items-center gap-3">
        <div className="relative flex-1">
          <Search className="h-4 w-4 text-ink-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by video title, channel name, or YouTube video ID..."
            className="input pl-9"
          />
        </div>
        <div className="flex items-center gap-1.5 rounded-xl bg-ink-950 border border-white/10 p-1 text-xs font-medium self-start md:self-auto">
          {(
            [
              { id: "all", label: `All (${items.length})` },
              { id: "uploaded", label: "Uploaded" },
              { id: "clipped", label: "Clipped Only" },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setFilter(tab.id)}
              className={`px-3 py-1.5 rounded-lg transition cursor-pointer ${
                filter === tab.id ? "bg-violet-500/25 text-white" : "text-ink-400 hover:text-white"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Clipped Videos Grid */}
      {filtered.length === 0 ? (
        <div className="card py-14 text-center space-y-2">
          <Shield className="h-8 w-8 text-violet-400/70 mx-auto" />
          <div className="font-semibold text-sm">
            {items.length === 0 ? "No clipped videos recorded yet" : "No matching videos in your history"}
          </div>
          <p className="text-xs text-ink-400 max-w-md mx-auto">
            {items.length === 0
              ? "Whenever Auto AI or Manual mode clips a YouTube video, it is permanently logged here and synced to your connected Google Drive so it will never be clipped twice."
              : "Try clearing your search query or switching the filter above."}
          </p>
        </div>
      ) : (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {filtered.map((item) => {
            const thumb = item.thumbnail || `https://i.ytimg.com/vi/${item.video_id}/hqdefault.jpg`;
            const ytIds = Array.isArray(item.youtube_ids) ? item.youtube_ids : [];
            const uploads = Math.max(item.uploaded_count || 0, ytIds.length);
            const ts = item.updated_at || item.created_at;
            const isConfirming = confirmId === item.video_id;

            return (
              <div key={item.video_id} className="card p-0 overflow-hidden flex flex-col">
                <div className="relative aspect-video bg-ink-950 overflow-hidden">
                  <img
                    src={thumb}
                    alt={item.title || item.video_id}
                    loading="lazy"
                    className="w-full h-full object-cover"
                  />
                  <div className="absolute top-2.5 left-2.5 flex items-center gap-1.5">
                    <span className="px-2 py-0.5 rounded-md bg-black/75 backdrop-blur text-[11px] font-semibold text-white">
                      {item.clip_count || 0} {item.clip_count === 1 ? "clip" : "clips"}
                    </span>
                    {uploads > 0 && (
                      <span className="px-2 py-0.5 rounded-md bg-emerald-500/85 text-[11px] font-semibold text-white">
                        {uploads} uploaded
                      </span>
                    )}
                  </div>
                </div>

                <div className="p-4 flex-1 flex flex-col justify-between gap-3">
                  <div className="space-y-1.5">
                    <h3 className="font-semibold text-sm leading-snug line-clamp-2 text-white">
                      {item.title || `YouTube Video (${item.video_id})`}
                    </h3>
                    <div className="flex items-center justify-between gap-2 text-xs text-ink-400">
                      <span className="truncate">{item.channel_title || "YouTube Channel"}</span>
                      <span className="shrink-0" title={fmtDate(ts)}>
                        {fmtRelative(ts) || fmtDate(ts)}
                      </span>
                    </div>
                    <div className="text-[11px] text-ink-400/90 flex items-center justify-between">
                      <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-white/5">
                        ID: {item.video_id}
                      </span>
                      <span>{fmtDate(ts)}</span>
                    </div>
                  </div>

                  {/* Links & Uploaded Shorts */}
                  <div className="space-y-2 pt-2 border-t border-white/5">
                    <div className="flex flex-wrap gap-1.5">
                      <a
                        href={`https://www.youtube.com/watch?v=${encodeURIComponent(item.video_id)}`}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white/5 hover:bg-white/10 text-[11px] font-medium text-slate-200 transition"
                      >
                        <ExternalLink className="h-3 w-3 text-violet-400" />
                        <span>Original Video</span>
                      </a>
                      {ytIds.map((ytId, idx) => (
                        <a
                          key={ytId}
                          href={`https://youtube.com/shorts/${encodeURIComponent(ytId)}`}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-400/20 text-[11px] font-medium text-emerald-200 transition"
                        >
                          <ExternalLink className="h-3 w-3" />
                          <span>Short #{idx + 1}</span>
                        </a>
                      ))}
                    </div>

                    {/* Allow Re-clip Action */}
                    <div className="flex items-center justify-end pt-1">
                      {isConfirming ? (
                        <div className="flex items-center gap-1.5 w-full justify-end">
                          <button
                            type="button"
                            onClick={() => setConfirmId(null)}
                            className="btn-ghost text-[11px] px-2.5 py-1"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            disabled={reclipMut.isPending}
                            onClick={() => reclipMut.mutate(item.video_id)}
                            className="btn-danger text-[11px] px-2.5 py-1"
                          >
                            {reclipMut.isPending ? (
                              <Loader2 className="h-3 w-3 animate-spin" />
                            ) : (
                              <RotateCcw className="h-3 w-3" />
                            )}
                            <span>Confirm Re-clip</span>
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmId(item.video_id)}
                          className="text-[11px] text-ink-400 hover:text-amber-300 inline-flex items-center gap-1 transition cursor-pointer"
                          title="Remove from duplicate-clip guard so ClipMind can clip this video again"
                        >
                          <RotateCcw className="h-3 w-3" />
                          <span>Allow Re-clip</span>
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
