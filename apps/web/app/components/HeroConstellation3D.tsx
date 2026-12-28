"use client";

import { Component, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import * as THREE from "three";

const ORBIT_COUNT = 6;
const ORBIT_RADIUS = 1.95;

function SleekOrbScene({ reducedMotion }: { reducedMotion: boolean }) {
  const groupRef = useRef<THREE.Group>(null);
  const ring1Ref = useRef<THREE.Mesh>(null);
  const ring2Ref = useRef<THREE.Mesh>(null);
  const beadRefs = useRef<(THREE.Mesh | null)[]>([]);

  const beads = useMemo(
    () =>
      Array.from({ length: ORBIT_COUNT }, (_, i) => {
        const angle = (i / ORBIT_COUNT) * Math.PI * 2;
        return {
          x: Math.cos(angle) * ORBIT_RADIUS,
          z: Math.sin(angle) * ORBIT_RADIUS,
        };
      }),
    []
  );

  useFrame((state, delta) => {
    if (reducedMotion) return;
    const t = state.clock.getElapsedTime();
    const dt = Math.min(delta, 0.1);
    if (groupRef.current) {
      groupRef.current.rotation.y += dt * 0.12;
      groupRef.current.rotation.x = 0.28 + Math.sin(t * 0.25) * 0.06;
    }
    if (ring1Ref.current) ring1Ref.current.rotation.z += dt * 0.07;
    if (ring2Ref.current) ring2Ref.current.rotation.z -= dt * 0.05;

    const active = Math.floor(t * 0.8) % ORBIT_COUNT;
    for (let i = 0; i < ORBIT_COUNT; i++) {
      const m = beadRefs.current[i];
      if (!m) continue;
      const target = i === active ? 1.55 : 0.85;
      m.scale.setScalar(THREE.MathUtils.lerp(m.scale.x, target, Math.min(1, dt * 4)));
    }
  });

  return (
    <group ref={groupRef}>
      {/* Sleek obsidian/chrome core sphere */}
      <mesh>
        <sphereGeometry args={[0.92, 64, 64]} />
        <meshStandardMaterial
          color="#0a0a0c"
          roughness={0.18}
          metalness={0.92}
        />
      </mesh>

      {/* Whisper-thin primary orbital ring */}
      <mesh ref={ring1Ref} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[ORBIT_RADIUS, 0.008, 12, 128]} />
        <meshBasicMaterial color="#ffffff" transparent opacity={0.28} />
      </mesh>

      {/* Tilted secondary hairline ring */}
      <mesh ref={ring2Ref} rotation={[Math.PI / 2.6, 0.4, 0]}>
        <torusGeometry args={[1.48, 0.006, 12, 128]} />
        <meshBasicMaterial color="#a1a1aa" transparent opacity={0.18} />
      </mesh>

      {/* 6 polished platinum agent beads */}
      {beads.map((b, i) => (
        <mesh
          key={i}
          ref={(el) => {
            beadRefs.current[i] = el;
          }}
          position={[b.x, 0, b.z]}
        >
          <sphereGeometry args={[0.055, 16, 16]} />
          <meshBasicMaterial color={i % 2 === 0 ? "#ffffff" : "#d4d4d8"} />
        </mesh>
      ))}
    </group>
  );
}

class SilentBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

export default function HeroConstellation3D() {
  const [ready, setReady] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    if (window.innerWidth <= 760) return;
    try {
      const c = document.createElement("canvas");
      const gl = c.getContext("webgl2") || c.getContext("webgl");
      if (!gl) return;
    } catch {
      return;
    }
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReducedMotion(mq.matches);
    update();
    mq.addEventListener("change", update);
    setReady(true);
    return () => mq.removeEventListener("change", update);
  }, []);

  if (!ready) return null;

  return (
    <SilentBoundary>
      <div className="ae-hero-3d" aria-hidden="true">
        <Canvas
          camera={{ position: [0, 0.6, 5.1], fov: 38 }}
          dpr={[1, 1.75]}
          frameloop={reducedMotion ? "demand" : "always"}
          gl={{ alpha: true, antialias: true, powerPreference: "low-power" }}
        >
          <ambientLight intensity={0.25} />
          <directionalLight position={[4, 5, 4]} intensity={2.4} color="#ffffff" />
          <directionalLight position={[-4, -3, -2]} intensity={1.1} color="#a1a1aa" />
          <pointLight position={[0, 2, 3]} intensity={1.4} color="#ffffff" />
          <SleekOrbScene reducedMotion={reducedMotion} />
        </Canvas>
      </div>
    </SilentBoundary>
  );
}
