"use client";

import { FormEvent, useState } from "react";
import {
  Activity,
  Bot,
  Cpu,
  Database,
  Mic,
  PanelRightClose,
  PanelRightOpen,
  Send,
  Sparkles,
} from "lucide-react";

import Core2D from "./Core2D";

export type CoreState = "idle" | "listening" | "thinking" | "speaking";

export type StageCitation = {
  id: string;
  label: string;
  source: string;
  snippet: string;
};

export type StageTranscriptItem = {
  id: string;
  role: "user" | "assistant";
  text: string;
};

export default function AetherStageShell({
  activeNav,
  onNav,
  coreState,
  audioLevel,
  models,
  selectedModel,
  onSelectModel,
  transcript,
  citations,
  onSendText,
  onToggleMic,
  micActive,
  statusLabel,
  headerActions,
  children,
}: {
  activeNav: "talk" | "agents" | "knowledge" | "models" | "activity";
  onNav: (id: "talk" | "agents" | "knowledge" | "models" | "activity") => void;
  coreState: CoreState;
  audioLevel: number;
  models: { id: string; name: string }[];
  selectedModel: string;
  onSelectModel: (id: string) => void;
  transcript: StageTranscriptItem[];
  citations: StageCitation[];
  onSendText: (text: string) => void;
  onToggleMic: () => void;
  micActive: boolean;
  statusLabel?: string;
  headerActions?: React.ReactNode;
  children?: React.ReactNode;
}) {
  const [rightOpen, setRightOpen] = useState(true);
  const [command, setCommand] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const text = command.trim();
    if (!text) return;
    setCommand("");
    onSendText(text);
  }

  return (
    <div className="aether-stage-root">
      {/* Left slim navigation */}
      <nav className="aether-slim-nav" aria-label="Aether primary navigation">
        <div className="aether-slim-logo" title="Aether AI">
          <Sparkles size={18} />
        </div>
        {(
          [
            { id: "talk", label: "Talk", icon: Mic },
            { id: "agents", label: "Agents", icon: Bot },
            { id: "knowledge", label: "Knowledge", icon: Database },
            { id: "models", label: "Models", icon: Cpu },
            { id: "activity", label: "Activity", icon: Activity },
          ] as const
        ).map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            className={`aether-slim-btn ${activeNav === id ? "active" : ""}`}
            onClick={() => onNav(id)}
            aria-label={label}
            title={label}
          >
            <Icon size={18} />
            <span>{label}</span>
          </button>
        ))}
      </nav>

      {/* Centre stage + Bottom command bar */}
      <div className="aether-stage-main">
        <header className="aether-stage-header">
          <div className="aether-stage-title">
            <h1>Aether AI</h1>
            <small>{statusLabel || `State: ${coreState}`}</small>
          </div>
          <div className="aether-header-actions">
            {headerActions}
            <button
              type="button"
              className="aether-slim-toggle"
              onClick={() => setRightOpen((o) => !o)}
              aria-label={rightOpen ? "Collapse transcript panel" : "Expand transcript panel"}
              aria-expanded={rightOpen}
              title={rightOpen ? "Collapse panel" : "Expand panel"}
            >
              {rightOpen ? <PanelRightClose size={18} /> : <PanelRightOpen size={18} />}
            </button>
          </div>
        </header>

        <div className="aether-stage-center">
          {children ? children : <Core2D coreState={coreState} audioLevel={audioLevel} />}
        </div>

        {/* Bottom command bar */}
        <form className="aether-command-bar" onSubmit={handleSubmit}>
          <button
            type="button"
            className={`aether-mic-btn ${micActive ? "listening" : ""}`}
            onClick={onToggleMic}
            aria-label={micActive ? "Stop microphone" : "Start microphone"}
            title={micActive ? "Stop microphone" : "Start microphone"}
          >
            <Mic size={17} />
          </button>

          <input
            type="text"
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            placeholder="बोलें या लिखें… Ask in Hindi, English, or Hinglish"
            aria-label="Command input"
          />

          <select
            value={selectedModel}
            onChange={(e) => onSelectModel(e.target.value)}
            aria-label="Select model"
          >
            {models.length === 0 && <option value="">Default</option>}
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>

          <button type="submit" className="aether-send-btn" disabled={!command.trim()} aria-label="Send">
            <Send size={15} />
          </button>
        </form>
      </div>

      {/* Right collapsible transcript & citations panel */}
      {rightOpen && (
        <aside className="aether-right-panel" aria-label="Transcript and citations">
          <div className="aether-panel-section">
            <h2>Transcript</h2>
            {transcript.length === 0 ? (
              <p className="aether-empty">No conversation turns yet.</p>
            ) : (
              <div className="aether-transcript-list">
                {transcript.map((item) => (
                  <div key={item.id} className={`aether-turn ${item.role}`}>
                    <small>{item.role === "user" ? "You" : "Aether"}</small>
                    <p>{item.text}</p>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="aether-panel-section">
            <h2>Citations ({citations.length})</h2>
            {citations.length === 0 ? (
              <p className="aether-empty">Sources appear here when RAG or Research retrieves evidence.</p>
            ) : (
              <div className="aether-transcript-list">
                {citations.map((c) => (
                  <div key={c.id} className="aether-citation">
                    <strong>{c.label}</strong>
                    <small>{c.source}</small>
                    <p>{c.snippet}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>
      )}
    </div>
  );
}
