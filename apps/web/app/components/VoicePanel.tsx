"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { Hand, Mic, MicOff, Radio, Send, Square } from "lucide-react";
import { getAccessToken } from "../lib/authToken";

export type VoiceState = "idle" | "listening" | "thinking" | "speaking";
export type VoiceMode = "push_to_talk" | "hands_free";

type VoiceLanguage = {
  code: string;
  name: string;
  native_name: string;
};

type VoiceConfig = {
  provider: string;
  model: string;
  configured: boolean;
  barge_in?: boolean;
  ttfa_target_ms?: number;
  language_mode?: string;
  language_count?: number;
  languages: string[];
  supported_languages?: VoiceLanguage[];
  modes: string[];
  sample_rate_in: number;
  sample_rate_out: number;
};

type TranscriptLine = {
  id: string;
  role: "user" | "assistant";
  text: string;
};

function downsampleTo16k(input: Float32Array, inputSampleRate: number): Float32Array {
  const targetRate = 16000;
  if (inputSampleRate === targetRate) return input;
  const ratio = inputSampleRate / targetRate;
  const outLength = Math.max(1, Math.floor(input.length / ratio));
  const out = new Float32Array(outLength);
  for (let i = 0; i < outLength; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j++) {
      sum += input[j];
      count += 1;
    }
    out[i] = count > 0 ? sum / count : input[start] || 0;
  }
  return out;
}

function float32ToPcm16Base64(samples: Float32Array): string {
  const buf = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buf);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  const bytes = new Uint8Array(buf);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
}

export default function VoicePanel({
  apiBase,
  apiFetch,
}: {
  apiBase: string;
  apiFetch: (path: string, init?: RequestInit) => Promise<Response>;
}) {
  const [config, setConfig] = useState<VoiceConfig | null>(null);
  const [connected, setConnected] = useState(false);
  const [voiceMode, setVoiceMode] = useState<VoiceMode>("push_to_talk");
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [audioLevel, setAudioLevel] = useState(0);
  const [sentChunks, setSentChunks] = useState(0);
  const [sentBytes, setSentBytes] = useState(0);
  const [ttfaMs, setTtfaMs] = useState<number | null>(null);
  const [micDenied, setMicDenied] = useState(false);
  const [micActive, setMicActive] = useState(false);
  const [textInput, setTextInput] = useState("");
  const [error, setError] = useState("");
  const [transcript, setTranscript] = useState<TranscriptLine[]>([]);
  const [activeAgentTaskId, setActiveAgentTaskId] = useState<string | null>(null);
  const [agentStatus, setAgentStatus] = useState<string>("");
  const [pendingApprovalGoal, setPendingApprovalGoal] = useState<string | null>(null);
  const [spokenUpdates, setSpokenUpdates] = useState(true);
  const [selectedLanguage, setSelectedLanguage] = useState("auto");
  const sseAbortRef = useRef<AbortController | null>(null);

  const speakBrief = useCallback(
    (text: string) => {
      if (!spokenUpdates || typeof window === "undefined" || !("speechSynthesis" in window)) return;
      try {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text.slice(0, 180));
        utter.rate = 1.05;
        window.speechSynthesis.speak(utter);
      } catch {
        /* Ignore TTS failure on restricted browsers */
      }
    },
    [spokenUpdates]
  );

  const cancelActiveAgent = useCallback(async () => {
    sseAbortRef.current?.abort();
    sseAbortRef.current = null;
    if (!activeAgentTaskId) return;
    await apiFetch(`/api/v1/agents/tasks/${activeAgentTaskId}/cancel`, { method: "POST" });
    setAgentStatus("cancelled");
    setActiveAgentTaskId(null);
    setVoiceState("idle");
    speakBrief("Task stopped.");
  }, [activeAgentTaskId, apiFetch, speakBrief]);

  const startAgentFromVoice = useCallback(
    async (goal: string) => {
      setPendingApprovalGoal(null);
      setAgentStatus("queued");
      setVoiceState("thinking");
      const res = await apiFetch("/api/v1/agents/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ goal, max_iterations: 6 }),
      });
      if (!res.ok) {
        setError("Could not start agent task.");
        setVoiceState("idle");
        return;
      }
      const task = await res.json();
      setActiveAgentTaskId(task.id);
      setTranscript((prev) => [
        ...prev,
        { id: crypto.randomUUID(), role: "assistant", text: `Started agent task: ${goal}` },
      ]);
      speakBrief(`Starting agent task: ${goal}`);

      // Stream real SSE progress updates
      sseAbortRef.current?.abort();
      const ctrl = new AbortController();
      sseAbortRef.current = ctrl;
      const token = getAccessToken() || "";
      fetch(`${apiBase}/api/v1/agents/tasks/${task.id}/stream`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        signal: ctrl.signal,
      })
        .then(async (streamRes) => {
          if (!streamRes.ok || !streamRes.body) return;
          const reader = streamRes.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const blocks = buffer.split("\n\n");
            buffer = blocks.pop() || "";
            for (const block of blocks) {
              const dataLine = block.split("\n").find((l) => l.startsWith("data:"));
              if (!dataLine) continue;
              const payload = JSON.parse(dataLine.slice(5).trim());
              if (payload.agent_name && payload.summary) {
                setAgentStatus(`${payload.agent_name}: ${payload.summary}`);
                setTranscript((prev) => [
                  ...prev,
                  { id: crypto.randomUUID(), role: "assistant", text: `[${payload.agent_name}] ${payload.summary}` },
                ]);
                speakBrief(`${payload.agent_name}: ${payload.summary}`);
              } else if (payload.status) {
                setAgentStatus(payload.status);
                setActiveAgentTaskId(null);
                setVoiceState("idle");
                speakBrief(`Agent task ${payload.status}.`);
              }
            }
          }
        })
        .catch(() => {});
    },
    [apiBase, apiFetch, speakBrief]
  );

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const outCtxRef = useRef<AudioContext | null>(null);
  const nextTimeRef = useRef(0);
  const activeSourcesRef = useRef<AudioBufferSourceNode[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const procRef = useRef<ScriptProcessorNode | null>(null);
  const muteGainRef = useRef<GainNode | null>(null);
  const voiceStateRef = useRef<VoiceState>("idle");
  const silenceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const turnSentRef = useRef(false);
  const micActiveRef = useRef(false);
  const startingMicRef = useRef(false);
  const holdCanceledRef = useRef(false);
  const thinkingTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    voiceStateRef.current = voiceState;
    if (thinkingTimerRef.current) {
      clearTimeout(thinkingTimerRef.current);
      thinkingTimerRef.current = null;
    }
    if (voiceState === "thinking") {
      thinkingTimerRef.current = setTimeout(() => {
        setVoiceState("idle");
        setError("No response arrived from Gemini Live within 12s after audio ended. Check backend logs for safe chunk/byte counts.");
      }, 12000);
    }
    return () => {
      if (thinkingTimerRef.current) {
        clearTimeout(thinkingTimerRef.current);
        thinkingTimerRef.current = null;
      }
    };
  }, [voiceState]);

  useEffect(() => {
    apiFetch("/api/v1/voice/config")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        setConfig(data);
      })
      .catch(() => {});
  }, [apiFetch]);

  const stopPlayback = useCallback(() => {
    for (const src of activeSourcesRef.current) {
      try {
        src.stop();
      } catch {
        /* Already stopped */
      }
    }
    activeSourcesRef.current = [];
    nextTimeRef.current = 0;
  }, []);

  const playPcm24k = useCallback((base64: string) => {
    if (!outCtxRef.current) {
      outCtxRef.current = new AudioContext({ sampleRate: 24000 });
    }
    const ctx = outCtxRef.current;
    if (ctx.state === "suspended") {
      ctx.resume().catch(() => {});
    }
    let binary = "";
    try {
      const normalized = base64.trim().replace(/-/g, "+").replace(/_/g, "/");
      const padded = normalized.padEnd(normalized.length + ((4 - (normalized.length % 4)) % 4), "=");
      binary = atob(padded);
    } catch {
      return;
    }
    const len = binary.length;
    const buf = new ArrayBuffer(len);
    const bytes = new Uint8Array(buf);
    for (let i = 0; i < len; i++) bytes[i] = binary.charCodeAt(i);
    const view = new DataView(buf);
    const samples = new Float32Array(len / 2);
    for (let i = 0; i < samples.length; i++) samples[i] = view.getInt16(i * 2, true) / 32768;

    const audioBuffer = ctx.createBuffer(1, samples.length, 24000);
    audioBuffer.getChannelData(0).set(samples);
    const src = ctx.createBufferSource();
    src.buffer = audioBuffer;
    src.connect(ctx.destination);
    activeSourcesRef.current.push(src);
    src.onended = () => {
      activeSourcesRef.current = activeSourcesRef.current.filter((item) => item !== src);
    };
    const startAt = Math.max(ctx.currentTime, nextTimeRef.current);
    src.start(startAt);
    nextTimeRef.current = startAt + audioBuffer.duration;
  }, []);

  const interruptReply = useCallback(() => {
    stopPlayback();
    setVoiceState("listening");
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "interrupt" }));
    }
  }, [stopPlayback]);

  const stopMic = useCallback(() => {
    const wasActive = micActiveRef.current;
    holdCanceledRef.current = true;
    startingMicRef.current = false;
    micActiveRef.current = false;
    if (silenceTimerRef.current) {
      clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
    procRef.current?.disconnect();
    procRef.current = null;
    muteGainRef.current?.disconnect();
    muteGainRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    audioCtxRef.current?.close().catch(() => {});
    audioCtxRef.current = null;
    setMicActive(false);
    setAudioLevel(0);
    if (wasActive && wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "stop_listening" }));
    }
  }, []);

  const disconnect = useCallback(() => {
    stopMic();
    stopPlayback();
    wsRef.current?.close();
    wsRef.current = null;
    setConnected(false);
    setVoiceState("idle");
    setAudioLevel(0);
  }, [stopMic, stopPlayback]);

  useEffect(() => () => disconnect(), [disconnect]);

  const ensureConnected = useCallback(async (): Promise<WebSocket | null> => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) return wsRef.current;
    setError("");
    const cleanBase = apiBase.trim().replace(/\/$/, "");
    if (!/^https?:\/\//i.test(cleanBase)) {
      setError("Voice WebSocket URL is misconfigured on this deployment.");
      setVoiceState("idle");
      return null;
    }
    const wsBase = cleanBase.replace(/^http/i, "ws");
    const token = getAccessToken() || "";
    let ws: WebSocket;
    try {
      ws = new WebSocket(
        `${wsBase}/api/v1/voice/live?token=${encodeURIComponent(token)}&language=${encodeURIComponent(selectedLanguage)}`
      );
    } catch (err) {
      setError(err instanceof Error ? `Voice connection failed: ${err.message}` : "Invalid voice WebSocket URL.");
      setConnected(false);
      setVoiceState("idle");
      return null;
    }
    wsRef.current = ws;

    return new Promise((resolve) => {
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === "ready") {
            setConnected(true);
            resolve(ws);
          } else if (msg.type === "state") {
            setVoiceState(msg.state);
            setAudioLevel(typeof msg.level === "number" ? msg.level : 0);
          } else if (msg.type === "metrics" && typeof msg.ttfa_ms === "number") {
            setTtfaMs(msg.ttfa_ms);
          } else if (msg.type === "interrupted") {
            stopPlayback();
          } else if (msg.type === "agent_command") {
            if (msg.action === "stop") {
              cancelActiveAgent();
            } else if (msg.action === "start" && msg.goal) {
              // On-screen approval before starting autonomous multi-agent execution
              setPendingApprovalGoal(msg.goal);
              speakBrief("Please approve on screen to run this agent task.");
            }
          } else if (msg.type === "transcript" && msg.text) {
            setTranscript((prev) => [
              ...prev,
              { id: crypto.randomUUID(), role: msg.role, text: msg.text },
            ]);
          } else if (msg.type === "audio" && msg.data) {
            playPcm24k(msg.data);
          } else if (msg.type === "tts_text" && msg.text) {
            speakBrief(msg.text);
          } else if (msg.type === "error") {
            setError(msg.message || "Voice error.");
            resolve(null);
          }
        } catch {
          /* Ignore malformed frame */
        }
      };
      ws.onerror = () => {
        setError("Could not connect to voice WebSocket.");
        setConnected(false);
        resolve(null);
      };
      ws.onclose = () => {
        setConnected(false);
        setVoiceState("idle");
        setAudioLevel(0);
      };
    });
  }, [apiBase, playPcm24k, selectedLanguage, speakBrief, stopPlayback]);

  async function startMic(handsFree: boolean) {
    if (startingMicRef.current || micActiveRef.current) return;
    setError("");
    holdCanceledRef.current = false;
    startingMicRef.current = true;
    turnSentRef.current = false;
    setSentChunks(0);
    setSentBytes(0);

    // Pre-warm output AudioContext inside user gesture so browser autoplay never mutes replies.
    if (!outCtxRef.current) {
      try {
        outCtxRef.current = new AudioContext({ sampleRate: 24000 });
      } catch {
        outCtxRef.current = new AudioContext();
      }
    }
    if (outCtxRef.current.state === "suspended") {
      outCtxRef.current.resume().catch(() => {});
    }

    const ws = await ensureConnected();
    if (!ws || holdCanceledRef.current) {
      startingMicRef.current = false;
      return;
    }
    if (voiceStateRef.current === "speaking") {
      interruptReply();
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      if (holdCanceledRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        startingMicRef.current = false;
        return;
      }
      setMicDenied(false);
      streamRef.current = stream;

      const ctx = new AudioContext();
      audioCtxRef.current = ctx;
      if (ctx.state === "suspended") {
        await ctx.resume();
      }
      const source = ctx.createMediaStreamSource(stream);
      const processor = ctx.createScriptProcessor(4096, 1, 1);
      const muteGain = ctx.createGain();
      muteGain.gain.value = 0;
      procRef.current = processor;
      muteGainRef.current = muteGain;

      const VAD_THRESHOLD = 0.04;
      const BARGE_IN_THRESHOLD = 0.1;
      processor.onaudioprocess = (e) => {
        if (ws.readyState !== WebSocket.OPEN || !micActiveRef.current) return;
        const rawInput = e.inputBuffer.getChannelData(0);
        const input = downsampleTo16k(rawInput, ctx.sampleRate);
        let sum = 0;
        for (let i = 0; i < input.length; i++) sum += input[i] * input[i];
        const rms = Math.min(1, Math.sqrt(sum / input.length) * 4.5);
        setAudioLevel(rms);

        if (handsFree) {
          // Barge-in when user talks over Aether
          if (rms > BARGE_IN_THRESHOLD && voiceStateRef.current === "speaking") {
            interruptReply();
          }
          if (rms > VAD_THRESHOLD) {
            turnSentRef.current = false;
            if (silenceTimerRef.current) {
              clearTimeout(silenceTimerRef.current);
              silenceTimerRef.current = null;
            }
            const pcmB64 = float32ToPcm16Base64(input);
            setSentChunks((c) => c + 1);
            setSentBytes((b) => b + input.length * 2);
            ws.send(JSON.stringify({ type: "audio", data: pcmB64, sample_rate: 16000, level: rms }));
          } else if (!turnSentRef.current && !silenceTimerRef.current && voiceStateRef.current === "listening") {
            silenceTimerRef.current = setTimeout(() => {
              turnSentRef.current = true;
              silenceTimerRef.current = null;
              if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "stop_listening" }));
            }, 900);
          }
        } else {
          const pcmB64 = float32ToPcm16Base64(input);
          setSentChunks((c) => c + 1);
          setSentBytes((b) => b + input.length * 2);
          ws.send(JSON.stringify({ type: "audio", data: pcmB64, sample_rate: 16000, level: rms }));
        }
      };

      source.connect(processor);
      processor.connect(muteGain);
      muteGain.connect(ctx.destination);
      startingMicRef.current = false;
      micActiveRef.current = true;
      setMicActive(true);
      setVoiceState("listening");
    } catch {
      startingMicRef.current = false;
      micActiveRef.current = false;
      setMicDenied(true);
      setError("Microphone permission denied or unavailable. Use the text fallback below.");
    }
  }

  async function sendTextFallback(e: FormEvent) {
    e.preventDefault();
    const text = textInput.trim();
    if (!text) return;
    setTextInput("");
    const ws = await ensureConnected();
    if (!ws) return;
    if (voiceStateRef.current === "speaking") interruptReply();
    ws.send(JSON.stringify({ type: "text", text }));
  }

  const targetMs = config?.ttfa_target_ms ?? 1500;

  return (
    <div className="studio-area">
      <div className="studio-header">
        <div>
          <div className="eyebrow">GEMINI LIVE · STEP 2 · BARGE-IN & HANDS-FREE</div>
          <h2>Talk</h2>
          <p>
            Switch between Push-to-Talk and Hands-Free (VAD). Interrupt Aether mid-sentence with barge-in.
            Measured time-to-first-audio (TTFA) is shown honestly below.
          </p>
        </div>
        {connected && (
          <button className="icon-button" style={{ width: "auto", padding: "0 12px", fontSize: 12 }} onClick={disconnect}>
            Disconnect
          </button>
        )}
      </div>

      {config && !config.configured && (
        <div className="error-banner">
          Gemini Live is not configured on the server. Set <code>AETHER_GEMINI_API_KEY</code> in backend env vars to enable live audio.
        </div>
      )}
      {error && <div className="error-banner">{error}</div>}
      {pendingApprovalGoal && (
        <div className="studio-card" style={{ marginBottom: 14, borderColor: "var(--text)" }}>
          <div className="card-head">
            <h3>Approval Required Before Running Agents</h3>
          </div>
          <p className="muted-copy" style={{ marginBottom: 12, color: "var(--text)" }}>
            Goal: <strong>{pendingApprovalGoal}</strong>
          </p>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="run-button" onClick={() => startAgentFromVoice(pendingApprovalGoal)}>
              Approve &amp; Run
            </button>
            <button className="icon-button" style={{ width: "auto", padding: "0 12px", fontSize: 12 }} onClick={() => setPendingApprovalGoal(null)}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {activeAgentTaskId && (
        <div className="studio-card" style={{ marginBottom: 14 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
            <span style={{ fontSize: 12 }}>Agent status: <strong>{agentStatus || "running"}</strong></span>
            <button className="icon-button" style={{ width: "auto", padding: "0 12px", fontSize: 12 }} onClick={cancelActiveAgent}>
              Stop Agent
            </button>
          </div>
        </div>
      )}

      <div className="studio-grid">
        <div className="studio-card">
          <div className="card-head">
            <h3>Core State</h3>
            <span className={`badge ${voiceState === "idle" ? "" : "running"}`}>{voiceState}</span>
          </div>

          <div className="kb-tabs">
            <button
              className={voiceMode === "push_to_talk" ? "active" : ""}
              onClick={() => { if (micActive) stopMic(); setVoiceMode("push_to_talk"); }}
            >
              Push-to-Talk
            </button>
            <button
              className={voiceMode === "hands_free" ? "active" : ""}
              onClick={() => { if (micActive) stopMic(); setVoiceMode("hands_free"); }}
            >
              Hands-Free
            </button>
          </div>

          <label className="budget-label" style={{ marginBottom: 12, width: "100%", justifyContent: "space-between" }}>
            <span>Voice Provider</span>
            <select
              value="gemini_live"
              disabled
              aria-label="Active voice provider"
              style={{ maxWidth: 220 }}
            >
              <option value="gemini_live">Gemini Live</option>
            </select>
          </label>

          <div className="telemetry" style={{ marginBottom: 12 }}>
            <span>Level: <strong>{(audioLevel * 100).toFixed(0)}%</strong></span>
            <span>Sent: <strong>{sentChunks}</strong> chunks · <strong>{(sentBytes / 1024).toFixed(1)} KB</strong></span>
            <span>
              TTFA:{" "}
              <strong>{ttfaMs !== null ? `${ttfaMs} ms` : "—"}</strong>{" "}
              <small style={{ color: "var(--muted)" }}>(target &lt;{targetMs}ms)</small>
            </span>
          </div>

          <div
            aria-label="Audio level meter"
            style={{
              height: 8,
              borderRadius: 999,
              background: "var(--surface-2)",
              border: "1px solid var(--border)",
              overflow: "hidden",
              marginBottom: 14,
            }}
          >
            <div
              style={{
                height: "100%",
                width: `${Math.round(audioLevel * 100)}%`,
                background: "var(--text)",
                transition: "width 80ms linear",
              }}
            />
          </div>

          {voiceMode === "push_to_talk" ? (
            <button
              type="button"
              className="run-button"
              style={{ width: "100%", height: 48, marginBottom: 10, touchAction: "none" }}
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture?.(e.pointerId);
                startMic(false);
              }}
              onPointerUp={(e) => {
                e.currentTarget.releasePointerCapture?.(e.pointerId);
                stopMic();
              }}
              onPointerCancel={stopMic}
            >
              {micActive ? <Radio size={16} /> : micDenied ? <MicOff size={16} /> : <Mic size={16} />}
              {micActive ? "Listening... release to send" : "Hold to Talk"}
            </button>
          ) : (
            <button
              type="button"
              className="run-button"
              style={{ width: "100%", height: 48, marginBottom: 10 }}
              onClick={() => (micActive ? stopMic() : startMic(true))}
            >
              {micActive ? <Square size={14} /> : <Radio size={16} />}
              {micActive ? "Stop Hands-Free Mic" : "Start Hands-Free Listening"}
            </button>
          )}

          {voiceState === "speaking" && (
            <button
              type="button"
              className="icon-button"
              style={{ width: "100%", height: 38, marginBottom: 12, fontSize: 12, gap: 6, display: "flex", alignItems: "center", justifyContent: "center" }}
              onClick={interruptReply}
            >
              <Hand size={14} /> Interrupt (Barge-in)
            </button>
          )}

          <div style={{ marginBottom: 12 }}>
            <label htmlFor="voice-lang-select" className="section-label" style={{ display: "block", marginBottom: 6 }}>
              Voice Language ({config?.language_count ?? 100} supported)
            </label>
            <select
              id="voice-lang-select"
              className="model-select"
              style={{
                width: "100%",
                maxWidth: "100%",
                padding: "8px 10px",
                borderRadius: 8,
                border: "1px solid var(--border)",
                background: "var(--surface-2)",
              }}
              value={selectedLanguage}
              onChange={(e) => {
                setSelectedLanguage(e.target.value);
                if (connected) disconnect();
              }}
            >
              {(config?.supported_languages || [{ code: "auto", name: "Auto-detect (100 languages)", native_name: "Auto" }]).map(
                (lang) => (
                  <option key={lang.code} value={lang.code}>
                    {lang.name}
                    {lang.code !== "auto" && lang.native_name !== lang.name ? ` — ${lang.native_name}` : ""}
                  </option>
                )
              )}
            </select>
          </div>

          <p className="muted-copy" style={{ marginBottom: 10 }}>
            Auto-detect across 100 languages (English, Hindi &amp; Hinglish live-tested). Try <code>task: ...</code> to
            launch agents or <code>stop</code> to cancel.
          </p>
          <label className="budget-label" style={{ marginBottom: 10 }}>
            <input type="checkbox" checked={spokenUpdates} onChange={(e) => setSpokenUpdates(e.target.checked)} />
            Spoken agent progress updates
          </label>

          <form className="kb-form" onSubmit={sendTextFallback}>
            <input
              type="text"
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              placeholder="Text fallback (e.g. Namaste!)"
            />
            <button className="run-button" type="submit" disabled={!textInput.trim()}>
              <Send size={13} />
            </button>
          </form>
        </div>

        <div className="studio-card">
          <div className="card-head">
            <h3>Live Transcript ({transcript.length})</h3>
          </div>
          {transcript.length === 0 ? (
            <p className="muted-copy">No voice turns yet. Start speaking or send a text fallback message.</p>
          ) : (
            <div className="plan-steps">
              {transcript.map((line) => (
                <div key={line.id} className="plan-step">
                  <span className="agent-chip">{line.role === "user" ? "you" : "aether"}</span>
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <p style={{ color: "var(--text)", fontSize: 13 }}>{line.text}</p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
