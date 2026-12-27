export type AgentNodeId =
  | "planner"
  | "supervisor"
  | "executor"
  | "analyzer"
  | "critic"
  | "writer";

export type AgentNodeStatus = "idle" | "running" | "done" | "error";

export type AgentNodeDef = {
  id: AgentNodeId;
  label: string;
  role: string;
  angle: number;
};

// Matches the exact agent_name values emitted by apps/api/app/agents/graph.py.
export const CANONICAL_AGENTS: AgentNodeDef[] = [
  { id: "planner", label: "Planner", role: "Task decomposition", angle: 0 },
  { id: "supervisor", label: "Supervisor", role: "Orchestration & budget", angle: Math.PI / 3 },
  { id: "executor", label: "Executor", role: "Tool execution", angle: (2 * Math.PI) / 3 },
  { id: "analyzer", label: "Analyzer", role: "Evidence analysis", angle: Math.PI },
  { id: "critic", label: "Critic", role: "Quality review", angle: (4 * Math.PI) / 3 },
  { id: "writer", label: "Writer", role: "Final synthesis", angle: (5 * Math.PI) / 3 },
];

export type RawAgentEvent = {
  seq: number;
  agent_name: string;
  event_type: string;
  summary: string;
  duration_ms?: number | null;
  payload_json?: string | null;
  created_at?: string;
};

export type AgentNodeState = {
  id: AgentNodeId;
  label: string;
  role: string;
  angle: number;
  status: AgentNodeStatus;
  input: string | null;
  output: string | null;
  tools: string[];
  durationMs: number | null;
  costUsd: number | null;
  eventType: string | null;
  lastSeq: number | null;
  model: string | null;
  eventCount: number;
};

export function createInitialAgentNodes(): AgentNodeState[] {
  return CANONICAL_AGENTS.map((a) => ({
    ...a,
    status: "idle",
    input: null,
    output: null,
    tools: [],
    durationMs: null,
    costUsd: null,
    eventType: null,
    lastSeq: null,
    model: null,
    eventCount: 0,
  }));
}

export function resolveAgentNodeId(rawName: string): AgentNodeId {
  const n = rawName.toLowerCase();
  if (n.includes("plan")) return "planner";
  if (n.includes("supervis") || n.includes("budget")) return "supervisor";
  if (n.includes("exec") || n.includes("tool") || n.includes("research") || n.includes("rag") || n.includes("cod")) {
    return "executor";
  }
  if (n.includes("analy")) return "analyzer";
  if (n.includes("critic") || n.includes("review")) return "critic";
  if (n.includes("writ") || n.includes("synth") || n.includes("final")) return "writer";
  return "supervisor";
}

function parsePayload(payloadJson?: string | null): Record<string, unknown> | null {
  if (!payloadJson) return null;
  try {
    const parsed = JSON.parse(payloadJson);
    return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

export function applyAgentEvent(
  nodes: AgentNodeState[],
  ev: RawAgentEvent,
  taskGoal?: string | null,
  taskModel?: string | null,
  isStreamActive = false
): AgentNodeState[] {
  const targetId = resolveAgentNodeId(ev.agent_name);
  const payload = parsePayload(ev.payload_json);

  const tools: string[] = [];
  if (payload) {
    if (typeof payload.tool === "string") tools.push(payload.tool);
    if (Array.isArray(payload.tools)) {
      for (const t of payload.tools) {
        if (typeof t === "string") tools.push(t);
      }
    }
    if (typeof payload.tool_name === "string") tools.push(payload.tool_name);
  }

  const inputFromPayload =
    payload && typeof payload.input === "string"
      ? payload.input
      : payload && typeof payload.query === "string"
        ? payload.query
        : null;

  const outputFromPayload =
    payload && typeof payload.output === "string"
      ? payload.output
      : payload && typeof payload.result === "string"
        ? payload.result
        : payload && typeof payload.answer === "string"
          ? payload.answer
          : null;

  const costFromPayload =
    payload && typeof payload.cost_usd === "number" ? payload.cost_usd : null;

  const isError = ev.event_type === "error" || ev.event_type === "budget";

  return nodes.map((node) => {
    if (node.id === targetId) {
      const mergedTools = Array.from(new Set([...node.tools, ...tools]));
      return {
        ...node,
        status: isError ? "error" : isStreamActive ? "running" : "done",
        input: inputFromPayload || node.input || taskGoal || null,
        output: outputFromPayload || ev.summary || node.output,
        tools: mergedTools,
        durationMs: typeof ev.duration_ms === "number" ? ev.duration_ms : node.durationMs,
        costUsd: costFromPayload ?? node.costUsd,
        eventType: ev.event_type,
        lastSeq: ev.seq,
        model: taskModel || node.model,
        eventCount: node.eventCount + 1,
      };
    }
    // When a new agent starts executing during a live stream, transition previous running node to done.
    if (isStreamActive && node.status === "running") {
      return { ...node, status: "done" };
    }
    return node;
  });
}

export function finalizeAgentNodes(nodes: AgentNodeState[], taskStatus: string): AgentNodeState[] {
  const failed = taskStatus === "failed" || taskStatus === "budget_exceeded" || taskStatus === "cancelled";
  return nodes.map((node) => {
    if (node.status === "running") {
      return { ...node, status: failed ? "error" : "done" };
    }
    return node;
  });
}
