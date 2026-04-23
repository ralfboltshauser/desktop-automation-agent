"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { apiJson } from "@/lib/api";
import { consumeRunLogStream } from "@/lib/streamRunLogs";

type SessionSummary = {
  id: string;
  title: string;
  summary: string | null;
  createdAt: string;
};

type SessionDetail = {
  id: string;
  title: string | null;
  summary: string | null;
  createdAt: string;
  phase: string;
  errorMessage: string | null;
  lastRun: { runId?: string; status?: string; error?: string | null } | null;
};

type RecordStatus = { phase: "idle" | "recording"; sessionId: string | null };

function formatWhen(iso: string): string {
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}

export function ControlPanel() {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [recordStatus, setRecordStatus] = useState<RecordStatus>({
    phase: "idle",
    sessionId: null,
  });
  const [busyRecord, setBusyRecord] = useState(false);
  const [analyzingId, setAnalyzingId] = useState<string | null>(null);
  const [startingRun, setStartingRun] = useState<Record<string, boolean>>({});
  const [agentLogLines, setAgentLogLines] = useState<string[]>([]);
  const [agentLogSessionId, setAgentLogSessionId] = useState<string | null>(null);
  const runStreamAbortRef = useRef<AbortController | null>(null);
  const logEndRef = useRef<HTMLDivElement | null>(null);

  const refreshSessions = useCallback(async () => {
    try {
      const rows = await apiJson<SessionSummary[]>("/api/sessions");
      setSessions(rows);
    } catch (e) {
      toast.error(
        e instanceof Error ? e.message : "Failed to load sessions — is the API running?",
      );
    } finally {
      setLoadingList(false);
    }
  }, []);

  const refreshRecordStatus = useCallback(async () => {
    try {
      const s = await apiJson<RecordStatus>("/api/record/status");
      setRecordStatus(s);
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    void refreshSessions();
    void refreshRecordStatus();
  }, [refreshSessions, refreshRecordStatus]);

  useEffect(() => {
    if (recordStatus.phase !== "recording") return;
    const id = setInterval(() => void refreshRecordStatus(), 2000);
    return () => clearInterval(id);
  }, [recordStatus.phase, refreshRecordStatus]);

  useEffect(() => {
    if (!analyzingId) return;
    const id = setInterval(async () => {
      try {
        const d = await apiJson<SessionDetail>(`/api/sessions/${analyzingId}`);
        if (d.phase === "ready") {
          setAnalyzingId(null);
          toast.success("Workflow saved.");
          void refreshSessions();
        } else if (d.phase === "error") {
          setAnalyzingId(null);
          toast.error(d.errorMessage || "Analysis failed");
          void refreshSessions();
        }
      } catch {
        /* ignore */
      }
    }, 2000);
    return () => clearInterval(id);
  }, [analyzingId, refreshSessions]);

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [agentLogLines]);

  async function onRecord() {
    setBusyRecord(true);
    try {
      const r = await apiJson<{ sessionId: string; phase: string }>(
        "/api/record/start",
        { method: "POST" },
      );
      setRecordStatus({ phase: "recording", sessionId: r.sessionId });
      toast.message("Recording", {
        description:
          "Switch to the app you are demonstrating. Avoid clicking this browser tab — clicks here are captured too.",
      });
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not start recording");
    } finally {
      setBusyRecord(false);
    }
  }

  async function onStop() {
    setBusyRecord(true);
    try {
      const r = await apiJson<{ sessionId: string; phase: string }>(
        "/api/record/stop",
        { method: "POST" },
      );
      setRecordStatus({ phase: "idle", sessionId: null });
      setAnalyzingId(r.sessionId);
      toast.message("Analyzing", {
        description: "Whisper + workflow model are running…",
      });
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not stop recording");
    } finally {
      setBusyRecord(false);
    }
  }

  async function onStartWorkflow(sessionId: string) {
    runStreamAbortRef.current?.abort();
    const ac = new AbortController();
    runStreamAbortRef.current = ac;

    setAgentLogLines([]);
    setAgentLogSessionId(sessionId);
    setStartingRun((m) => ({ ...m, [sessionId]: true }));

    try {
      const run = await apiJson<{ runId: string; sessionId: string; status: string }>(
        `/api/sessions/${sessionId}/run`,
        { method: "POST" },
      );
      toast.message("Run started", { description: `Streaming logs for ${run.runId.slice(0, 8)}…` });

      await consumeRunLogStream(
        sessionId,
        run.runId,
        (ev) => {
          if (ev.type === "log") {
            setAgentLogLines((prev) => [...prev, ev.line]);
            return;
          }
          if (ev.type === "error") {
            toast.error(ev.message);
            return;
          }
          if (ev.type === "end") {
            if (ev.status === "done") {
              toast.success("Browser run finished.");
            } else {
              toast.error(ev.error || "Browser run failed");
            }
          }
        },
        ac.signal,
      );
    } catch (e) {
      const err = e as Error;
      if (err.name !== "AbortError") {
        toast.error(err.message || "Run or log stream failed");
      }
    } finally {
      setStartingRun((m) => ({ ...m, [sessionId]: false }));
      if (runStreamAbortRef.current === ac) {
        runStreamAbortRef.current = null;
      }
    }
  }

  useEffect(
    () => () => {
      runStreamAbortRef.current?.abort();
    },
    [],
  );

  const recording = recordStatus.phase === "recording";

  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 lg:px-8">
      <header className="mb-12 border-b border-zinc-800 pb-10">
        <p className="session-id mb-2 text-xs uppercase tracking-[0.25em] text-amber-500/90">
          Local control surface
        </p>
        <h1 className="text-4xl font-bold tracking-tight text-zinc-50 sm:text-5xl">
          Workflow recorder
        </h1>
        <p className="mt-4 max-w-2xl text-lg text-zinc-400">
          Capture narration and click screenshots, then replay saved flows through
          your Chrome profile via the agent.
        </p>
      </header>

      <section className="mb-14 grid gap-6 rounded-sm border border-zinc-800 bg-zinc-950/80 p-6 shadow-[0_0_0_1px_rgba(251,191,36,0.06)] sm:grid-cols-[1fr_auto] sm:items-center">
        <div>
          <h2 className="text-lg font-semibold text-zinc-100">Capture</h2>
          <p className="mt-1 text-sm text-zinc-500">
            While recording, use another window or monitor for the demo — left-clicks
            in this tab are still logged as steps.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {recording && (
            <span className="rec-indicator session-id relative rounded-sm border border-amber-500/60 bg-amber-500/20 px-2 py-1 text-[10px] font-bold uppercase tracking-[0.2em] text-amber-100">
              Rec
            </span>
          )}
          <button
            type="button"
            disabled={busyRecord || recording}
            onClick={() => void onRecord()}
            className="relative min-h-[52px] min-w-[140px] rounded-sm border-2 border-amber-500/80 bg-amber-500/10 px-6 text-sm font-semibold uppercase tracking-wider text-amber-100 transition hover:bg-amber-500/20 disabled:cursor-not-allowed disabled:opacity-40"
          >
            Record
          </button>
          <button
            type="button"
            disabled={busyRecord || !recording}
            onClick={() => void onStop()}
            className="min-h-[52px] min-w-[120px] rounded-sm border border-zinc-600 bg-zinc-900 px-5 text-sm font-medium text-zinc-200 transition hover:border-zinc-500 hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40"
          >
            Stop
          </button>
          {recording && (
            <span className="session-id text-xs text-red-400/90">
              ● LIVE {recordStatus.sessionId}
            </span>
          )}
          {analyzingId && (
            <span className="session-id text-xs text-amber-300/90">
              Analyzing {analyzingId}…
            </span>
          )}
        </div>
      </section>

      <section>
        <div className="mb-6 flex items-end justify-between gap-4">
          <h2 className="text-xl font-semibold text-zinc-100">Saved workflows</h2>
          <button
            type="button"
            onClick={() => {
              setLoadingList(true);
              void refreshSessions();
            }}
            className="session-id text-xs font-medium uppercase tracking-wider text-amber-500/90 hover:text-amber-400"
          >
            Refresh
          </button>
        </div>

        {loadingList ? (
          <p className="text-zinc-500">Loading…</p>
        ) : sessions.length === 0 ? (
          <p className="rounded-sm border border-dashed border-zinc-800 p-8 text-center text-zinc-500">
            No completed workflows yet. Record once and wait for analysis to finish.
          </p>
        ) : (
          <ul className="grid gap-4 sm:grid-cols-2">
            {sessions.map((s) => (
              <li
                key={s.id}
                className="group flex flex-col justify-between rounded-sm border border-zinc-800 bg-linear-to-br from-zinc-950 to-zinc-900/60 p-5 transition hover:border-amber-500/25"
              >
                <div>
                  <h3 className="text-lg font-semibold text-zinc-50">{s.title}</h3>
                  <p className="session-id mt-1 text-xs text-zinc-500">
                    {formatWhen(s.createdAt)} · {s.id}
                  </p>
                  {s.summary && (
                    <p className="mt-3 line-clamp-3 text-sm leading-relaxed text-zinc-400">
                      {s.summary}
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  disabled={!!startingRun[s.id]}
                  onClick={() => void onStartWorkflow(s.id)}
                  className="mt-5 w-full rounded-sm border border-amber-600/50 bg-amber-500/15 py-2.5 text-sm font-semibold text-amber-100 transition hover:bg-amber-500/25 disabled:opacity-50"
                >
                  {startingRun[s.id] ? "Run in progress…" : "Start"}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {(Object.values(startingRun).some(Boolean) ||
        agentLogLines.length > 0 ||
        agentLogSessionId) && (
        <section className="mt-14 border-t border-zinc-800 pt-10">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-xl font-semibold text-zinc-100">Agent log</h2>
            <div className="flex items-center gap-3">
              {agentLogSessionId && (
                <span className="session-id text-xs text-zinc-500">
                  Session {agentLogSessionId}
                </span>
              )}
              <button
                type="button"
                onClick={() => {
                  setAgentLogLines([]);
                  setAgentLogSessionId(null);
                }}
                className="session-id text-xs font-medium uppercase tracking-wider text-zinc-500 hover:text-zinc-300"
              >
                Clear
              </button>
            </div>
          </div>
          <pre className="session-id max-h-88 overflow-x-auto overflow-y-auto rounded-sm border border-zinc-800 bg-black/50 p-4 text-[11px] leading-relaxed text-zinc-300 whitespace-pre-wrap wrap-break-word">
            {agentLogLines.length === 0 ? (
              <span className="text-zinc-600">Waiting for log lines…</span>
            ) : (
              agentLogLines.join("\n")
            )}
            <div ref={logEndRef} />
          </pre>
        </section>
      )}
    </div>
  );
}
