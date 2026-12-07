import { useEffect } from "react";
import { Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { api, ApiError, apiUrl, isNativeApp, UserProfile } from "./api";
import Layout from "./components/Layout";
import LoginPage from "./pages/LoginPage";
import DashboardPage from "./pages/DashboardPage";
import TrendingPage from "./pages/TrendingPage";
import ClipsPage from "./pages/ClipsPage";
import HistoryPage from "./pages/HistoryPage";
import SchedulePage from "./pages/SchedulePage";
import BrainPage from "./pages/BrainPage";
import AssistantPage from "./pages/AssistantPage";
import SettingsPage from "./pages/SettingsPage";
import { PrivacyPage, TermsPage } from "./pages/LegalPage";

export default function App() {
  const qc = useQueryClient();
  const navigate = useNavigate();

  // Handle deep-link callback clipmind://auth?code=... when running as Android APK
  useEffect(() => {
    if (!isNativeApp()) return;
    let remove: (() => void) | undefined;
    (async () => {
      try {
        const { App: CapApp } = await import("@capacitor/app");
        const { Browser } = await import("@capacitor/browser");
        const h = await CapApp.addListener("appUrlOpen", async ({ url }) => {
          if (url.startsWith("clipmind://auth")) {
            const code = new URL(url).searchParams.get("code");
            await Browser.close().catch(() => {});
            if (code) {
              await fetch(apiUrl(`/api/auth/exchange?code=${encodeURIComponent(code)}`), {
                credentials: "include",
              });
              qc.invalidateQueries({ queryKey: ["me"] });
              navigate("/", { replace: true });
            }
          }
        });
        remove = () => h.remove();
      } catch {
        // ignore outside native runtime
      }
    })();
    return () => remove?.();
  }, [qc, navigate]);

  const { data: user, isLoading, error } = useQuery<UserProfile>({
    queryKey: ["me"],
    queryFn: () => api("/api/me"),
    retry: (count, err) => !(err instanceof ApiError && err.status === 401) && count < 1,
  });

  const authed = Boolean(user) && !(error instanceof ApiError && error.status === 401);

  // Auto-detect user's local timezone anywhere in the world on first sign-in
  useEffect(() => {
    if (!authed) return;
    const key = "clipmind_tz_synced";
    if (localStorage.getItem(key)) return;
    const browserTz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (!browserTz || browserTz === "UTC") return;
    api<{ timezone?: string }>("/api/settings")
      .then((s) => {
        if (!s.timezone || s.timezone === "UTC") {
          return api("/api/settings", {
            method: "PUT",
            body: JSON.stringify({ timezone: browserTz }),
          });
        }
      })
      .then(() => localStorage.setItem(key, browserTz))
      .catch(() => {});
  }, [authed]);

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center text-ink-400 gap-2">
        <Loader2 className="h-5 w-5 animate-spin text-violet-400" />
        <span>Starting ClipMind AI...</span>
      </div>
    );
  }

  return (
    <Routes>
      <Route path="/privacy" element={<PrivacyPage />} />
      <Route path="/terms" element={<TermsPage />} />
      <Route path="/login" element={authed ? <Navigate to="/" replace /> : <LoginPage />} />
      <Route
        path="/"
        element={authed && user ? <Layout user={user} /> : <Navigate to="/login" replace />}
      >
        <Route index element={<DashboardPage />} />
        <Route path="trending" element={<TrendingPage />} />
        <Route path="clips" element={<ClipsPage />} />
        <Route path="history" element={<HistoryPage />} />
        <Route path="schedule" element={<SchedulePage />} />
        <Route path="brain" element={<BrainPage />} />
        <Route path="assistant" element={<AssistantPage />} />
        <Route path="settings" element={user ? <SettingsPage user={user} /> : null} />
      </Route>
      <Route path="*" element={<Navigate to={authed ? "/" : "/login"} replace />} />
    </Routes>
  );
}
