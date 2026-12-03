import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  Brain,
  ExternalLink,
  Flame,
  Lightbulb,
  Loader2,
  Palette,
  RefreshCw,
  Search,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { api, fmtDateTime, LearningData } from "../api";

export default function BrainPage() {
  const [selectedIdx, setSelectedIdx] = useState(0);
  const qc = useQueryClient();

  const { data, isLoading } = useQuery<LearningData>({
    queryKey: ["learning"],
    queryFn: () => api("/api/learning"),
    refetchInterval: 8000,
  });

  const runMut = useMutation({
    mutationFn: () => api("/api/learning/run", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["learning"] }),
  });

  if (isLoading || !data) {
    return (
      <div className="py-20 flex justify-center text-ink-400">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  }

  const current = data.history[selectedIdx] || data.history[0];
  const d = current?.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl lg:text-3xl font-bold tracking-tight flex items-center gap-2.5">
            <Brain className="h-7 w-7 text-pink-400" />
            <span>Daily Self-Training AI Brain</span>
          </h1>
          <p className="text-sm text-ink-400 mt-1">
            Every day, Gemini searches the live internet for new trends, hooks, editing styles &amp; audience
            insights — combining them with your channel&apos;s real view stats.
          </p>
        </div>

        <button
          onClick={() => runMut.mutate()}
          disabled={runMut.isPending || data.running}
          className="btn-primary shrink-0"
        >
          <RefreshCw className={`h-4 w-4 ${runMut.isPending || data.running ? "animate-spin" : ""}`} />
          <span>{data.running ? "Training on Internet..." : "Train AI Now"}</span>
        </button>
      </div>

      {data.last_error && !data.running && (
        <div className="rounded-xl bg-amber-500/15 border border-amber-400/25 px-4 py-3 text-xs text-amber-200 flex items-start gap-2">
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{data.last_error}</span>
        </div>
      )}

      {data.history.length === 0 ? (
        <div className="card text-center py-14 space-y-3">
          <Brain className="h-10 w-10 text-pink-400 mx-auto" />
          <div className="font-bold text-lg">AI Brain Ready for Day 1</div>
          <p className="text-xs text-ink-400 max-w-md mx-auto">
            Click &ldquo;Train AI Now&rdquo; to run Gemini&apos;s live internet research right away. After that,
            the autopilot automatically trains itself every day at your configured hour.
          </p>
        </div>
      ) : (
        <>
          {/* Day Selector Pills */}
          {data.history.length > 1 && (
            <div className="flex flex-wrap gap-2">
              {data.history.map((entry, idx) => (
                <button
                  key={entry.id}
                  onClick={() => setSelectedIdx(idx)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition ${
                    idx === selectedIdx
                      ? "bg-pink-500 text-white"
                      : "bg-white/5 text-ink-400 hover:text-white"
                  }`}
                >
                  Day {entry.data.day || data.history.length - idx} · {fmtDateTime(entry.data.learned_at)}
                </button>
              ))}
            </div>
          )}

          {/* Summary */}
          <div className="card border-pink-500/25 space-y-3">
            <div className="flex items-center justify-between text-xs text-pink-300 font-semibold">
              <span className="flex items-center gap-1.5">
                <Sparkles className="h-4 w-4" /> Day {d.day || 1} Knowledge Summary
              </span>
              <span className="text-ink-400">{fmtDateTime(d.learned_at)}</span>
            </div>
            <p className="text-sm text-slate-200 leading-relaxed">{d.summary}</p>
            {d.best_posting_hours_local && d.best_posting_hours_local.length > 0 && (
              <div className="text-xs text-emerald-300">
                Recommended local peak hours:{" "}
                <span className="font-bold">
                  {d.best_posting_hours_local.map((h) => `${h}:00`).join(", ")}
                </span>
              </div>
            )}
          </div>

          {/* Grid of learned insights */}
          <div className="grid md:grid-cols-2 gap-5">
            <TagCard icon={Flame} title="Trending Topics Today" items={d.trending_topics} color="text-orange-400" />
            <TagCard icon={Search} title="Auto-Discovery Search Queries" items={d.search_keywords} color="text-sky-400" />
            <ListCard icon={TrendingUp} title="Viral Hook Formulas" items={d.hook_formulas} color="text-violet-400" />
            <ListCard icon={Lightbulb} title="What Viewers Want to Watch" items={d.viewer_insights} color="text-emerald-400" />
            <ListCard icon={Palette} title="Title & Editing Style Trends" items={[...(d.title_tips || []), ...(d.editing_trends || [])]} color="text-pink-400" />
            <ListCard icon={AlertCircle} title="Things to Avoid & Policy Notes" items={[...(d.avoid || []), ...(d.policy_notes || [])]} color="text-amber-400" />
          </div>

          {/* Web Sources */}
          {current.sources && current.sources.length > 0 && (
            <div className="card space-y-3">
              <div className="text-xs font-semibold uppercase tracking-wide text-ink-400">
                Live Internet Sources Researched by Gemini
              </div>
              <div className="flex flex-wrap gap-2">
                {current.sources.map((src, i) => (
                  <a
                    key={i}
                    href={src.url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white/5 hover:bg-white/10 text-xs text-slate-300"
                  >
                    <span className="truncate max-w-56">{src.title || src.url}</span>
                    <ExternalLink className="h-3 w-3 shrink-0 text-ink-400" />
                  </a>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function TagCard({
  icon: Icon,
  title,
  items,
  color,
}: {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  items?: string[];
  color: string;
}) {
  return (
    <div className="card space-y-3">
      <div className="flex items-center gap-2 font-semibold text-sm">
        <Icon className={`h-4 w-4 ${color}`} />
        <span>{title}</span>
      </div>
      {!items?.length ? (
        <p className="text-xs text-ink-400">None learned yet.</p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {items.map((x, i) => (
            <span key={i} className="px-2.5 py-1 rounded-full bg-white/5 border border-white/10 text-xs text-slate-200">
              {x}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function ListCard({
  icon: Icon,
  title,
  items,
  color,
}: {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  items?: string[];
  color: string;
}) {
  return (
    <div className="card space-y-3">
      <div className="flex items-center gap-2 font-semibold text-sm">
        <Icon className={`h-4 w-4 ${color}`} />
        <span>{title}</span>
      </div>
      {!items?.length ? (
        <p className="text-xs text-ink-400">None learned yet.</p>
      ) : (
        <ul className="space-y-2 text-xs text-slate-300 list-disc pl-4">
          {items.map((x, i) => (
            <li key={i} className="leading-relaxed">
              {x}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
