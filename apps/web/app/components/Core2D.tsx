"use client";

import type { CoreState } from "./AetherStageShell";
import type { AgentNodeState } from "./agentTypes";

export function getCoreColor(state: CoreState): string {
  // Saffron #FFA63D is strictly reserved for when the user is speaking (listening state).
  if (state === "listening") return "#FFA63D";
  if (state === "thinking") return "#8B6CFF";
  return "#4DE1FF";
}

export default function Core2D({
  coreState,
  audioLevel,
  reducedMotion = false,
  reason,
  agents = [],
  selectedAgentId,
  onSelectAgent,
}: {
  coreState: CoreState;
  audioLevel: number;
  reducedMotion?: boolean;
  reason?: string;
  agents?: AgentNodeState[];
  selectedAgentId?: string | null;
  onSelectAgent?: (id: string) => void;
}) {
  const coreColor = getCoreColor(coreState);
  const clamped = Math.min(Math.max(audioLevel, 0), 1);
  const coreScale = reducedMotion ? 1 : 1 + clamped * 0.16;

  return (
    <div className="aether-core-2d-wrap" role="status" aria-live="polite">
      <div
        className="aether-core-2d"
        style={{
          transform: `scale(${coreScale.toFixed(3)})`,
          transition: reducedMotion ? "none" : undefined,
          boxShadow: `0 0 ${coreState === "idle" ? 28 : 56}px ${coreColor}55, inset 0 0 28px ${coreColor}44`,
          borderColor: coreColor,
        }}
      >
        <div
          className="aether-core-2d-inner"
          style={{
            background: `radial-gradient(circle at 35% 35%, ${coreColor}cc, #181440 72%)`,
          }}
        />
      </div>
      <div className="aether-core-caption">
        <strong style={{ color: coreColor }}>{coreState.toUpperCase()}</strong>
        <span>हिंदी · English · Hinglish</span>
        {reason && <span style={{ fontSize: 11, opacity: 0.72 }}>{reason}</span>}
      </div>

      {agents.length > 0 && onSelectAgent && (
        <div className="aether-2d-agent-row" role="group" aria-label="Agent nodes">
          {agents.map((node) => {
            const selected = selectedAgentId === node.id;
            return (
              <button
                key={node.id}
                type="button"
                className={`aether-node-label ${selected ? "selected" : ""} ${node.status}`}
                aria-pressed={selected}
                aria-label={`${node.label} agent, status ${node.status}`}
                onClick={() => onSelectAgent(node.id)}
              >
                {node.label}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
