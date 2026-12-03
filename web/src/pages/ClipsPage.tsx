import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CalendarClock,
  Check,
  Download,
  Edit3,
  ExternalLink,
  Film,
  HardDrive,
  Loader2,
  Palette,
  RefreshCw,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api, apiUrl, Clip, fmtDateTime, fmtDuration, fmtNumber, Job } from "../api";

export default function ClipsPage() {
  const [filter, setFilter] = useState<string>("");
  const [editing, setEditing] = useState<Clip | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [hashtags, setHashtags] = useState("");
  const [customWhen, setCustomWhen] = useState<Record<number, string>>({});
  const [toast, setToast] = useState("");
  const qc = useQueryClient();

  const { data: clips = [], isLoading } = useQuery<Clip[]>({
    queryKey: ["clips", filter],
    queryFn: () => api(`/api/clips${filter ? `?status=${filter}` : ""}`),
    refetchInterval: 8000,
  });

  const { data: jobs = [] } = useQuery<Job[]>({
    queryKey: ["jobs"],
    queryFn: () => api("/api/jobs"),
    refetchInterval: 2000,
  });

  const publishMut = useMutation({
    mutationFn: ({ id, when }: { id: number; when: string }) =>
      api(`/api/clips/${id}/publish`, { method: "POST", body: JSON.stringify({ when }) }),
    onSuccess: (_res, vars) => {
      setToast(
        vars.when === "now"
          ? "Uploaded and published live on your YouTube channel!"
          : "Uploaded to YouTube and scheduled for peak viewer time!"
      );
      qc.invalidateQueries({ queryKey: ["clips"] });
      qc.invalidateQueries({ queryKey: ["schedule"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (e: Error) => setToast(`Upload failed: ${e.message}`),
  });

  const driveMut = useMutation({
    mutationFn: (id: number) => api(`/api/clips/${id}/drive`, { method: "POST" }),
    onSuccess: () => {
      setToast("Saved clip to your Gmail Google Drive (ClipMind AI Clips folder).");
      qc.invalidateQueries({ queryKey: ["clips"] });
    },
    onError: (e: Error) => setToast(`Drive backup failed: ${e.message}`),
  });

  const editMut = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) =>
      api(`/api/clips/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: () => {
      setEditing(null);
      setToast("Clip details updated.");
      qc.invalidateQueries({ queryKey: ["clips"] });
    },
  });

  const delMut = useMutation({
    mutationFn: (id: number) => api(`/api/clips/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["clips"] }),
  });

  const retryJobMut = useMutation({
    mutationFn: (id: number) => api(`/api/jobs/${id}/retry`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const deleteJobMut = useMutation({
    mutationFn: (id: number) => api(`/api/jobs/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  function openEdit(c: Clip) {
    setEditing(c);
    setTitle(c.title);
    setDescription(c.description);
    setHashtags((c.hashtags || []).join(" "));
  }

  const recentJobs = jobs.slice(0, 6);

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl lg:text-3xl font-bold tracking-tight flex items-center gap-2.5">
            <Film className="h-7 w-7 text-violet-400" />
            <span>Clips Studio</span>
          </h1>
          <p className="text-sm text-ink-400 mt-1">
            Every clip is rendered with a unique style, animated subtitles, and normalized clear audio.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {[
            { k: "", l: "All" },
            { k: "ready", l: "Ready" },
            { k: "scheduled", l: "Scheduled" },
            { k: "published", l: "Published" },
          ].map((t) => (
            <button
              key={t.k}
              onClick={() => setFilter(t.k)}
              className={`px-3.5 py-1.5 rounded-xl text-xs font-semibold transition ${
                filter === t.k ? "bg-violet-500 text-white" : "bg-white/5 text-ink-400 hover:text-white"
              }`}
            >
              {t.l}
            </button>
          ))}
        </div>
      </div>

      {toast && (
        <div className="rounded-xl bg-violet-500/15 border border-violet-400/25 px-4 py-2.5 text-xs text-violet-200 flex items-center justify-between gap-2">
          <span>{toast}</span>
          <button onClick={() => setToast("")}>
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Jobs Pipeline Section */}
      {recentJobs.length > 0 && (
        <div className="card space-y-3">
          <div className="text-xs font-semibold uppercase tracking-wide text-ink-400">
            Clipping Pipeline Queue
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {recentJobs.map((j) => (
              <div key={j.id} className="rounded-xl bg-ink-950/70 border border-white/5 p-3 space-y-2">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="font-medium truncate">{j.title || j.source_url || j.video_id}</span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase shrink-0 ${
                      j.status === "done"
                        ? "bg-emerald-500/20 text-emerald-300"
                        : j.status === "failed"
                        ? "bg-red-500/20 text-red-300"
                        : "bg-violet-500/20 text-violet-300"
                    }`}
                  >
                    {j.status}
                  </span>
                </div>
                {j.status !== "done" && j.status !== "failed" && (
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-slate-300 truncate">{j.message || "Working..."}</span>
                      <span className="font-bold text-violet-300 tabular-nums shrink-0 ml-2">
                        {Math.min(100, Math.max(0, Math.round(j.progress || 0)))}%
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-white/10 overflow-hidden">
                      <div
                        className="h-full bg-gradient-to-r from-violet-500 to-pink-500 transition-all duration-500"
                        style={{ width: `${Math.max(4, Math.min(100, j.progress || 0))}%` }}
                      />
                    </div>
                  </div>
                )}
                {(j.status === "done" || j.status === "failed") && (
                  <div className="text-[11px] text-ink-400 line-clamp-2" title={j.error || j.message}>
                    {j.error ? j.error : j.message}
                  </div>
                )}
                {(j.status === "failed" || j.status === "done") && (
                  <div className="flex items-center gap-2 pt-1">
                    {j.status === "failed" && (
                      <button onClick={() => retryJobMut.mutate(j.id)} className="btn-ghost py-1 px-2.5 text-[11px]">
                        <RefreshCw className="h-3 w-3" /> Retry
                      </button>
                    )}
                    <button
                      onClick={() => deleteJobMut.mutate(j.id)}
                      className="btn-danger py-1 px-2.5 text-[11px] ml-auto"
                      title="Remove from queue"
                    >
                      <Trash2 className="h-3 w-3" /> Dismiss
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Clips Grid */}
      {isLoading ? (
        <div className="py-16 flex justify-center text-ink-400">
          <Loader2 className="h-5 w-5 animate-spin" />
        </div>
      ) : clips.length === 0 ? (
        <div className="card text-center py-14 space-y-2">
          <Film className="h-9 w-9 text-ink-400 mx-auto" />
          <div className="font-semibold">No clips generated yet</div>
          <p className="text-xs text-ink-400 max-w-md mx-auto">
            Head to Trending to pick a video (or paste any YouTube URL on Dashboard) and let Gemini cut
            subtitled clips for you.
          </p>
        </div>
      ) : (
        <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-6">
          {clips.map((c) => (
            <div key={c.id} className="card p-0 overflow-hidden flex flex-col">
              {/* Video Player */}
              <div className="relative bg-black flex items-center justify-center max-h-[420px]">
                <video
                  src={apiUrl(c.video_url)}
                  poster={c.thumb_url ? apiUrl(c.thumb_url) : undefined}
                  controls
                  preload="metadata"
                  className="w-full max-h-[420px] object-contain"
                />
                <div className="absolute top-2.5 left-2.5 flex items-center gap-1.5">
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase backdrop-blur ${
                      c.status === "published"
                        ? "bg-emerald-500/90 text-black"
                        : c.status === "scheduled"
                        ? "bg-amber-400/90 text-black"
                        : "bg-violet-500/90 text-white"
                    }`}
                  >
                    {c.status}
                  </span>
                  {c.viral_score ? (
                    <span className="px-2 py-0.5 rounded-full bg-black/75 text-[10px] font-bold text-violet-300 flex items-center gap-1">
                      <Sparkles className="h-2.5 w-2.5" /> {Math.round(c.viral_score)}
                    </span>
                  ) : null}
                </div>
              </div>

              <div className="p-4 flex-1 flex flex-col gap-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="font-semibold text-sm leading-snug">{c.title}</h3>
                    <div className="text-[11px] text-ink-400 mt-0.5">
                      {fmtDuration(c.end - c.start)} · Mood: {c.mood || "engaging"}
                    </div>
                  </div>
                  <button
                    onClick={() => openEdit(c)}
                    className="p-1.5 rounded-lg hover:bg-white/10 text-ink-400 hover:text-white shrink-0"
                    title="Edit title & tags"
                  >
                    <Edit3 className="h-4 w-4" />
                  </button>
                </div>

                {/* Unique Style Pills */}
                <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-white/5 text-slate-300">
                    <Palette className="h-3 w-3 text-pink-400" />
                    {c.style?.palette || "custom"}
                  </span>
                  {c.style?.font && (
                    <span className="px-2 py-0.5 rounded-md bg-white/5 text-slate-300">{c.style.font}</span>
                  )}
                  {c.style?.animation && (
                    <span className="px-2 py-0.5 rounded-md bg-white/5 text-slate-300">{c.style.animation}</span>
                  )}
                  {c.style?.layout && (
                    <span className="px-2 py-0.5 rounded-md bg-white/5 text-slate-300">{c.style.layout}</span>
                  )}
                  {c.style?.grade && c.style.grade !== "none" && (
                    <span className="px-2 py-0.5 rounded-md bg-white/5 text-slate-300">{c.style.grade}</span>
                  )}
                </div>

                {c.why && <p className="text-xs text-ink-400 line-clamp-2">{c.why}</p>}

                {c.error && (
                  <div className="rounded-lg bg-red-500/15 border border-red-500/25 p-2 text-[11px] text-red-200">
                    {c.error}
                  </div>
                )}

                {/* Published / Scheduled Info */}
                {c.youtube_id && (
                  <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/20 p-2.5 text-xs flex items-center justify-between gap-2">
                    <div>
                      <div className="font-semibold text-emerald-300">
                        {c.status === "scheduled" ? `Scheduled: ${fmtDateTime(c.publish_at)}` : "Live on YouTube"}
                      </div>
                      {c.stats && (
                        <div className="text-[11px] text-slate-300 mt-0.5">
                          {fmtNumber(c.stats.views)} views · {fmtNumber(c.stats.likes)} likes
                        </div>
                      )}
                    </div>
                    <a
                      href={`https://youtu.be/${c.youtube_id}`}
                      target="_blank"
                      rel="noreferrer"
                      className="btn-ghost py-1 px-2 text-xs"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  </div>
                )}

                {/* Action Buttons */}
                <div className="mt-auto pt-2 space-y-2">
                  {!c.youtube_id && (
                    <div className="grid grid-cols-2 gap-2">
                      <button
                        onClick={() => publishMut.mutate({ id: c.id, when: "peak" })}
                        disabled={publishMut.isPending}
                        className="btn-primary text-xs py-2"
                      >
                        <CalendarClock className="h-3.5 w-3.5" />
                        <span>Post Peak Time</span>
                      </button>
                      <button
                        onClick={() => publishMut.mutate({ id: c.id, when: "now" })}
                        disabled={publishMut.isPending}
                        className="btn-ghost text-xs py-2"
                      >
                        <Send className="h-3.5 w-3.5" />
                        <span>Post Now</span>
                      </button>
                    </div>
                  )}

                  {!c.youtube_id && (
                    <div className="flex gap-1.5">
                      <input
                        type="datetime-local"
                        className="input py-1 text-[11px]"
                        value={customWhen[c.id] || ""}
                        onChange={(e) => setCustomWhen({ ...customWhen, [c.id]: e.target.value })}
                      />
                      <button
                        disabled={!customWhen[c.id] || publishMut.isPending}
                        onClick={() =>
                          publishMut.mutate({
                            id: c.id,
                            when: new Date(customWhen[c.id]).toISOString(),
                          })
                        }
                        className="btn-ghost py-1 px-2.5 text-[11px] shrink-0"
                      >
                        Schedule
                      </button>
                    </div>
                  )}

                  <div className="flex items-center gap-2 pt-1">
                    <button
                      onClick={() => driveMut.mutate(c.id)}
                      disabled={driveMut.isPending || Boolean(c.drive_file_id)}
                      className="btn-ghost flex-1 text-xs py-1.5"
                      title="Back up to your Gmail Google Drive storage"
                    >
                      {c.drive_file_id ? (
                        <>
                          <Check className="h-3.5 w-3.5 text-emerald-400" />
                          <span>In Drive</span>
                        </>
                      ) : (
                        <>
                          <HardDrive className="h-3.5 w-3.5 text-sky-400" />
                          <span>Save to Drive</span>
                        </>
                      )}
                    </button>
                    <a
                      href={apiUrl(c.video_url)}
                      download={`${c.title.slice(0, 40)}.mp4`}
                      className="btn-ghost px-2.5 py-1.5 text-xs"
                      title="Download MP4"
                    >
                      <Download className="h-3.5 w-3.5" />
                    </a>
                    <button
                      onClick={() => delMut.mutate(c.id)}
                      className="btn-danger px-2.5 py-1.5 text-xs"
                      title="Delete clip"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Edit Modal */}
      {editing && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="card max-w-lg w-full space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-bold">Edit Clip Metadata</h3>
              <button onClick={() => setEditing(null)} className="p-1 rounded-lg hover:bg-white/10">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3">
              <div>
                <label className="label">Title</label>
                <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} />
              </div>
              <div>
                <label className="label">Description</label>
                <textarea
                  className="input min-h-24"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </div>
              <div>
                <label className="label">Hashtags (space separated)</label>
                <input className="input" value={hashtags} onChange={(e) => setHashtags(e.target.value)} />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button onClick={() => setEditing(null)} className="btn-ghost">
                Cancel
              </button>
              <button
                onClick={() =>
                  editMut.mutate({
                    id: editing.id,
                    body: {
                      title,
                      description,
                      hashtags: hashtags
                        .split(/\s+/)
                        .map((t) => t.trim())
                        .filter(Boolean),
                    },
                  })
                }
                disabled={editMut.isPending}
                className="btn-primary"
              >
                Save Changes
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
