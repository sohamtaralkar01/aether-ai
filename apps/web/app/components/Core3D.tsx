"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Html, Line, MeshDistortMaterial, Sphere } from "@react-three/drei";
import * as THREE from "three";
import type { CoreState } from "./AetherStageShell";
import type { AgentNodeState } from "./agentTypes";
import { getCoreColor } from "./Core2D";

const STATE_PARAMS: Record<
  CoreState,
  {
    color: string;
    emissive: string;
    emissiveIntensity: number;
    distort: number;
    speed: number;
    baseScale: number;
    rotSpeed: number;
    haloOpacity: number;
    haloScale: number;
    ringOpacity: number;
  }
> = {
  idle: {
    color: "#181440",
    emissive: "#4DE1FF",
    emissiveIntensity: 0.42,
    distort: 0.14,
    speed: 1.0,
    baseScale: 1.0,
    rotSpeed: 0.18,
    haloOpacity: 0.12,
    haloScale: 1.24,
    ringOpacity: 0.22,
  },
  // Saffron #FFA63D is used ONLY when the user is speaking.
  listening: {
    color: "#3b2314",
    emissive: "#FFA63D",
    emissiveIntensity: 0.95,
    distort: 0.32,
    speed: 3.1,
    baseScale: 1.06,
    rotSpeed: 0.45,
    haloOpacity: 0.28,
    haloScale: 1.38,
    ringOpacity: 0.55,
  },
  thinking: {
    color: "#22184a",
    emissive: "#8B6CFF",
    emissiveIntensity: 0.82,
    distort: 0.26,
    speed: 2.3,
    baseScale: 0.98,
    rotSpeed: 0.72,
    haloOpacity: 0.22,
    haloScale: 1.3,
    ringOpacity: 0.46,
  },
  speaking: {
    color: "#112b45",
    emissive: "#4DE1FF",
    emissiveIntensity: 0.92,
    distort: 0.36,
    speed: 3.0,
    baseScale: 1.04,
    rotSpeed: 0.36,
    haloOpacity: 0.26,
    haloScale: 1.36,
    ringOpacity: 0.52,
  },
};

function getNodeColor(status: AgentNodeState["status"], selected: boolean): string {
  if (status === "running") return "#4DE1FF";
  if (status === "done") return "#8B6CFF";
  if (status === "error") return "#ff6b7a";
  return selected ? "#EAF2FF" : "#565e88";
}

function OrbitingAgentNodes({
  agents,
  selectedAgentId,
  onSelectAgent,
  reducedMotion,
}: {
  agents: AgentNodeState[];
  selectedAgentId?: string | null;
  onSelectAgent?: (id: string) => void;
  reducedMotion: boolean;
}) {
  const groupRef = useRef<THREE.Group>(null);
  const pulseRef = useRef(0);
  const radius = 2.35;

  useFrame((_, delta) => {
    if (reducedMotion) return;
    pulseRef.current += delta;
    if (groupRef.current) {
      // Gentle orbit ONLY when at least one agent is actively running.
      const anyRunning = agents.some((a) => a.status === "running");
      if (anyRunning) {
        groupRef.current.rotation.y += Math.min(delta, 0.1) * 0.12;
      }
    }
  });

  if (agents.length === 0) return null;

  return (
    <group ref={groupRef}>
      {agents.map((node) => {
        const x = Math.cos(node.angle) * radius;
        const z = Math.sin(node.angle) * radius * 0.7;
        const y = Math.sin(node.angle * 2) * 0.28;
        const selected = selectedAgentId === node.id;
        const nodeColor = getNodeColor(node.status, selected);
        const isRunning = node.status === "running";
        const showPath = node.status === "running" || node.status === "done" || node.status === "error";
        const nodeScale = isRunning ? 1.28 : selected ? 1.18 : 1.0;

        return (
          <group key={node.id}>
            {/* Real-event light path connecting the Core to this agent node */}
            {showPath && (
              <Line
                points={[
                  [0, 0, 0],
                  [x * 0.5, y * 0.65 + 0.18, z * 0.5],
                  [x, y, z],
                ]}
                color={nodeColor}
                lineWidth={isRunning ? 2.6 : 1.3}
                transparent
                opacity={isRunning ? 0.92 : node.status === "error" ? 0.7 : 0.42}
              />
            )}

            <mesh
              position={[x, y, z]}
              scale={nodeScale}
              onClick={(e) => {
                e.stopPropagation();
                onSelectAgent?.(node.id);
              }}
              onPointerOver={() => {
                document.body.style.cursor = "pointer";
              }}
              onPointerOut={() => {
                document.body.style.cursor = "auto";
              }}
            >
              <sphereGeometry args={[0.16, 24, 24]} />
              <meshStandardMaterial
                color={selected ? "#EAF2FF" : "#181440"}
                emissive={nodeColor}
                emissiveIntensity={isRunning ? 1.5 : node.status === "done" ? 0.75 : selected ? 0.9 : 0.28}
                roughness={0.28}
                metalness={0.55}
              />
            </mesh>

            {/* Selection ring */}
            {(selected || isRunning) && (
              <mesh position={[x, y, z]} rotation={[Math.PI / 2, 0, 0]}>
                <ringGeometry args={[0.23, 0.26, 32]} />
                <meshBasicMaterial
                  color={nodeColor}
                  side={THREE.DoubleSide}
                  transparent
                  opacity={isRunning ? 0.85 : 0.65}
                />
              </mesh>
            )}

            <Html
              position={[x, y - 0.34, z]}
              center
              distanceFactor={7.2}
              style={{ pointerEvents: "auto" }}
            >
              <button
                type="button"
                className={`aether-node-label ${selected ? "selected" : ""} ${node.status}`}
                aria-pressed={selected}
                aria-label={`${node.label} agent, status ${node.status}`}
                onClick={() => onSelectAgent?.(node.id)}
              >
                {node.label}
              </button>
            </Html>
          </group>
        );
      })}
    </group>
  );
}

function EnergySphere({
  coreState,
  audioLevel,
  reducedMotion,
  onFpsSample,
}: {
  coreState: CoreState;
  audioLevel: number;
  reducedMotion: boolean;
  onFpsSample?: (fps: number) => void;
}) {
  const coreRef = useRef<THREE.Mesh>(null);
  const haloRef = useRef<THREE.Mesh>(null);
  const ringRef = useRef<THREE.Mesh>(null);
  const innerRef = useRef<THREE.Mesh>(null);
  const matRef = useRef<{
    color: THREE.Color;
    emissive: THREE.Color;
    emissiveIntensity: number;
    distort: number;
    speed: number;
  } | null>(null);

  const targetColor = useMemo(() => new THREE.Color(), []);
  const targetEmissive = useMemo(() => new THREE.Color(), []);
  const fpsAccum = useRef({ frames: 0, elapsed: 0 });
  const levelSmooth = useRef(0);

  const p = STATE_PARAMS[coreState];
  const colorHex = getCoreColor(coreState);

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.1);
    const clampedLevel = Math.min(Math.max(audioLevel, 0), 1);
    levelSmooth.current = THREE.MathUtils.lerp(levelSmooth.current, clampedLevel, Math.min(1, dt * 10));

    // Report real frame rate every ~0.5s when animation loop is running.
    if (onFpsSample && !reducedMotion) {
      fpsAccum.current.frames += 1;
      fpsAccum.current.elapsed += delta;
      if (fpsAccum.current.elapsed >= 0.5) {
        const fps = Math.round(fpsAccum.current.frames / fpsAccum.current.elapsed);
        onFpsSample(fps);
        fpsAccum.current.frames = 0;
        fpsAccum.current.elapsed = 0;
      }
    }

    targetColor.set(p.color);
    targetEmissive.set(p.emissive);

    const t = state.clock.getElapsedTime();
    const audioBoost =
      coreState === "listening" || coreState === "speaking" ? levelSmooth.current : levelSmooth.current * 0.25;
    const breath = reducedMotion ? 0 : Math.sin(t * (coreState === "idle" ? 1.4 : 2.6)) * 0.025;
    const targetScale = p.baseScale + audioBoost * 0.24 + breath;

    if (coreRef.current) {
      const s = THREE.MathUtils.lerp(coreRef.current.scale.x, targetScale, Math.min(1, dt * 8));
      coreRef.current.scale.setScalar(s);
      if (!reducedMotion) {
        coreRef.current.rotation.y += dt * p.rotSpeed;
        coreRef.current.rotation.x = Math.sin(t * 0.35) * 0.14;
      }
    }

    if (innerRef.current) {
      const innerScale = 0.52 + audioBoost * 0.18 + (reducedMotion ? 0 : Math.sin(t * 3.1) * 0.02);
      innerRef.current.scale.setScalar(THREE.MathUtils.lerp(innerRef.current.scale.x, innerScale, Math.min(1, dt * 8)));
    }

    if (haloRef.current) {
      const hs = p.haloScale + audioBoost * 0.32 + (reducedMotion ? 0 : Math.sin(t * 1.2) * 0.03);
      haloRef.current.scale.setScalar(THREE.MathUtils.lerp(haloRef.current.scale.x, hs, Math.min(1, dt * 6)));
    }

    if (ringRef.current && !reducedMotion) {
      ringRef.current.rotation.z += dt * (coreState === "thinking" ? 0.9 : 0.22);
      ringRef.current.rotation.x = Math.PI / 2 + Math.sin(t * 0.5) * 0.25;
    }

    if (matRef.current) {
      matRef.current.color.lerp(targetColor, Math.min(1, dt * 6));
      matRef.current.emissive.lerp(targetEmissive, Math.min(1, dt * 6));
      matRef.current.emissiveIntensity = THREE.MathUtils.lerp(
        matRef.current.emissiveIntensity,
        p.emissiveIntensity + audioBoost * 0.75,
        Math.min(1, dt * 8)
      );
      matRef.current.distort = THREE.MathUtils.lerp(
        matRef.current.distort,
        reducedMotion ? 0.04 : p.distort + audioBoost * 0.28,
        Math.min(1, dt * 8)
      );
      matRef.current.speed = reducedMotion ? 0 : p.speed + audioBoost * 2.2;
    }
  });

  return (
    <group>
      {/* Inner luminous core */}
      <mesh ref={innerRef} scale={0.52}>
        <sphereGeometry args={[1, 32, 32]} />
        <meshBasicMaterial color={colorHex} transparent opacity={0.38} />
      </mesh>

      {/* Main energy sphere */}
      <Sphere ref={coreRef} args={[1, reducedMotion ? 32 : 64, reducedMotion ? 32 : 64]}>
        <MeshDistortMaterial
          ref={matRef as never}
          color={p.color}
          emissive={p.emissive}
          emissiveIntensity={p.emissiveIntensity}
          roughness={0.22}
          metalness={0.62}
          distort={reducedMotion ? 0.04 : p.distort}
          speed={reducedMotion ? 0 : p.speed}
        />
      </Sphere>

      {/* Subtle energy halo */}
      <mesh ref={haloRef} scale={p.haloScale}>
        <sphereGeometry args={[1, 32, 32]} />
        <meshBasicMaterial
          color={colorHex}
          transparent
          opacity={p.haloOpacity}
          side={THREE.BackSide}
          depthWrite={false}
          blending={THREE.AdditiveBlending}
        />
      </mesh>

      {/* Single equatorial pulse ring */}
      <mesh ref={ringRef} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[1.48, 0.012, 12, 96]} />
        <meshBasicMaterial color={colorHex} transparent opacity={p.ringOpacity} />
      </mesh>
    </group>
  );
}

export default function Core3D({
  coreState,
  audioLevel,
  reducedMotion,
  onContextLost,
  onFpsSample,
  agents = [],
  selectedAgentId,
  onSelectAgent,
}: {
  coreState: CoreState;
  audioLevel: number;
  reducedMotion: boolean;
  onContextLost: () => void;
  onFpsSample?: (fps: number) => void;
  agents?: AgentNodeState[];
  selectedAgentId?: string | null;
  onSelectAgent?: (id: string) => void;
}) {
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  if (!mounted) return null;

  return (
    <div
      className="aether-core-3d-wrap"
      role="status"
      aria-live="polite"
      aria-label={`Aether Core is ${coreState}`}
    >
      <div className="aether-core-3d-canvas aether-core-3d-with-orbit">
        <Canvas
          camera={{ position: [0, 0.9, 6.2], fov: 42 }}
          dpr={[1, 2]}
          frameloop={reducedMotion ? "demand" : "always"}
          gl={{
            antialias: true,
            alpha: true,
            powerPreference: "high-performance",
          }}
          onCreated={({ gl }) => {
            const canvas = gl.domElement;
            const handleLost = (e: Event) => {
              e.preventDefault();
              onContextLost();
            };
            canvas.addEventListener("webglcontextlost", handleLost, false);
          }}
        >
          <ambientLight intensity={0.45} color="#EAF2FF" />
          <pointLight position={[3, 3, 4]} intensity={1.8} color="#EAF2FF" />
          <pointLight
            position={[-3, -2, -2]}
            intensity={1.3}
            color={coreState === "listening" ? "#FFA63D" : coreState === "thinking" ? "#8B6CFF" : "#4DE1FF"}
          />
          <EnergySphere
            coreState={coreState}
            audioLevel={audioLevel}
            reducedMotion={reducedMotion}
            onFpsSample={onFpsSample}
          />
          <OrbitingAgentNodes
            agents={agents}
            selectedAgentId={selectedAgentId}
            onSelectAgent={onSelectAgent}
            reducedMotion={reducedMotion}
          />
        </Canvas>
      </div>
      <div className="aether-core-caption">
        <strong style={{ color: getCoreColor(coreState) }}>{coreState.toUpperCase()}</strong>
        <span>हिंदी · English · Hinglish</span>
      </div>
    </div>
  );
}
