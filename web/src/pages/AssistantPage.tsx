import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Loader2, Send, Sparkles, Trash2 } from "lucide-react";
import { api, ChatMessage } from "../api";

const QUICK_PROMPTS = [
  "Scan for trending videos right now",
  "Switch to manual video selection mode",
  "Switch to automatic autopilot mode",
  "Run today's internet self-training now",
  "What niche & hooks should I target to grow faster?",
];

export default function AssistantPage() {
  const [input, setInput] = useState("");
  const [err, setErr] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);
  const qc = useQueryClient();

  const { data: messages = [], isLoading } = useQuery<ChatMessage[]>({
    queryKey: ["chat"],
    queryFn: () => api("/api/chat"),
  });

  const sendMut = useMutation({
    mutationFn: (message: string) =>
      api<{ reply: string }>("/api/chat", { method: "POST", body: JSON.stringify({ message }) }),
    onSuccess: () => {
      setErr("");
      qc.invalidateQueries({ queryKey: ["chat"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      qc.invalidateQueries({ queryKey: ["settings"] });
    },
    onError: (e: Error) => setErr(e.message),
  });

  const clearMut = useMutation({
    mutationFn: () => api("/api/chat", { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["chat"] }),
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, sendMut.isPending]);

  function send(text: string) {
    const trimmed = text.trim();
    if (!trimmed || sendMut.isPending) return;
    setInput("");
    sendMut.mutate(trimmed);
  }

  return (
    <div className="flex flex-col h-[calc(100vh-8.5rem)] lg:h-[calc(100vh-6rem)] space-y-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2.5">
            <Bot className="h-6 w-6 text-violet-400" />
            <span>Dedicated Gemini AI Assistant</span>
          </h1>
          <p className="text-xs text-ink-400 mt-0.5">
            Ask Gemini anything — or command it to scan trends, clip a YouTube URL, switch modes, or retrain.
          </p>
        </div>
        {messages.length > 0 && (
          <button onClick={() => clearMut.mutate()} className="btn-ghost text-xs">
            <Trash2 className="h-3.5 w-3.5" /> Clear
          </button>
        )}
      </div>

      {/* Chat Area */}
      <div className="card flex-1 overflow-y-auto space-y-4">
        {isLoading ? (
          <div className="py-12 flex justify-center text-ink-400">
            <Loader2 className="h-5 w-5 animate-spin" />
          </div>
        ) : messages.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center space-y-4 py-8">
            <div className="h-14 w-14 rounded-2xl bg-gradient-to-br from-violet-500 to-pink-500 flex items-center justify-center shadow-lg shadow-violet-500/25">
              <Sparkles className="h-7 w-7 text-white" />
            </div>
            <div className="space-y-1 max-w-md">
              <div className="font-bold text-base">Hi! I&apos;m ClipMind, your dedicated Gemini AI.</div>
              <p className="text-xs text-ink-400">
                I run your clipping workflow, learn daily from the internet, and can take actions on your
                channel right from this chat.
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-2 max-w-xl pt-2">
              {QUICK_PROMPTS.map((p) => (
                <button
                  key={p}
                  onClick={() => send(p)}
                  className="px-3 py-1.5 rounded-full bg-white/5 hover:bg-violet-500/20 border border-white/10 text-xs text-slate-200 transition"
                >
                  {p}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => (
            <div key={m.id} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
              <div
                className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap ${
                  m.role === "user"
                    ? "bg-gradient-to-r from-violet-500 to-pink-500 text-white"
                    : "bg-white/[0.06] border border-white/10 text-slate-100"
                }`}
              >
                {m.content}
              </div>
            </div>
          ))
        )}

        {sendMut.isPending && (
          <div className="flex justify-start">
            <div className="rounded-2xl px-4 py-3 bg-white/[0.06] border border-white/10 text-xs text-ink-400 flex items-center gap-2">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-violet-400" />
              <span>Gemini is thinking &amp; running tools...</span>
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {err && (
        <div className="rounded-xl bg-red-500/15 border border-red-500/30 px-4 py-2 text-xs text-red-200">
          {err}
        </div>
      )}

      {/* Input */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
        className="flex gap-2"
      >
        <input
          className="input flex-1 py-3"
          placeholder="Tell Gemini what to do (e.g., 'Clip https://youtu.be/... or find trending tech videos')..."
          value={input}
          onChange={(e) => setInput(e.target.value)}
        />
        <button type="submit" disabled={!input.trim() || sendMut.isPending} className="btn-primary px-5">
          <Send className="h-4 w-4" />
        </button>
      </form>
    </div>
  );
}
