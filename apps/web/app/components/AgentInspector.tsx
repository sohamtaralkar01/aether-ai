"use client";

import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import type { AgentNodeState } from "./agentTypes";

function formatDuration(ms: number | null): string {
  if (ms === null || Number.isNaN(ms)) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export default function AgentInspector({
  node,
  onClose,
}: {
  node: AgentNodeState;
  onClose: () => void;
}) {
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeRef.current?.focus();
  }, [node.id]);

  const statusColor =
    node.status === "running"
      ? "#4DE1FF"
      : node.status === "done"
        ? "#8B6CFF"
        : node.status === "error"
          ? "#ff6b7a"
          : "#8c96b8";

  return (
    <div
      className="aether-agent-inspector"
      role="dialog"
      aria-modal="false"
      aria-label={`${node.label} agent inspector`}
    >
      <div className="aether-inspector-head">
        <div>
          <h3>{node.label}</h3>
          <small>
            {node.role} · <span style={{ color: statusColor }}>{node.status.toUpperCase()}</span>
          </small>
        </div>
        <button
          ref={closeRef}
          type="button"
          className="aether-slim-toggle"
          onClick={onClose}
          aria-label="Close inspector"
        >
          <X size={15} />
        </button>
      </div>

      <dl className="aether-inspector-grid">
        <div>
          <dt>Input</dt>
          <dd>{node.input || "No real input recorded yet."}</dd>
        </div>
        <div>
          <dt>Output</dt>
          <dd>{node.output || "Waiting for a real event from this agent."}</dd>
        </div>
        <div>
          <dt>Tools</dt>
          <dd>{node.tools.length > 0 ? node.tools.join(", ") : "None recorded"}</dd>
        </div>
        <div className="aether-inspector-row">
          <div>
            <dt>Time</dt>
            <dd>{formatDuration(node.durationMs)}</dd>
          </div>
          <div>
            <dt>Cost</dt>
            <dd>
              {node.costUsd !== null ? `$${node.costUsd.toFixed(6)}` : "Not reported"}
            </dd>
          </div>
          <div>
            <dt>Events</dt>
            <dd>{node.eventCount}</dd>
          </div>
        </div>
        {node.model && (
          <div>
            <dt>Model</dt>
            <dd>{node.model}</dd>
          </div>
        )}
      </dl>
    </div>
  );
}
