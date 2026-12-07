import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  Brain,
  CalendarClock,
  Download,
  Film,
  Flame,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings as SettingsIcon,
  Sparkles,
  Tv,
  X,
} from "lucide-react";
import { api, Settings, UserProfile } from "../api";
import { usePwaInstall } from "../pwa";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/trending", label: "Trending", icon: Flame },
  { to: "/clips", label: "Clips Studio", icon: Film },
  { to: "/history", label: "History", icon: History },
  { to: "/schedule", label: "Peak Schedule", icon: CalendarClock },
  { to: "/brain", label: "AI Brain", icon: Brain },
  { to: "/assistant", label: "Gemini AI", icon: Bot },
  { to: "/settings", label: "Settings", icon: SettingsIcon },
];

export default function Layout({ user }: { user: UserProfile }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [appHint, setAppHint] = useState(false);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { canInstall, installed, install } = usePwaInstall();

  const { data: settings } = useQuery<Settings>({
    queryKey: ["settings"],
    queryFn: () => api("/api/settings"),
  });

  const modeMutation = useMutation({
    mutationFn: (mode: "auto" | "manual") =>
      api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify({ mode }) }),
    onSuccess: (s) => {
      qc.setQueryData(["settings"], s);
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });

  const logoutMutation = useMutation({
    mutationFn: () => api("/api/auth/logout", { method: "POST" }),
    onSuccess: () => {
      qc.clear();
      navigate("/login", { replace: true });
    },
  });

  const mode = settings?.mode ?? "auto";

  async function handleInstallClick() {
    const res = await install();
    if (res === "manual") setAppHint(true);
  }

  return (
    <div className="min-h-screen flex flex-col lg:flex-row">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex lg:w-64 lg:flex-col lg:fixed lg:inset-y-0 border-r border-white/5 bg-ink-950/90 backdrop-blur">
        <div className="p-5 flex items-center gap-3">
          <div className="h-10 w-10 rounded-xl bg-gradient-to-br from-violet-500 to-pink-500 flex items-center justify-center shadow-lg shadow-violet-500/25">
            <Sparkles className="h-5 w-5 text-white" />
          </div>
          <div>
            <div className="font-bold text-base tracking-tight">ClipMind AI</div>
            <div className="text-[11px] text-ink-400">Gemini Autopilot Studio</div>
          </div>
        </div>

        <nav className="flex-1 px-3 space-y-1 overflow-y-auto">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium transition ${
                  isActive
                    ? "bg-gradient-to-r from-violet-500/20 to-pink-500/15 text-white border border-violet-400/25"
                    : "text-slate-400 hover:text-white hover:bg-white/5"
                }`
              }
            >
              <item.icon className="h-4 w-4 shrink-0" />
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="p-3 space-y-2.5 border-t border-white/5">
          {!installed && (
            <button onClick={handleInstallClick} className="btn-ghost w-full justify-start text-xs">
              <Download className="h-4 w-4 text-violet-400" />
              <span>{canInstall ? "Install App (1-Click)" : "Get Desktop / Phone App"}</span>
            </button>
          )}

          {/* YouTube Channel Badge */}
          <div className="rounded-xl bg-white/[0.03] border border-white/5 p-3">
            <div className="flex items-center gap-2.5">
              {user.channel_thumb ? (
                <img src={user.channel_thumb} alt="" className="h-8 w-8 rounded-full object-cover" />
              ) : (
                <div className="h-8 w-8 rounded-full bg-red-500/20 flex items-center justify-center">
                  <Tv className="h-4 w-4 text-red-400" />
                </div>
              )}
              <div className="min-w-0 flex-1">
                <div className="text-xs font-semibold truncate">
                  {user.channel_title || "No YouTube Channel"}
                </div>
                <div className="text-[11px] text-ink-400 truncate">{user.email}</div>
              </div>
              <button
                onClick={() => logoutMutation.mutate()}
                title="Sign out"
                className="p-1.5 rounded-lg text-ink-400 hover:text-white hover:bg-white/10"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 lg:pl-64 flex flex-col min-w-0">
        {/* Top Header */}
        <header className="sticky top-0 z-30 border-b border-white/5 bg-ink-900/80 backdrop-blur px-4 lg:px-8 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-2 rounded-xl bg-white/5 text-slate-200"
              aria-label="Open menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 lg:hidden">
              <Sparkles className="h-4 w-4 text-violet-400" />
              <span className="font-bold text-sm">ClipMind AI</span>
            </div>
            <div className="hidden sm:flex items-center gap-2 text-xs text-ink-400">
              <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
              <span>Dedicated Gemini AI active</span>
            </div>
          </div>

          {/* Mode Toggle: Auto vs Manual */}
          <div className="flex items-center gap-2.5">
            <div className="flex items-center rounded-xl bg-ink-950 border border-white/10 p-1 text-xs font-semibold">
              <button
                onClick={() => mode !== "auto" && modeMutation.mutate("auto")}
                disabled={modeMutation.isPending}
                className={`px-3 py-1.5 rounded-lg transition ${
                  mode === "auto"
                    ? "bg-gradient-to-r from-violet-500 to-pink-500 text-white shadow"
                    : "text-ink-400 hover:text-white"
                }`}
              >
                Auto AI
              </button>
              <button
                onClick={() => mode !== "manual" && modeMutation.mutate("manual")}
                disabled={modeMutation.isPending}
                className={`px-3 py-1.5 rounded-lg transition ${
                  mode === "manual"
                    ? "bg-white/15 text-white"
                    : "text-ink-400 hover:text-white"
                }`}
              >
                Manual
              </button>
            </div>

            {user.picture && (
              <img
                src={user.picture}
                alt={user.name || user.email}
                className="h-8 w-8 rounded-full border border-white/15 hidden sm:block"
              />
            )}
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-8 pb-24 lg:pb-10 max-w-7xl w-full mx-auto">
          <Outlet />
        </main>
      </div>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-black/70" onClick={() => setMobileOpen(false)} />
          <div className="relative w-72 max-w-[85vw] bg-ink-950 border-r border-white/10 p-5 flex flex-col z-10">
            <div className="flex items-center justify-between mb-6">
              <div className="flex items-center gap-2.5">
                <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-violet-500 to-pink-500 flex items-center justify-center">
                  <Sparkles className="h-4 w-4 text-white" />
                </div>
                <span className="font-bold">ClipMind AI</span>
              </div>
              <button onClick={() => setMobileOpen(false)} className="p-1.5 rounded-lg hover:bg-white/10">
                <X className="h-5 w-5" />
              </button>
            </div>

            <nav className="flex-1 space-y-1">
              {NAV.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium ${
                      isActive
                        ? "bg-violet-500/20 text-white border border-violet-400/25"
                        : "text-slate-400 hover:bg-white/5"
                    }`
                  }
                >
                  <item.icon className="h-4 w-4" />
                  <span>{item.label}</span>
                </NavLink>
              ))}
            </nav>

            <div className="pt-4 border-t border-white/10 space-y-2">
              {!installed && (
                <button onClick={handleInstallClick} className="btn-ghost w-full justify-start text-xs">
                  <Download className="h-4 w-4 text-violet-400" />
                  <span>Install App (1-Click)</span>
                </button>
              )}
              <button onClick={() => logoutMutation.mutate()} className="btn-danger w-full justify-start text-xs">
                <LogOut className="h-4 w-4" />
                <span>Sign out ({user.email})</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Mobile Bottom Nav */}
      <nav className="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-ink-950/95 backdrop-blur border-t border-white/10 flex justify-around py-2 px-1">
        {NAV.slice(0, 5).map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              `flex flex-col items-center gap-1 px-2 py-1 rounded-lg text-[10px] font-medium ${
                isActive ? "text-violet-400" : "text-ink-400"
              }`
            }
          >
            <item.icon className="h-4 w-4" />
            <span>{item.label.split(" ")[0]}</span>
          </NavLink>
        ))}
      </nav>

      {/* One-Click App Modal */}
      {appHint && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="card max-w-md w-full space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-base">Install ClipMind as an App</h3>
              <button onClick={() => setAppHint(false)} className="p-1 rounded-lg hover:bg-white/10">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3 text-sm text-slate-300">
              <p>
                <strong className="text-white">Option 1 — Instant Web App (PWA):</strong> In Chrome or Edge,
                click the <strong>Install</strong> icon in the address bar (or menu →{" "}
                <em>Add to Home Screen</em> on phone).
              </p>
              <p>
                <strong className="text-white">Option 2 — 1-Click Android APK:</strong> Double-click{" "}
                <code className="px-1.5 py-0.5 rounded bg-white/10 text-violet-300">build-app.bat</code> in your{" "}
                <code className="px-1.5 py-0.5 rounded bg-white/10">clipmind-ai</code> folder to build an
                installable Android APK in one click.
              </p>
            </div>
            <button onClick={() => setAppHint(false)} className="btn-primary w-full">
              Got it
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
