import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  Brain,
  CalendarClock,
  CheckCircle2,
  Flame,
  HardDrive,
  Server,
  Sparkles,
  Wand2,
} from "lucide-react";
import { api, getApiBase, isNativeApp, ServerConfig, setApiBase, startGoogleLogin } from "../api";

const ERRORS: Record<string, string> = {
  access_denied: "Google sign-in was cancelled.",
  invalid_state: "Login session expired. Please try again.",
  login_failed: "Google sign-in failed. Check your OAuth credentials in server/.env.",
  not_allowed: "This Gmail address is not in ALLOWED_EMAILS on the server.",
  expired: "App login code expired. Please sign in again.",
};

const FEATURES = [
  {
    icon: Flame,
    title: "Trending Auto-Discovery",
    desc: "Scans YouTube trends & live web topics, ranking videos by viewer demand.",
  },
  {
    icon: Wand2,
    title: "Unique AI Clipping & Subtitles",
    desc: "Every clip gets a fresh subtitle animation, color grade, and studio-clean voice audio.",
  },
  {
    icon: CalendarClock,
    title: "Peak-Time Auto Posting",
    desc: "Uploads directly to your linked YouTube channel at your audience's highest-activity hour.",
  },
  {
    icon: Brain,
    title: "Self-Trains Every Day",
    desc: "Gemini researches new viral hooks & trends online daily and learns from your views.",
  },
  {
    icon: HardDrive,
    title: "Your Gmail Storage",
    desc: "Sign in with Gmail and optionally back up all clips straight to your Google Drive.",
  },
];

export default function LoginPage() {
  const [params] = useSearchParams();
  const errKey = params.get("error") || "";
  const [serverUrl, setServerUrl] = useState(getApiBase());
  const [showServerBox, setShowServerBox] = useState(isNativeApp());
  const [savedMsg, setSavedMsg] = useState("");

  const { data: cfg, refetch } = useQuery<ServerConfig>({
    queryKey: ["config"],
    queryFn: () => api("/api/config"),
    retry: false,
  });

  function saveServer() {
    setApiBase(serverUrl);
    setSavedMsg("Server URL saved.");
    refetch();
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 lg:p-10">
      <div className="max-w-5xl w-full grid lg:grid-cols-2 gap-8 items-center">
        {/* Left: Brand & capabilities */}
        <div className="space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-violet-500/15 border border-violet-400/25 text-violet-300 text-xs font-semibold">
            <Sparkles className="h-3.5 w-3.5" />
            <span>Worldwide · 55+ Regions · Dedicated Gemini AI</span>
          </div>

          <h1 className="text-4xl lg:text-5xl font-extrabold tracking-tight leading-tight">
            Autonomous <span className="gradient-text">AI Clipping</span> Studio for YouTube
          </h1>

          <p className="text-slate-400 text-base leading-relaxed">
            Let Gemini discover trending videos, cut viral moments with clear audio and unique animated
            subtitles, choose Auto or Manual selection, and post at peak viewer time.
          </p>

          <div className="space-y-3 pt-2">
            {FEATURES.map((f) => (
              <div key={f.title} className="flex items-start gap-3">
                <div className="h-8 w-8 rounded-lg bg-white/5 border border-white/10 flex items-center justify-center shrink-0 mt-0.5">
                  <f.icon className="h-4 w-4 text-violet-400" />
                </div>
                <div>
                  <div className="text-sm font-semibold text-white">{f.title}</div>
                  <div className="text-xs text-ink-400">{f.desc}</div>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Right: Gmail Login Card */}
        <div className="card p-7 lg:p-8 space-y-6">
          <div className="space-y-1.5 text-center">
            <div className="h-12 w-12 mx-auto rounded-2xl bg-gradient-to-br from-violet-500 to-pink-500 flex items-center justify-center shadow-lg shadow-violet-500/25">
              <Sparkles className="h-6 w-6 text-white" />
            </div>
            <h2 className="text-2xl font-bold pt-2">Sign in with Gmail</h2>
            <p className="text-xs text-ink-400">
              One sign-in connects your Gmail account, YouTube channel, and optional Google Drive storage.
            </p>
          </div>

          {errKey && (
            <div className="rounded-xl bg-red-500/15 border border-red-500/30 p-3 text-xs text-red-200 flex items-start gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{ERRORS[errKey] || `Sign-in error: ${errKey}`}</span>
            </div>
          )}

          <button
            onClick={() => startGoogleLogin()}
            disabled={cfg ? !cfg.google_configured : false}
            className="w-full py-3.5 px-5 rounded-xl bg-white text-slate-900 font-semibold text-sm flex items-center justify-center gap-3 hover:bg-slate-100 transition shadow-lg disabled:opacity-50"
          >
            <svg className="h-5 w-5" viewBox="0 0 24 24">
              <path
                fill="#4285F4"
                d="M23.745 12.27c0-.79-.07-1.54-.19-2.27h-11.3v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58v3h3.86c2.26-2.09 3.56-5.17 3.56-8.82z"
              />
              <path
                fill="#34A853"
                d="M12.255 24c3.24 0 5.95-1.08 7.93-2.91l-3.86-3c-1.08.72-2.45 1.16-4.07 1.16-3.13 0-5.78-2.11-6.73-4.96h-3.98v3.09C3.515 21.3 7.565 24 12.255 24z"
              />
              <path
                fill="#FBBC05"
                d="M5.525 14.29c-.25-.72-.38-1.49-.38-2.29s.14-1.57.38-2.29V6.62h-3.98a11.86 11.86 0 000 10.76l3.98-3.09z"
              />
              <path
                fill="#EA4335"
                d="M12.255 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C18.205 1.19 15.495 0 12.255 0c-4.69 0-8.74 2.7-10.71 6.62l3.98 3.09c.95-2.85 3.6-4.96 6.73-4.96z"
              />
            </svg>
            <span>Continue with Google (Gmail)</span>
          </button>

          {/* Setup status checklist */}
          {cfg && (
            <div className="rounded-xl bg-ink-950/80 border border-white/5 p-4 space-y-2 text-xs">
              <div className="font-semibold text-slate-300">Server Configuration Status</div>
              <div className="flex items-center gap-2">
                {cfg.google_configured ? (
                  <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                ) : (
                  <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0" />
                )}
                <span className={cfg.google_configured ? "text-emerald-300" : "text-amber-200"}>
                  {cfg.google_configured
                    ? "Google OAuth ready (Gmail + YouTube + Drive)"
                    : "Add GOOGLE_CLIENT_ID & GOOGLE_CLIENT_SECRET in server/.env"}
                </span>
              </div>
              <div className="flex items-center gap-2">
                {cfg.server_gemini_key ? (
                  <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                ) : (
                  <AlertTriangle className="h-4 w-4 text-slate-400 shrink-0" />
                )}
                <span className="text-slate-300">
                  {cfg.server_gemini_key
                    ? "Server Gemini API key configured"
                    : "You can add your Gemini API key in server/.env or Settings"}
                </span>
              </div>
              {!cfg.google_configured && (
                <div className="pt-2 text-[11px] text-ink-400 leading-relaxed">
                  Authorized redirect URI for Google Cloud Console:
                  <code className="block mt-1 p-2 rounded bg-black/40 text-violet-300 break-all">
                    {cfg.redirect_uri}
                  </code>
                </div>
              )}
            </div>
          )}

          {/* Server URL selector (for Android app or remote backend) */}
          <div className="pt-2 border-t border-white/5">
            <button
              onClick={() => setShowServerBox((v) => !v)}
              className="text-xs text-ink-400 hover:text-slate-200 flex items-center gap-1.5 mx-auto"
            >
              <Server className="h-3.5 w-3.5" />
              <span>{showServerBox ? "Hide server URL" : "Connect to another server URL"}</span>
            </button>
            {showServerBox && (
              <div className="mt-3 space-y-2">
                <input
                  className="input text-xs"
                  placeholder="https://your-clipmind.onrender.com"
                  value={serverUrl}
                  onChange={(e) => setServerUrl(e.target.value)}
                />
                <button onClick={saveServer} className="btn-ghost w-full text-xs">
                  Save Server URL
                </button>
                {savedMsg && <div className="text-center text-xs text-emerald-400">{savedMsg}</div>}
              </div>
            )}
            <div className="mt-4 flex items-center justify-center gap-4 text-[11px] text-ink-400">
              <Link to="/privacy" className="hover:text-slate-200 underline">
                Privacy Policy
              </Link>
              <Link to="/terms" className="hover:text-slate-200 underline">
                Terms of Service
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
