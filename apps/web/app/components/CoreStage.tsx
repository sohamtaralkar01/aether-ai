"use client";

import { Component, type ReactNode, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import type { CoreState } from "./AetherStageShell";
import type { AgentNodeState } from "./agentTypes";
import Core2D from "./Core2D";

const LazyCore3D = dynamic(() => import("./Core3D"), {
  ssr: false,
  loading: () => (
    <div className="aether-core-loading" role="status" aria-live="polite">
      Loading 3D Core…
    </div>
  ),
});

class CoreErrorBoundary extends Component<
  { fallback: ReactNode; onError: () => void; children: ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch() {
    this.props.onError();
  }

  render() {
    if (this.state.hasError) return this.props.fallback;
    return this.props.children;
  }
}

function detectWebGL(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    const gl =
      canvas.getContext("webgl2", { failIfMajorPerformanceCaveat: false }) ||
      canvas.getContext("webgl", { failIfMajorPerformanceCaveat: false }) ||
      canvas.getContext("experimental-webgl");
    return Boolean(gl);
  } catch {
    return false;
  }
}

export default function CoreStage({
  coreState,
  audioLevel,
  onFpsSample,
  onModeChange,
  agents = [],
  selectedAgentId,
  onSelectAgent,
  force2D = false,
}: {
  coreState: CoreState;
  audioLevel: number;
  onFpsSample?: (fps: number) => void;
  onModeChange?: (mode: "3d" | "2d-fallback" | "3d-reduced") => void;
  agents?: AgentNodeState[];
  selectedAgentId?: string | null;
  onSelectAgent?: (id: string) => void;
  force2D?: boolean;
}) {
  const [webglOk, setWebglOk] = useState<boolean | null>(null);
  const [fallbackReason, setFallbackReason] = useState<string | null>(null);
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    const ok = detectWebGL();
    setWebglOk(ok);
    if (!ok) setFallbackReason("WebGL unavailable — using 2D Core");

    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReducedMotion(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    if (!onModeChange || webglOk === null) return;
    if (force2D || !webglOk || fallbackReason) onModeChange("2d-fallback");
    else if (reducedMotion) onModeChange("3d-reduced");
    else onModeChange("3d");
  }, [force2D, webglOk, fallbackReason, reducedMotion, onModeChange]);

  // Render 2D Core immediately while checking WebGL or when manually switched.
  if (webglOk === null) {
    return (
      <Core2D
        coreState={coreState}
        audioLevel={audioLevel}
        reducedMotion={reducedMotion}
        agents={agents}
        selectedAgentId={selectedAgentId}
        onSelectAgent={onSelectAgent}
      />
    );
  }

  if (force2D || !webglOk || fallbackReason) {
    return (
      <Core2D
        coreState={coreState}
        audioLevel={audioLevel}
        reducedMotion={reducedMotion}
        reason={force2D ? "2D mode enabled" : fallbackReason || "2D Core fallback"}
        agents={agents}
        selectedAgentId={selectedAgentId}
        onSelectAgent={onSelectAgent}
      />
    );
  }

  const fallback = (
    <Core2D
      coreState={coreState}
      audioLevel={audioLevel}
      reducedMotion={reducedMotion}
      reason="3D failed to load — using 2D Core"
      agents={agents}
      selectedAgentId={selectedAgentId}
      onSelectAgent={onSelectAgent}
    />
  );

  return (
    <CoreErrorBoundary
      fallback={fallback}
      onError={() => setFallbackReason("3D failed to load — using 2D Core")}
    >
      <LazyCore3D
        coreState={coreState}
        audioLevel={audioLevel}
        reducedMotion={reducedMotion}
        onContextLost={() => setFallbackReason("WebGL context lost — using 2D Core")}
        onFpsSample={onFpsSample}
        agents={agents}
        selectedAgentId={selectedAgentId}
        onSelectAgent={onSelectAgent}
      />
    </CoreErrorBoundary>
  );
}
