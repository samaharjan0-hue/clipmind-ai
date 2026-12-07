import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  CheckCircle2,
  Cloud,
  CloudUpload,
  Download,
  Globe,
  HardDrive,
  KeyRound,
  Link2,
  Loader2,
  Network,
  RefreshCw,
  Save,
  Settings as SettingsIcon,
  Smartphone,
  Tv,
  Wifi,
} from "lucide-react";
import { api, apiUrl, DriveSyncResult, ProxyTestResult, Settings, UserProfile, WorldMeta } from "../api";
import { usePwaInstall } from "../pwa";

const FALLBACK_REGIONS = [
  { code: "GLOBAL", name: "Worldwide (Global Mix)" },
  { code: "US", name: "United States" },
  { code: "GB", name: "United Kingdom" },
  { code: "IN", name: "India" },
  { code: "NP", name: "Nepal" },
];

const FALLBACK_LANGUAGES = [
  { code: "auto", name: "Auto / Any Language" },
  { code: "en", name: "English" },
  { code: "es", name: "Spanish" },
  { code: "hi", name: "Hindi" },
  { code: "ne", name: "Nepali" },
];

export default function SettingsPage({ user }: { user: UserProfile }) {
  const qc = useQueryClient();
  const [params] = useSearchParams();
  const { canInstall, installed, install } = usePwaInstall();
  const [form, setForm] = useState<Settings | null>(null);
  const [keywordsText, setKeywordsText] = useState("");
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [cookiesInput, setCookiesInput] = useState("");
  const [downloadProxyInput, setDownloadProxyInput] = useState("");
  const [uploadProxyInput, setUploadProxyInput] = useState("");
  const [testingProxy, setTestingProxy] = useState<"download" | "upload" | null>(null);
  const [proxyResult, setProxyResult] = useState<{
    download?: { ok: boolean; text: string };
    upload?: { ok: boolean; text: string };
  }>({});
  const [driveSyncMsg, setDriveSyncMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [savedMsg, setSavedMsg] = useState(() =>
    params.get("drive") === "connected"
      ? "Gmail Google Drive connected! Clips can now back up to your Drive storage."
      : params.get("drive_error")
      ? `Google Drive connection failed (${params.get("drive_error")}). Please try again.`
      : ""
  );

  const { data, isLoading } = useQuery<Settings>({
    queryKey: ["settings"],
    queryFn: () => api("/api/settings"),
  });

  const { data: world } = useQuery<WorldMeta>({
    queryKey: ["world-meta"],
    queryFn: () => api("/api/meta/world"),
    staleTime: 60 * 60 * 1000,
  });

  const regions = world?.regions || FALLBACK_REGIONS;
  const languages = world?.languages || FALLBACK_LANGUAGES;

  useEffect(() => {
    if (data && !form) {
      setForm(data);
      setKeywordsText((data.keywords || []).join(", "));
    }
  }, [data, form]);

  const saveMut = useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify(payload) }),
    onSuccess: (updated) => {
      setForm(updated);
      setApiKeyInput("");
      setCookiesInput("");
      setDownloadProxyInput("");
      setUploadProxyInput("");
      qc.setQueryData(["settings"], updated);
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      setSavedMsg("Settings saved successfully!");
      setTimeout(() => setSavedMsg(""), 3500);
    },
    onError: (e: Error) => setSavedMsg(`Error: ${e.message}`),
  });

  const driveSyncMut = useMutation({
    mutationFn: () => api<DriveSyncResult>("/api/drive/sync", { method: "POST" }),
    onSuccess: (res) => {
      setDriveSyncMsg({
        ok: true,
        text: res.message || "History, settings, AI Brain & peak-time stats synced to Google Drive!",
      });
      qc.invalidateQueries({ queryKey: ["history"] });
      qc.invalidateQueries({ queryKey: ["settings"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (e: Error) => {
      setDriveSyncMsg({ ok: false, text: e.message });
    },
  });

  async function handleTestProxy(kind: "download" | "upload") {
    const raw = (kind === "download" ? downloadProxyInput : uploadProxyInput).trim();
    setTestingProxy(kind);
    setProxyResult((prev) => ({ ...prev, [kind]: undefined }));
    try {
      const res = await api<ProxyTestResult>("/api/settings/test-proxy", {
        method: "POST",
        body: JSON.stringify({ kind, proxy: raw }),
      });
      setProxyResult((prev) => ({
        ...prev,
        [kind]: {
          ok: true,
          text: res.ip ? `Proxy reachable — Exit IP: ${res.ip}` : "Proxy reachable!",
        },
      }));
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Proxy test failed";
      setProxyResult((prev) => ({
        ...prev,
        [kind]: { ok: false, text: msg },
      }));
    } finally {
      setTestingProxy(null);
    }
  }

  function handleClearProxy(kind: "download" | "upload") {
    const key = kind === "download" ? "download_proxy" : "upload_proxy";
    saveMut.mutate({ [key]: "__clear__" });
    setProxyResult((prev) => ({ ...prev, [kind]: undefined }));
  }

  const refreshChannelMut = useMutation({
    mutationFn: () => api("/api/channel/refresh", { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["me"] });
      setSavedMsg("YouTube channel refreshed.");
    },
    onError: (e: Error) => setSavedMsg(`Channel error: ${e.message}`),
  });

  if (isLoading || !form) {
    return (
      <div className="py-20 flex justify-center text-ink-400">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  }

  function set<K extends keyof Settings>(k: K, v: Settings[K]) {
    setForm((prev) => (prev ? { ...prev, [k]: v } : prev));
  }

  function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!form) return;
    const payload: Record<string, unknown> = {
      ...form,
      keywords: keywordsText
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean),
    };
    if (apiKeyInput.trim()) payload.gemini_api_key = apiKeyInput.trim();
    else delete payload.gemini_api_key;
    if (cookiesInput.trim()) payload.youtube_cookies = cookiesInput.trim();
    else delete payload.youtube_cookies;
    if (downloadProxyInput.trim()) payload.download_proxy = downloadProxyInput.trim();
    else delete payload.download_proxy;
    if (uploadProxyInput.trim()) payload.upload_proxy = uploadProxyInput.trim();
    else delete payload.upload_proxy;
    saveMut.mutate(payload);
  }

  return (
    <form onSubmit={handleSave} className="space-y-6 max-w-4xl">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl lg:text-3xl font-bold tracking-tight flex items-center gap-2.5">
            <SettingsIcon className="h-7 w-7 text-violet-400" />
            <span>Autopilot &amp; Account Settings</span>
          </h1>
          <p className="text-sm text-ink-400 mt-1">
            Configure your YouTube channel, Gemini AI key, Gmail Drive storage, and clipping rules.
          </p>
        </div>
        <button type="submit" disabled={saveMut.isPending} className="btn-primary shrink-0">
          {saveMut.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
          <span>Save Settings</span>
        </button>
      </div>

      {savedMsg && (
        <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/25 px-4 py-2.5 text-xs text-emerald-200 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4" />
          <span>{savedMsg}</span>
        </div>
      )}

      {/* Linked Gmail & YouTube Channel */}
      <div className="card space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 font-semibold text-sm">
            <Tv className="h-5 w-5 text-red-400" />
            <span>Linked Gmail &amp; YouTube Channel</span>
          </div>
          <button
            type="button"
            onClick={() => refreshChannelMut.mutate()}
            disabled={refreshChannelMut.isPending}
            className="btn-ghost text-xs py-1.5"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshChannelMut.isPending ? "animate-spin" : ""}`} />
            <span>Refresh Channel</span>
          </button>
        </div>
        <div className="flex items-center gap-3 rounded-xl bg-ink-950/70 p-3.5">
          {user.channel_thumb && (
            <img src={user.channel_thumb} alt="" className="h-11 w-11 rounded-full object-cover" />
          )}
          <div className="min-w-0">
            <div className="font-semibold text-sm">{user.channel_title || "No YouTube channel detected"}</div>
            <div className="text-xs text-ink-400">
              Signed in as {user.email} · Upload permission:{" "}
              <span className={user.can_upload ? "text-emerald-400" : "text-amber-300"}>
                {user.can_upload ? "Granted" : "Re-login needed"}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Gemini API Key & Gmail Storage */}
      <div className="card space-y-4">
        <div className="flex items-center gap-2 font-semibold text-sm">
          <KeyRound className="h-4 w-4 text-violet-400" />
          <span>Gemini AI &amp; Your Gmail Storage (Google Drive)</span>
        </div>

        <div>
          <label htmlFor="gemini_api_key" className="label">
            Personal Gemini API Key {form.gemini_api_key_set ? "(Saved — paste new key to replace)" : "(Optional if set on server)"}
          </label>
          <input
            id="gemini_api_key"
            name="gemini_api_key"
            type="password"
            className="input"
            placeholder={
              form.gemini_api_key_set
                ? "••••••••••••••••••••"
                : "Paste your Gemini API key (from aistudio.google.com/apikey)"
            }
            value={apiKeyInput}
            onChange={(e) => setApiKeyInput(e.target.value)}
          />
          <p className="text-[11px] text-ink-400 mt-1">
            Get a free key from Google AI Studio (aistudio.google.com/apikey).
          </p>
        </div>

        <div>
          <label htmlFor="youtube_cookies" className="label">
            YouTube Cookies — Netscape format {form.youtube_cookies_set ? "(Saved — paste new to replace)" : "(Optional, helps cloud servers avoid YouTube bot checks)"}
          </label>
          <textarea
            id="youtube_cookies"
            name="youtube_cookies"
            className="input min-h-16 font-mono text-xs"
            placeholder={
              form.youtube_cookies_set
                ? "Cookies saved on server (paste new cookies.txt contents to replace)"
                : "# Netscape HTTP Cookie File (optional — only needed if YouTube blocks cloud downloads)"
            }
            value={cookiesInput}
            onChange={(e) => setCookiesInput(e.target.value)}
          />
        </div>

        <div className="rounded-xl bg-white/[0.03] border border-white/5 p-3.5 space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div className="text-xs space-y-0.5">
              <div className="font-semibold text-white flex items-center gap-1.5">
                <HardDrive className="h-3.5 w-3.5 text-sky-400" />
                <span>Gmail Google Drive Storage</span>
                {user.drive_connected && (
                  <span className="px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 text-[10px]">
                    Connected
                  </span>
                )}
              </div>
              <div className="text-ink-400">
                Stores rendered MP4s and <code className="text-slate-300">clipmind_state.json</code> (Clipped Video
                History, settings, AI Brain memory &amp; peak stats) in your &ldquo;ClipMind AI Clips&rdquo; Drive folder so
                24/7 cloud restarts never lose your data.
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => driveSyncMut.mutate()}
                disabled={driveSyncMut.isPending || !user.drive_connected}
                title={
                  user.drive_connected
                    ? "Sync clipped video history and settings to Google Drive now"
                    : "Connect Google Drive first"
                }
                className="btn-ghost text-xs py-1.5"
              >
                {driveSyncMut.isPending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-emerald-400" />
                ) : (
                  <CloudUpload className="h-3.5 w-3.5 text-emerald-400" />
                )}
                <span>Sync History &amp; Settings to Google Drive Now</span>
              </button>
              <a href={apiUrl("/api/auth/connect-drive")} className="btn-ghost text-xs py-1.5">
                <Link2 className="h-3.5 w-3.5 text-sky-400" />
                <span>{user.drive_connected ? "Reconnect Drive" : "Connect Google Drive"}</span>
              </a>
            </div>
          </div>

          {driveSyncMsg && (
            <div
              className={`rounded-lg px-3 py-2 text-xs flex items-center gap-2 ${
                driveSyncMsg.ok
                  ? "bg-emerald-500/15 border border-emerald-400/25 text-emerald-200"
                  : "bg-red-500/15 border border-red-400/25 text-red-200"
              }`}
            >
              {driveSyncMsg.ok ? (
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              ) : (
                <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              )}
              <span>{driveSyncMsg.text}</span>
            </div>
          )}

          <label className="flex items-start gap-3 pt-2 border-t border-white/5 cursor-pointer">
            <input
              type="checkbox"
              checked={form.drive_backup}
              onChange={(e) => set("drive_backup", e.target.checked)}
              className="mt-0.5 accent-violet-500 h-4 w-4"
            />
            <span className="text-xs text-slate-200">
              Automatically back up every new clip to my Gmail Google Drive storage
            </span>
          </label>
        </div>
      </div>

      {/* Download & Upload Network / Proxy IP (Optional) */}
      <div className="card space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-semibold text-sm">
            <Network className="h-4 w-4 text-sky-400" />
            <span>Download &amp; Upload Network / Proxy IP (Optional)</span>
          </div>
          <span className="text-[11px] text-ink-400">Supports HTTP, HTTPS &amp; SOCKS5</span>
        </div>
        <p className="text-xs text-ink-400 leading-relaxed">
          Route source video downloads and YouTube uploads through separate user-provided proxy IPs (for example,
          different residential or VPS proxies). Credentials are stored masked on the server and never returned in API
          reads.
        </p>

        <div className="grid sm:grid-cols-2 gap-4">
          {/* Download Proxy */}
          <div className="space-y-2 rounded-xl bg-white/[0.03] border border-white/5 p-3.5">
            <div className="flex items-center justify-between gap-2">
              <label htmlFor="download_proxy" className="label mb-0">
                Download Proxy URL
              </label>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                  form.download_proxy_set
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "bg-white/10 text-ink-400"
                }`}
              >
                {form.download_proxy_set ? "Saved" : "Not set"}
              </span>
            </div>
            <input
              id="download_proxy"
              name="download_proxy"
              type="password"
              className="input font-mono text-xs"
              placeholder={
                form.download_proxy_set
                  ? "•••••••••••••••• (paste new proxy to replace)"
                  : "http://user:pass@host:port or socks5://host:port"
              }
              value={downloadProxyInput}
              onChange={(e) => setDownloadProxyInput(e.target.value)}
            />
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => handleTestProxy("download")}
                disabled={testingProxy !== null || (!downloadProxyInput.trim() && !form.download_proxy_set)}
                className="btn-ghost text-xs py-1.5 px-3"
              >
                {testingProxy === "download" ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-sky-400" />
                ) : (
                  <Wifi className="h-3.5 w-3.5 text-sky-400" />
                )}
                <span>Test IP</span>
              </button>
              {form.download_proxy_set && (
                <button
                  type="button"
                  onClick={() => handleClearProxy("download")}
                  disabled={saveMut.isPending}
                  className="text-xs text-ink-400 hover:text-red-300 px-2 py-1 transition cursor-pointer"
                >
                  Clear saved
                </button>
              )}
            </div>
            {proxyResult.download && (
              <div
                className={`rounded-lg px-2.5 py-1.5 text-[11px] flex items-center gap-1.5 ${
                  proxyResult.download.ok
                    ? "bg-emerald-500/15 border border-emerald-400/25 text-emerald-200"
                    : "bg-red-500/15 border border-red-400/25 text-red-200"
                }`}
              >
                {proxyResult.download.ok ? (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                ) : (
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                )}
                <span className="break-all">{proxyResult.download.text}</span>
              </div>
            )}
          </div>

          {/* Upload Proxy */}
          <div className="space-y-2 rounded-xl bg-white/[0.03] border border-white/5 p-3.5">
            <div className="flex items-center justify-between gap-2">
              <label htmlFor="upload_proxy" className="label mb-0">
                Upload Proxy URL
              </label>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                  form.upload_proxy_set
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "bg-white/10 text-ink-400"
                }`}
              >
                {form.upload_proxy_set ? "Saved" : "Not set"}
              </span>
            </div>
            <input
              id="upload_proxy"
              name="upload_proxy"
              type="password"
              className="input font-mono text-xs"
              placeholder={
                form.upload_proxy_set
                  ? "•••••••••••••••• (paste new proxy to replace)"
                  : "http://user:pass@host:port or socks5://host:port"
              }
              value={uploadProxyInput}
              onChange={(e) => setUploadProxyInput(e.target.value)}
            />
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => handleTestProxy("upload")}
                disabled={testingProxy !== null || (!uploadProxyInput.trim() && !form.upload_proxy_set)}
                className="btn-ghost text-xs py-1.5 px-3"
              >
                {testingProxy === "upload" ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-violet-400" />
                ) : (
                  <Wifi className="h-3.5 w-3.5 text-violet-400" />
                )}
                <span>Test IP</span>
              </button>
              {form.upload_proxy_set && (
                <button
                  type="button"
                  onClick={() => handleClearProxy("upload")}
                  disabled={saveMut.isPending}
                  className="text-xs text-ink-400 hover:text-red-300 px-2 py-1 transition cursor-pointer"
                >
                  Clear saved
                </button>
              )}
            </div>
            {proxyResult.upload && (
              <div
                className={`rounded-lg px-2.5 py-1.5 text-[11px] flex items-center gap-1.5 ${
                  proxyResult.upload.ok
                    ? "bg-emerald-500/15 border border-emerald-400/25 text-emerald-200"
                    : "bg-red-500/15 border border-red-400/25 text-red-200"
                }`}
              >
                {proxyResult.upload.ok ? (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                ) : (
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                )}
                <span className="break-all">{proxyResult.upload.text}</span>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Automation & Video Selection */}
      <div className="card space-y-4">
        <div className="font-semibold text-sm">Automation &amp; Video Selection</div>

        <div className="grid sm:grid-cols-2 gap-4">
          <div>
            <label className="label">Video Selection Mode</label>
            <select
              className="input"
              value={form.mode}
              onChange={(e) => set("mode", e.target.value as "auto" | "manual")}
            >
              <option value="auto">Automatic — AI picks trending videos daily</option>
              <option value="manual">Manual — You choose which videos to clip</option>
            </select>
          </div>
          <div>
            <label className="label">Output Video Format</label>
            <select
              className="input"
              value={form.format}
              onChange={(e) => set("format", e.target.value as "short" | "landscape")}
            >
              <option value="short">YouTube Shorts (9:16 Vertical, 1080×1920)</option>
              <option value="landscape">Standard Video (16:9 Landscape, 1920×1080)</option>
            </select>
          </div>
        </div>

        <div className="grid sm:grid-cols-2 gap-3">
          <ToggleRow
            checked={form.auto_upload}
            onChange={(v) => set("auto_upload", v)}
            title="Auto-Post to YouTube at Peak Time"
            desc="Automatically upload & schedule finished clips at your channel's highest-view hour."
          />
          <ToggleRow
            checked={form.cc_only}
            onChange={(v) => set("cc_only", v)}
            title="Creative Commons Only (Safer)"
            desc="Prefer videos licensed for reuse to minimize copyright claims."
          />
          <ToggleRow
            checked={form.credit_original}
            onChange={(v) => set("credit_original", v)}
            title="Credit Original Creator"
            desc="Automatically add source channel & link in the clip description."
          />
          <ToggleRow
            checked={form.made_for_kids}
            onChange={(v) => set("made_for_kids", v)}
            title="Made for Kids"
            desc="Mark uploaded clips as Made for Kids on YouTube."
          />
        </div>
      </div>

      {/* Niche, Audience & Limits */}
      <div className="card space-y-4">
        <div className="font-semibold text-sm">Niche, Audience &amp; Daily AI Training</div>

        <div className="grid sm:grid-cols-2 gap-4">
          <div>
            <label className="label">Channel Niche / Topics</label>
            <input
              className="input"
              value={form.niche}
              onChange={(e) => set("niche", e.target.value)}
              placeholder="podcasts, tech, gaming, motivation"
            />
          </div>
          <div>
            <label className="label">Extra Search Keywords (comma separated)</label>
            <input
              className="input"
              value={keywordsText}
              onChange={(e) => setKeywordsText(e.target.value)}
              placeholder="ai news, viral moments, interviews"
            />
          </div>
          <div>
            <label className="label flex items-center gap-1.5">
              <Globe className="h-3.5 w-3.5 text-sky-400" /> Target Audience Region
            </label>
            <select className="input" value={form.region} onChange={(e) => set("region", e.target.value)}>
              {regions.map((r) => (
                <option key={r.code} value={r.code}>
                  {r.name} ({r.code})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">Content &amp; Subtitle Language</label>
            <select className="input" value={form.language} onChange={(e) => set("language", e.target.value)}>
              {languages.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.name} ({l.code})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label flex items-center justify-between">
              <span>Peak-Time Audience Timezone</span>
              <button
                type="button"
                onClick={() => set("audience_timezone", "Asia/Kathmandu")}
                className="text-[10px] text-emerald-300 hover:underline normal-case"
              >
                Set Nepal (NPT)
              </button>
            </label>
            <input
              className="input"
              value={form.audience_timezone}
              onChange={(e) => set("audience_timezone", e.target.value)}
              placeholder="Asia/Kathmandu (Nepal)"
            />
          </div>
          <div>
            <label className="label flex items-center justify-between">
              <span>Your Local Timezone (IANA)</span>
              <button
                type="button"
                onClick={() => {
                  const raw = Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kathmandu";
                  set("timezone", raw === "Asia/Katmandu" ? "Asia/Kathmandu" : raw);
                }}
                className="text-[10px] text-violet-300 hover:underline normal-case"
              >
                Auto-detect
              </button>
            </label>
            <input
              className="input"
              value={form.timezone}
              onChange={(e) => set("timezone", e.target.value)}
              placeholder="Asia/Kathmandu"
            />
          </div>
          <div>
            <label className="label">Daily AI Self-Training Hour (0–23)</label>
            <input
              type="number"
              min={0}
              max={23}
              className="input"
              value={form.learning_hour}
              onChange={(e) => set("learning_hour", Number(e.target.value))}
            />
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 pt-2">
          <div>
            <label className="label">Auto Videos / Day</label>
            <input
              type="number"
              min={1}
              max={12}
              className="input"
              value={form.daily_videos}
              onChange={(e) => set("daily_videos", Number(e.target.value))}
            />
          </div>
          <div>
            <label className="label">Clips / Video</label>
            <input
              type="number"
              min={1}
              max={8}
              className="input"
              value={form.clips_per_video}
              onChange={(e) => set("clips_per_video", Number(e.target.value))}
            />
          </div>
          <div>
            <label className="label">Max Posts / Day (0 = Unlimited)</label>
            <input
              type="number"
              min={0}
              max={100}
              className="input"
              value={form.daily_upload_limit}
              onChange={(e) => set("daily_upload_limit", Number(e.target.value))}
            />
          </div>
          <div>
            <label className="label">Min Views Filter</label>
            <input
              type="number"
              min={0}
              step={5000}
              className="input"
              value={form.min_views}
              onChange={(e) => set("min_views", Number(e.target.value))}
            />
          </div>
          <div>
            <label className="label">Min Clip Secs</label>
            <input
              type="number"
              min={10}
              max={55}
              className="input"
              value={form.clip_min_seconds}
              onChange={(e) => set("clip_min_seconds", Number(e.target.value))}
            />
          </div>
          <div>
            <label className="label">Max Clip Secs</label>
            <input
              type="number"
              min={15}
              max={180}
              className="input"
              value={form.clip_max_seconds}
              onChange={(e) => set("clip_max_seconds", Number(e.target.value))}
            />
          </div>
          <div>
            <label className="label">Gap Between Posts (h)</label>
            <input
              type="number"
              min={1}
              max={24}
              className="input"
              value={form.min_gap_hours}
              onChange={(e) => set("min_gap_hours", Number(e.target.value))}
            />
          </div>
          <div>
            <label className="label">Scan Every (h)</label>
            <input
              type="number"
              min={1}
              max={24}
              className="input"
              value={form.discovery_interval_hours}
              onChange={(e) => set("discovery_interval_hours", Number(e.target.value))}
            />
          </div>
        </div>
        <div className="rounded-xl bg-violet-500/10 border border-violet-400/20 px-3.5 py-2.5 text-[11px] text-slate-300 leading-relaxed">
          <strong className="text-violet-300">Unlimited Uploads &amp; YouTube Channel Limits:</strong> Setting{" "}
          <strong className="text-white">Max Posts / Day = 0</strong> removes ClipMind&apos;s artificial daily cap
          (uploads are paced cleanly by <strong className="text-white">Gap Between Posts</strong> across peak hours).
          Your uploads are still governed by YouTube&apos;s own rolling 24h channel upload limit and API quota
          (default 10,000 units/day ≈ 6 uploads/day). To raise YouTube&apos;s daily channel upload cap, enable{" "}
          <strong className="text-white">Advanced Features</strong> in{" "}
          <em>YouTube Studio → Settings → Channel → Feature eligibility</em> — if YouTube temporarily hits its 24h cap,
          ClipMind keeps clips ready and retries automatically once the window resets.
        </div>
      </div>

      {/* 24/7 Cloud Hosting (PC Off) & Monetization Tips */}
      <div className="card space-y-3">
        <div className="flex items-center gap-2 font-semibold text-sm">
          <Cloud className="h-4 w-4 text-emerald-400" />
          <span>24/7 PC-Off Cloud Mode &amp; YouTube Monetization Guide</span>
        </div>
        <div className="grid sm:grid-cols-3 gap-3 text-xs text-ink-400 leading-relaxed">
          <div className="rounded-xl bg-white/[0.03] border border-white/5 p-3 space-y-1">
            <div className="font-semibold text-white">1. Run 24/7 With PC Off</div>
            <p>
              Temporary <code className="text-slate-300">trycloudflare.com</code> links stop when your PC shuts down.
              Use your permanent cloud URL{" "}
              <a
                href="https://clipmind-ai-91u9.onrender.com"
                target="_blank"
                rel="noreferrer"
                className="text-sky-400 hover:underline break-all"
              >
                clipmind-ai-91u9.onrender.com
              </a>{" "}
              and add a free UptimeRobot monitor pinging <code className="text-slate-300">/api/health</code> every 10
              minutes.
            </p>
          </div>
          <div className="rounded-xl bg-white/[0.03] border border-white/5 p-3 space-y-1">
            <div className="font-semibold text-white">2. Cloud State Backup</div>
            <p>
              Connect Gmail Google Drive above so your Clipped Video History, settings, AI Brain memory, and Nepal peak
              stats automatically restore after any cloud server restart — ensuring no video is ever clipped twice.
            </p>
          </div>
          <div className="rounded-xl bg-white/[0.03] border border-white/5 p-3 space-y-1">
            <div className="font-semibold text-white">3. Monetization (YPP)</div>
            <p>
              Keep <strong className="text-slate-200">Creative Commons Only</strong> and{" "}
              <strong className="text-slate-200">Credit Original Creator</strong> enabled, and focus on transformative
              hooks, clear captions, and commentary so your Shorts qualify under YouTube&apos;s reused-content policy.
            </p>
          </div>
        </div>
      </div>

      {/* One-Click App Section */}
      <div className="card space-y-3">
        <div className="flex items-center gap-2 font-semibold text-sm">
          <Smartphone className="h-4 w-4 text-pink-400" />
          <span>1-Click App Creation (PWA &amp; Android APK)</span>
        </div>
        <p className="text-xs text-ink-400 leading-relaxed">
          ClipMind AI works as a full website now and can be turned into a standalone desktop/mobile app with
          a single click — either install directly from the browser (PWA) or double-click{" "}
          <code className="px-1.5 py-0.5 rounded bg-white/10 text-violet-300">build-app.bat</code> to generate
          an Android APK.
        </p>
        {canInstall && !installed && (
          <button type="button" onClick={() => install()} className="btn-primary text-xs">
            <Download className="h-4 w-4" />
            <span>Install ClipMind App Now (1-Click)</span>
          </button>
        )}
      </div>

      {/* Sticky Bottom Save Bar */}
      <div className="sticky bottom-16 lg:bottom-4 z-20 rounded-2xl border border-violet-400/25 bg-ink-950/90 backdrop-blur-md px-4 py-3 shadow-2xl shadow-black/50 flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 flex-1 text-xs">
          {savedMsg ? (
            <span
              className={`inline-flex items-center gap-1.5 font-medium ${
                savedMsg.startsWith("Error:") || savedMsg.includes("failed")
                  ? "text-red-300"
                  : "text-emerald-300"
              }`}
            >
              {savedMsg.startsWith("Error:") || savedMsg.includes("failed") ? (
                <AlertCircle className="h-4 w-4 shrink-0" />
              ) : (
                <CheckCircle2 className="h-4 w-4 shrink-0" />
              )}
              <span className="truncate">{savedMsg}</span>
            </span>
          ) : (
            <span className="text-ink-400">Save changes to apply your autopilot, proxy, and posting rules.</span>
          )}
        </div>
        <button type="submit" disabled={saveMut.isPending} className="btn-primary shrink-0">
          {saveMut.isPending ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Saving...</span>
            </>
          ) : (
            <>
              <Save className="h-4 w-4" />
              <span>Save Settings</span>
            </>
          )}
        </button>
      </div>
    </form>
  );
}

function ToggleRow({
  checked,
  onChange,
  title,
  desc,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  title: string;
  desc: string;
}) {
  return (
    <label className="flex items-start gap-3 p-3 rounded-xl bg-white/[0.03] border border-white/5 cursor-pointer">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-1 accent-violet-500 h-4 w-4 shrink-0"
      />
      <div className="text-xs space-y-0.5">
        <div className="font-semibold text-white">{title}</div>
        <div className="text-ink-400 leading-relaxed">{desc}</div>
      </div>
    </label>
  );
}
