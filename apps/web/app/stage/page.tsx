"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetchWithAuth, getAccessToken, refreshAccessToken, safeReadJson } from "../lib/authToken";
import AetherStageShell, {
  CoreState,
  StageCitation,
  StageTranscriptItem,
} from "../components/AetherStageShell";
import CoreStage from "../components/CoreStage";
import AgentInspector from "../components/AgentInspector";
import {
  AgentNodeState,
  RawAgentEvent,
  applyAgentEvent,
  createInitialAgentNodes,
  finalizeAgentNodes,
} from "../components/agentTypes";

// Same-origin REST calls are proxied via Next.js rewrites so the HttpOnly cookie is first-party.
const API = "";

function isAgentCommand(text: string): string | null {
  const prefixes = ["agent:", "task:", "research:", "एजेंट:", "काम:"];
  const lower = text.trim().toLowerCase();
  for (const p of prefixes) {
    if (lower.startsWith(p.toLowerCase())) {
      return text.trim().slice(p.length).trim();
    }
  }
  return null;
}

export default function StagePage() {
  const router = useRouter();
  const [activeNav, setActiveNav] = useState<"talk" | "agents" | "knowledge" | "models" | "activity">("talk");
  const [coreState, setCoreState] = useState<CoreState>("idle");
  const [audioLevel, setAudioLevel] = useState(0);
  const [models, setModels] = useState<{ id: string; name: string }[]>([]);
  const [selectedModel, setSelectedModel] = useState("");
  const [transcript, setTranscript] = useState<StageTranscriptItem[]>([]);
  const [citations] = useState<StageCitation[]>([]);
  const [micActive, setMicActive] = useState(false);
  const [statusLabel, setStatusLabel] = useState("Ready — idle");
  const [fps, setFps] = useState<number | null>(null);
  const [coreMode, setCoreMode] = useState<"3d" | "2d-fallback" | "3d-reduced">("3d");
  const [force2D, setForce2D] = useState(false);
  const [agents, setAgents] = useState<AgentNodeState[]>(() => createInitialAgentNodes());
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);

  useEffect(() => {
    try {
      if (localStorage.getItem("aether_stage_2d") === "1") setForce2D(true);
    } catch {
      // Ignore storage errors in private browsing.
    }
  }, []);

  const toggle2DMode = useCallback(() => {
    setForce2D((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("aether_stage_2d", next ? "1" : "0");
      } catch {
        // Ignore storage errors.
      }
      return next;
    });
  }, []);

  const micStreamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number | null>(null);
  const sseAbortRef = useRef<AbortController | null>(null);

  const stopMic = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    micStreamRef.current?.getTracks().forEach((t) => t.stop());
    micStreamRef.current = null;
    if (audioCtxRef.current) {
      audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    setMicActive(false);
    setAudioLevel(0);
  }, []);

  const stopStream = useCallback(() => {
    sseAbortRef.current?.abort();
    sseAbortRef.current = null;
  }, []);

  useEffect(() => {
    return () => {
      stopMic();
      stopStream();
    };
  }, [stopMic, stopStream]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSelectedAgentId(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const apiFetch = useCallback((path: string, init: RequestInit = {}) => {
    return apiFetchWithAuth(path, init, { apiBase: API });
  }, []);

  const streamAgentTask = useCallback(
    async (taskId: string, goal: string, model: string) => {
      stopStream();
      const ctrl = new AbortController();
      sseAbortRef.current = ctrl;
      setCoreState("thinking");
      setStatusLabel(`Agent running…`);

      try {
        const res = await apiFetch(`/api/v1/agents/tasks/${taskId}/stream`, {
          signal: ctrl.signal,
          headers: { Accept: "text/event-stream" },
        });
        if (!res.ok || !res.body) {
          setStatusLabel("Agent stream unavailable");
          setCoreState("idle");
          return;
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() || "";

          for (const frame of frames) {
            const lines = frame.split("\n");
            let eventName = "message";
            let dataStr = "";
            for (const line of lines) {
              if (line.startsWith("event:")) eventName = line.slice(6).trim();
              if (line.startsWith("data:")) dataStr += line.slice(5).trim();
            }
            if (!dataStr) continue;
            if (eventName === "agent_event") {
              const ev = JSON.parse(dataStr) as RawAgentEvent;
              setAgents((prev) => applyAgentEvent(prev, ev, goal, model, true));
              setStatusLabel(`${ev.agent_name}: ${ev.event_type}`);
            } else if (eventName === "done") {
              const donePayload = JSON.parse(dataStr) as { status: string };
              setAgents((prev) => finalizeAgentNodes(prev, donePayload.status));
              setStatusLabel(`Agent ${donePayload.status}`);
              setCoreState("idle");
              // Fetch full event payloads so inspector shows full input/output/tools if recorded.
              apiFetch(`/api/v1/agents/tasks/${taskId}/events`)
                .then((r) => (r.ok ? r.json() : []))
                .then((evs: RawAgentEvent[]) => {
                  if (!Array.isArray(evs) || evs.length === 0) return;
                  setAgents(() => {
                    let next = createInitialAgentNodes();
                    for (const e of evs) next = applyAgentEvent(next, e, goal, model, false);
                    return finalizeAgentNodes(next, donePayload.status);
                  });
                })
                .catch(() => {});
            }
          }
        }
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setStatusLabel("Agent stream disconnected");
          setCoreState("idle");
        }
      }
    },
    [apiFetch, stopStream]
  );

  // Restore session from first-party HttpOnly cookie on direct /stage load, then load data.
  useEffect(() => {
    let cancelled = false;
    const bootstrap = async () => {
      if (!getAccessToken()) {
        await refreshAccessToken(API);
      }
      if (cancelled) return;
      apiFetch("/api/v1/models")
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => {
          if (cancelled || !data?.models) return;
          setModels(data.models.map((m: { id: string; name: string }) => ({ id: m.id, name: m.name })));
          setSelectedModel(data.default_model || data.models[0]?.id || "");
        })
        .catch(() => {});

      apiFetch("/api/v1/agents/tasks")
        .then((r) => (r.ok ? r.json() : []))
        .then((tasks: { id: string; goal: string; model: string; status: string }[]) => {
          if (cancelled || !Array.isArray(tasks) || tasks.length === 0) return;
          const latest = tasks[0];
          if (latest.status === "queued" || latest.status === "running") {
            streamAgentTask(latest.id, latest.goal, latest.model);
            return;
          }
          apiFetch(`/api/v1/agents/tasks/${latest.id}/events`)
            .then((r) => (r.ok ? r.json() : []))
            .then((evs: RawAgentEvent[]) => {
              if (cancelled || !Array.isArray(evs) || evs.length === 0) return;
              let next = createInitialAgentNodes();
              for (const e of evs) next = applyAgentEvent(next, e, latest.goal, latest.model, false);
              setAgents(finalizeAgentNodes(next, latest.status));
            })
            .catch(() => {});
        })
        .catch(() => {});
    };
    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, [apiFetch, streamAgentTask]);

  async function handleSendText(text: string) {
    setTranscript((prev) => [...prev, { id: crypto.randomUUID(), role: "user", text }]);

    const agentGoal = isAgentCommand(text);
    if (agentGoal) {
      setAgents(createInitialAgentNodes());
      setCoreState("thinking");
      setStatusLabel("Creating agent task…");
      try {
        const res = await apiFetch("/api/v1/agents/tasks", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ goal: agentGoal, model: selectedModel || undefined }),
        });
        if (res.status === 401) {
          setStatusLabel("Sign in required — redirecting");
          router.push("/");
          return;
        }
        const { data: task, rawText } = await safeReadJson<{
          id: string;
          goal: string;
          model: string;
          detail?: string;
        }>(res);
        if (!res.ok || !task?.id) {
          throw new Error(
            task?.detail ||
              (rawText ? rawText.slice(0, 180) : `Failed to start agent task (HTTP ${res.status}).`)
          );
        }
        setTranscript((prev) => [
          ...prev,
          { id: task.id, role: "assistant", text: `Started agent task: ${task.goal}` },
        ]);
        streamAgentTask(task.id, task.goal, task.model);
      } catch (err) {
        setStatusLabel(err instanceof Error ? err.message : "Agent error");
        setCoreState("idle");
      }
      return;
    }

    setCoreState("thinking");
    setAudioLevel(0.25);
    setStatusLabel("Thinking...");
    try {
      const res = await apiFetch("/api/v1/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, model: selectedModel || undefined }),
      });
      if (res.status === 401) {
        setStatusLabel("Sign in required — redirecting");
        router.push("/");
        return;
      }
      const { data, rawText } = await safeReadJson<{
        detail?: string;
        model?: string;
        message?: { id: string; content: string };
      }>(res);
      if (!res.ok || !data?.message) {
        throw new Error(
          data?.detail ||
            (rawText ? rawText.slice(0, 180) : `Request failed (HTTP ${res.status}).`)
        );
      }
      setCoreState("speaking");
      setAudioLevel(0.5);
      setTranscript((prev) => [
        ...prev,
        { id: data.message!.id, role: "assistant", text: data.message!.content },
      ]);
      setStatusLabel(`Replied via ${data.model || selectedModel || "model"}`);
      setTimeout(() => {
        setCoreState("idle");
        setAudioLevel(0);
      }, 900);
    } catch (err) {
      setStatusLabel(err instanceof Error ? err.message : "Error");
      setCoreState("idle");
      setAudioLevel(0);
    }
  }

  async function handleToggleMic() {
    if (micActive) {
      stopMic();
      setCoreState("idle");
      setStatusLabel("Ready — idle");
      return;
    }

    setMicActive(true);
    setCoreState("listening");
    setStatusLabel("Listening (mic active)");

    try {
      if (!navigator.mediaDevices?.getUserMedia) return;
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      micStreamRef.current = stream;
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);

      const sample = () => {
        analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (let i = 0; i < data.length; i += 1) {
          const v = (data[i] - 128) / 128;
          sum += v * v;
        }
        const rms = Math.sqrt(sum / data.length);
        setAudioLevel(Math.min(1, rms * 4.5));
        rafRef.current = requestAnimationFrame(sample);
      };
      rafRef.current = requestAnimationFrame(sample);
    } catch {
      setStatusLabel("Listening (mic unavailable — text fallback ready)");
      setAudioLevel(0.2);
    }
  }

  const telemetry =
    force2D
      ? "2D manual"
      : coreMode === "2d-fallback"
        ? "2D fallback"
        : coreMode === "3d-reduced"
          ? "3D · reduced motion"
          : fps !== null
            ? `3D · ${fps} FPS`
            : "3D";

  const selectedNode = agents.find((a) => a.id === selectedAgentId) || null;

  return (
    <AetherStageShell
      activeNav={activeNav}
      onNav={(id) => {
        setActiveNav(id);
        if (id !== "talk") router.push("/");
      }}
      coreState={coreState}
      audioLevel={audioLevel}
      models={models}
      selectedModel={selectedModel}
      onSelectModel={setSelectedModel}
      transcript={transcript}
      citations={citations}
      onSendText={handleSendText}
      onToggleMic={handleToggleMic}
      micActive={micActive}
      statusLabel={`${statusLabel} · ${telemetry}`}
      headerActions={
        <button
          type="button"
          className={`aether-mode-toggle ${force2D ? "active" : ""}`}
          onClick={toggle2DMode}
          aria-pressed={force2D}
          aria-label={force2D ? "Switch to 3D Core" : "Switch to 2D Core"}
        >
          {force2D ? "Use 3D" : "Use 2D"}
        </button>
      }
    >
      <div className="aether-stage-inner">
        <CoreStage
          coreState={coreState}
          audioLevel={audioLevel}
          onFpsSample={setFps}
          onModeChange={setCoreMode}
          agents={agents}
          selectedAgentId={selectedAgentId}
          onSelectAgent={setSelectedAgentId}
          force2D={force2D}
        />

        {selectedNode && (
          <AgentInspector node={selectedNode} onClose={() => setSelectedAgentId(null)} />
        )}
      </div>
    </AetherStageShell>
  );
}
