import { useQuery } from "@tanstack/react-query";
import { CalendarClock, Clock, ExternalLink, Eye, Flame, Loader2, Sparkles, ThumbsUp } from "lucide-react";
import { api, fmtDateTime, fmtNumber, ScheduleData, Settings } from "../api";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function SchedulePage() {
  const { data, isLoading } = useQuery<ScheduleData>({
    queryKey: ["schedule"],
    queryFn: () => api("/api/schedule"),
    refetchInterval: 15000,
  });

  const { data: settings } = useQuery<Settings>({
    queryKey: ["settings"],
    queryFn: () => api("/api/settings"),
  });

  if (isLoading || !data) {
    return (
      <div className="py-20 flex justify-center text-ink-400">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  }

  const flat = data.heatmap.flat();
  const maxW = Math.max(...flat, 1);

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl lg:text-3xl font-bold tracking-tight flex items-center gap-2.5">
            <CalendarClock className="h-7 w-7 text-emerald-400" />
            <span>Peak-Time Auto Scheduler</span>
          </h1>
          <p className="text-sm text-ink-400 mt-1">
            Audience timezone ({data.region || "US"}):{" "}
            <span className="text-white font-semibold">{data.audience_timezone}</span>
            {data.user_timezone && data.user_timezone !== data.audience_timezone && (
              <>
                {" "}
                · Your local timezone: <span className="text-slate-200">{data.user_timezone}</span>
              </>
            )}{" "}
            · Continuously self-tunes from your real YouTube view performance.
          </p>
        </div>
        <div className="flex flex-wrap items-stretch gap-3">
          <div className="rounded-xl bg-violet-500/15 border border-violet-400/25 px-4 py-2.5 text-xs">
            <div className="text-violet-300 font-semibold flex items-center gap-1.5">
              <Flame className="h-3.5 w-3.5" /> 24/7 Daily Target
            </div>
            <div className="text-white font-bold text-sm mt-0.5">
              {(settings?.daily_upload_limit ?? 0) <= 0 ? (
                <>
                  Unlimited{" "}
                  <span className="text-[11px] font-normal text-violet-200/80">
                    (paced every {settings?.min_gap_hours ?? 2}h)
                  </span>
                </>
              ) : (
                <>
                  {settings?.daily_upload_limit} uploads / 24h{" "}
                  <span className="text-[11px] font-normal text-violet-200/80">(5–10/day cadence)</span>
                </>
              )}
            </div>
            <div className="text-[11px] text-ink-400 mt-0.5">
              {data.audience_timezone === "Asia/Kathmandu"
                ? "Nepal peak windows (NPT): 7–9 AM · 12–2 PM · 6–10 PM"
                : `Peak windows (${data.audience_timezone}): Morning · Lunch · Evening`}
            </div>
          </div>
          {data.next_peak && (
            <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/25 px-4 py-2.5 text-xs">
              <div className="text-emerald-300 font-semibold flex items-center gap-1.5">
                <Sparkles className="h-3.5 w-3.5" /> Next AI Peak Slot
              </div>
              <div className="text-white font-bold text-sm mt-0.5">{fmtDateTime(data.next_peak)}</div>
            </div>
          )}
        </div>
      </div>

      {/* 7x24 Audience Peak Heatmap */}
      <div className="card space-y-4 overflow-x-auto">
        <div className="flex items-center justify-between">
          <div className="text-sm font-semibold">Learned Audience Peak-Hour Heatmap (Local Audience Time)</div>
          <div className="flex items-center gap-2 text-[11px] text-ink-400">
            <span>Low</span>
            <div className="flex gap-1">
              {[0.15, 0.4, 0.7, 1].map((v) => (
                <span
                  key={v}
                  className="h-3 w-4 rounded"
                  style={{ backgroundColor: `rgba(139, 92, 246, ${v})` }}
                />
              ))}
            </div>
            <span>Peak</span>
          </div>
        </div>

        <div className="min-w-[640px] space-y-1.5">
          <div className="grid grid-cols-[44px_repeat(24,minmax(0,1fr))] gap-1 text-[10px] text-ink-400 text-center">
            <div />
            {Array.from({ length: 24 }, (_, h) => (
              <div key={h}>{h % 3 === 0 ? `${h}h` : ""}</div>
            ))}
          </div>
          {data.heatmap.map((row, d) => (
            <div key={d} className="grid grid-cols-[44px_repeat(24,minmax(0,1fr))] gap-1 items-center">
              <div className="text-xs font-medium text-ink-400">{DAYS[d]}</div>
              {row.map((val, h) => {
                const intensity = Math.max(0.08, val / maxW);
                const hot = intensity > 0.82;
                return (
                  <div
                    key={h}
                    title={`${DAYS[d]} ${h}:00 — score ${val.toFixed(2)}`}
                    className={`h-6 rounded-md transition ${hot ? "ring-1 ring-pink-400/70" : ""}`}
                    style={{
                      backgroundColor: hot
                        ? `rgba(236, 72, 153, ${Math.min(1, intensity)})`
                        : `rgba(139, 92, 246, ${intensity * 0.85})`,
                    }}
                  />
                );
              })}
            </div>
          ))}
        </div>
      </div>

      {/* Scheduled + Published */}
      <div className="grid lg:grid-cols-2 gap-6">
        <div className="card space-y-3">
          <div className="flex items-center gap-2 font-semibold text-sm">
            <Clock className="h-4 w-4 text-amber-400" />
            <span>Scheduled on YouTube ({data.scheduled.length})</span>
          </div>
          {data.scheduled.length === 0 ? (
            <p className="text-xs text-ink-400">No upcoming scheduled videos.</p>
          ) : (
            <div className="space-y-2.5">
              {data.scheduled.map((c) => (
                <div key={c.id} className="rounded-xl bg-white/[0.03] p-3 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-sm font-medium truncate">{c.title}</div>
                    <div className="text-xs text-amber-300 mt-0.5">{fmtDateTime(c.publish_at)}</div>
                  </div>
                  {c.youtube_id && (
                    <a
                      href={`https://youtu.be/${c.youtube_id}`}
                      target="_blank"
                      rel="noreferrer"
                      className="btn-ghost p-2"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card space-y-3">
          <div className="flex items-center gap-2 font-semibold text-sm">
            <Eye className="h-4 w-4 text-emerald-400" />
            <span>Published Clips &amp; Performance ({data.published.length})</span>
          </div>
          {data.published.length === 0 ? (
            <p className="text-xs text-ink-400">No published clips yet.</p>
          ) : (
            <div className="space-y-2.5">
              {data.published.map((c) => (
                <div key={c.id} className="rounded-xl bg-white/[0.03] p-3 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-sm font-medium truncate">{c.title}</div>
                    <div className="text-xs text-ink-400 flex items-center gap-3 mt-0.5">
                      <span>{fmtDateTime(c.publish_at)}</span>
                      {c.stats && (
                        <>
                          <span className="flex items-center gap-1 text-emerald-300">
                            <Eye className="h-3 w-3" /> {fmtNumber(c.stats.views)}
                          </span>
                          <span className="flex items-center gap-1 text-pink-300">
                            <ThumbsUp className="h-3 w-3" /> {fmtNumber(c.stats.likes)}
                          </span>
                        </>
                      )}
                    </div>
                  </div>
                  {c.youtube_id && (
                    <a
                      href={`https://youtu.be/${c.youtube_id}`}
                      target="_blank"
                      rel="noreferrer"
                      className="btn-ghost p-2"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
