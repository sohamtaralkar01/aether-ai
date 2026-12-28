"use client";

import { useEffect, useState } from "react";
import { motion } from "framer-motion";

export const DASH_EXPO_OUT = [0.16, 1, 0.3, 1] as const;

export function AnimatedCounter({ value }: { value: number }) {
  const [display, setDisplay] = useState(0);

  useEffect(() => {
    const target = Number.isFinite(value) ? Math.max(0, Math.round(value)) : 0;
    if (
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ) {
      setDisplay(target);
      return;
    }
    if (target === 0) {
      setDisplay(0);
      return;
    }
    let rafId = 0;
    const duration = 650;
    const started = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - started) / duration);
      // Expo-out easing for crisp count-up
      const eased = t === 1 ? 1 : 1 - Math.pow(2, -10 * t);
      setDisplay(Math.round(target * eased));
      if (t < 1) rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [value]);

  return <>{display.toLocaleString()}</>;
}

const STAGES = ["Plan", "Execute", "Validate", "Remember"] as const;

export function LivePipelineStrip({
  isRunning,
  activeStageIndex,
}: {
  isRunning: boolean;
  activeStageIndex: number;
}) {
  return (
    <div className="ae-dash-pipeline" role="status" aria-live="polite">
      <div className="ae-dash-pipeline-head">
        <span>Agent Pipeline</span>
        <small>{isRunning ? "Running live task" : "Idle"}</small>
      </div>
      <div className="ae-dash-pipeline-row">
        {STAGES.map((stage, idx) => {
          const isActive = isRunning && idx === activeStageIndex;
          const isDone = isRunning && idx < activeStageIndex;
          return (
            <div
              key={stage}
              className={`ae-dash-stage ${isActive ? "active" : ""} ${isDone ? "done" : ""}`}
            >
              <span className="ae-dash-stage-dot">
                {isActive && (
                  <motion.span
                    className="ae-dash-stage-pulse"
                    animate={{ scale: [1, 1.9, 1], opacity: [0.7, 0, 0.7] }}
                    transition={{ duration: 1.4, repeat: Infinity, ease: "easeInOut" }}
                  />
                )}
              </span>
              <span>{stage}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function DashboardSkeletonCards() {
  return (
    <div className="kpi-grid" aria-busy="true" aria-label="Loading dashboard metrics">
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="kpi-card ae-skeleton-card">
          <div className="ae-skel ae-skel-sm" />
          <div className="ae-skel ae-skel-lg" />
          <div className="ae-skel ae-skel-md" />
        </div>
      ))}
    </div>
  );
}
