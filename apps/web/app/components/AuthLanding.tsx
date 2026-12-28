"use client";

import dynamic from "next/dynamic";
import { FormEvent, useEffect, useRef, useState } from "react";
import {
  MotionConfig,
  MotionValue,
  motion,
  useScroll,
  useTransform,
} from "framer-motion";
import {
  ArrowUpRight,
  BrainCircuit,
  Lock,
} from "lucide-react";

const HeroConstellation3D = dynamic(() => import("./HeroConstellation3D"), {
  ssr: false,
});

const EXPO_OUT = [0.16, 1, 0.3, 1] as const;

// All 5 sections always visible in top navigation
const NAV_ITEMS = [
  { id: "overview", label: "Overview" },
  { id: "features", label: "Main Features" },
  { id: "how-it-works", label: "How It Works" },
  { id: "tech", label: "Tech Stack" },
  { id: "about", label: "About" },
];

const FEATURES = [
  {
    num: "01",
    id: "voice",
    tag: "Live-tested",
    title: "Gemini Live Voice",
    body: "Real-time speech powered by models/gemini-3.8-live with Push-to-Talk, Hands-Free, barge-in, and typed realtimeInput.audio streaming.",
    highlightAgents: ["Planner", "Supervisor"],
    sampleReply: "Voice session ready — streaming 16 kHz PCM16 audio with barge-in enabled.",
    citation: "WS /api/v1/voice/live",
  },
  {
    num: "02",
    id: "agents",
    tag: "LangGraph",
    title: "6-Agent Studio",
    body: "Planner, Supervisor, Executor, Analyzer, Critic, and Writer orchestrated with real-time SSE event streaming, execution budgets, cancel, retry, and approval steps.",
    highlightAgents: ["Planner", "Supervisor", "Executor", "Analyzer", "Critic", "Writer"],
    sampleReply: "Plan created. Streaming live agent events with explicit iteration budget checks.",
    citation: "SSE /tasks/{id}/stream",
  },
  {
    num: "03",
    id: "rag",
    tag: "Hybrid RAG",
    title: "Knowledge Base & Citations",
    body: "Upload PDF, TXT, Markdown, DOCX, CSV, code, or web URLs. Retrieve via FAISS + BM25 + RRF fusion with inline source citations.",
    highlightAgents: ["Executor", "Analyzer", "Writer"],
    sampleReply: "Top passage matched via FAISS + BM25 RRF fusion across indexed document chunks.",
    citation: "[S1] hybrid_search",
  },
  {
    num: "04",
    id: "stage",
    tag: "/stage",
    title: "3D Core Stage",
    body: "Lazy-loaded React Three Fiber + drei Core reacting to real voice states and orbiting agent nodes, with a manual 2D toggle, keyboard inspector, and reduced-motion mode.",
    highlightAgents: ["Supervisor", "Executor", "Critic"],
    sampleReply: "3D Core active with orbiting agent nodes, keyboard inspector, and 2D fallback.",
    citation: "Route /stage",
  },
  {
    num: "05",
    id: "byok",
    tag: "BYOK + Trial",
    title: "Model Hub & Security",
    body: "Fernet-encrypted per-user API keys for Chat, Agents, and Research (no silent fallback to server keys), plus a 50/day gemini-3.5-flash chat free trial.",
    highlightAgents: ["Supervisor", "Critic"],
    sampleReply: "Using your encrypted Model Hub key (or daily gemini-3.5-flash chat trial quota).",
    citation: "BYOK Fernet",
  },
];

const AGENTS = [
  { name: "Planner", role: "Task decomposition" },
  { name: "Supervisor", role: "Orchestration & budget" },
  { name: "Executor", role: "Tool execution" },
  { name: "Analyzer", role: "Evidence analysis" },
  { name: "Critic", role: "Quality review" },
  { name: "Writer", role: "Final synthesis" },
];

const PIPELINE_STEPS = [
  {
    num: "01",
    title: "Plan",
    body: "Break your goal into structured subtasks with explicit iteration and time budgets.",
  },
  {
    num: "02",
    title: "Execute",
    body: "Stream real agent steps, tool runs, and source collection over SSE to the UI and 3D Core.",
  },
  {
    num: "03",
    title: "Validate",
    body: "Analyzer and Critic check claims against retrieved evidence and flag unsupported statements.",
  },
  {
    num: "04",
    title: "Remember",
    body: "Persist conversations, project memory notes, knowledge graph entities, and token analytics.",
  },
];

const TECH_STACK = [
  { idx: "01", category: "Frontend", title: "Next.js 15 & React 19", detail: "TypeScript App Router, responsive layout, safe-area mobile support." },
  { idx: "02", category: "Motion & 3D", title: "Framer Motion & R3F", detail: "Scroll-linked choreography and lazy-loaded Three.js 3D Core with 2D fallback." },
  { idx: "03", category: "Backend", title: "FastAPI & LangGraph", detail: "Async Python API, JWT + rotating refresh sessions, 4-role RBAC, rate limiting." },
  { idx: "04", category: "Retrieval & Data", title: "FAISS, BM25 & PostgreSQL", detail: "Hybrid search, Ollama (qwen3.5:4b), Gemini, SQLite dev / Supabase PostgreSQL prod." },
];

const ABOUT_PILLARS = [
  {
    num: "01",
    title: "Grounded & Honest",
    body: "Every answer cites retrieved evidence when available and never fabricates sources or fake agent progress.",
  },
  {
    num: "02",
    title: "Privacy-First BYOK",
    body: "User API keys are encrypted at rest with Fernet and isolated per account. Chat, Agents, and Research never silently fall back to another user's key.",
  },
  {
    num: "03",
    title: "Local & Cloud Ready",
    body: "Runs lightweight on Apple Silicon with native Ollama locally, and deploys cleanly on Vercel, Render, and Supabase PostgreSQL.",
  },
];

function PipelineStep({
  step,
  index,
  progress,
}: {
  step: (typeof PIPELINE_STEPS)[number];
  index: number;
  progress: MotionValue<number>;
}) {
  const start = index * 0.22;
  const end = start + 0.22;
  const opacity = useTransform(progress, [start, end], [0.28, 1]);
  const y = useTransform(progress, [start, end], [16, 0]);
  const dotOpacity = useTransform(progress, [start, end], [0, 1]);

  return (
    <motion.article className="ae-pipeline-step" style={{ opacity, y }}>
      <div className="ae-pipeline-dot-wrap">
        <span className="ae-pipeline-dot" />
        <motion.span className="ae-pipeline-dot-glow" style={{ opacity: dotOpacity }} />
      </div>
      <span className="ae-mono-idx">{step.num}</span>
      <h3>{step.title}</h3>
      <p>{step.body}</p>
    </motion.article>
  );
}

function ScrollPipeline() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const { scrollYProgress } = useScroll({
    target: containerRef,
    offset: ["start 80%", "end 36%"],
  });
  const lineScale = useTransform(scrollYProgress, [0, 1], [0, 1]);

  return (
    <section id="how-it-works" ref={containerRef} className="ae-section ae-pipeline-section">
      <motion.div
        className="ae-section-head"
        initial={{ opacity: 0, y: 20 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, amount: 0.3 }}
        transition={{ duration: 0.7, ease: EXPO_OUT }}
      >
        <span className="ae-eyebrow">03 / How It Works</span>
        <h2>Plan. Execute. Validate. Remember.</h2>
      </motion.div>

      <div className="ae-pipeline-wrap">
        <div className="ae-pipeline-track ae-track-desktop" aria-hidden="true">
          <motion.div className="ae-pipeline-fill" style={{ scaleX: lineScale }} />
        </div>
        <div className="ae-pipeline-track-mobile" aria-hidden="true">
          <motion.div className="ae-pipeline-fill-mobile" style={{ scaleY: lineScale }} />
        </div>
        <div className="ae-pipeline-grid">
          {PIPELINE_STEPS.map((step, idx) => (
            <PipelineStep key={step.num} step={step} index={idx} progress={scrollYProgress} />
          ))}
        </div>
      </div>
    </section>
  );
}

export default function AuthLanding({
  authMode,
  setAuthMode,
  authName,
  setAuthName,
  authEmail,
  setAuthEmail,
  authPassword,
  setAuthPassword,
  authError,
  setAuthError,
  authBusy,
  onSubmit,
}: {
  authMode: "login" | "register";
  setAuthMode: (m: "login" | "register") => void;
  authName: string;
  setAuthName: (v: string) => void;
  authEmail: string;
  setAuthEmail: (v: string) => void;
  authPassword: string;
  setAuthPassword: (v: string) => void;
  authError: string;
  setAuthError: (v: string) => void;
  authBusy: boolean;
  onSubmit: (e: FormEvent) => void;
}) {
  const [activeNav, setActiveNav] = useState("overview");
  const [scrolled, setScrolled] = useState(false);
  const [activeFeatureIdx, setActiveFeatureIdx] = useState(0);
  const heroRef = useRef<HTMLElement | null>(null);

  const { scrollYProgress: pageProgress } = useScroll();
  const { scrollYProgress: heroScroll } = useScroll({
    target: heroRef,
    offset: ["start start", "end start"],
  });
  const heroY = useTransform(heroScroll, [0, 1], [0, -48]);
  const heroOpacity = useTransform(heroScroll, [0, 0.9], [1, 0.18]);

  useEffect(() => {
    const onScroll = () => {
      setScrolled(window.scrollY > 24);
      const y = window.scrollY + window.innerHeight * 0.35;
      for (let i = NAV_ITEMS.length - 1; i >= 0; i--) {
        const el = document.getElementById(NAV_ITEMS[i].id);
        if (el && el.offsetTop <= y) {
          setActiveNav(NAV_ITEMS[i].id);
          break;
        }
      }
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  function jumpTo(id: string) {
    setActiveNav(id);
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });
  }

  const activeFeature = FEATURES[activeFeatureIdx];

  return (
    <MotionConfig reducedMotion="user">
      <div className="ae-landing">
        {/* Razor-thin monochrome scroll progress bar */}
        <motion.div className="ae-top-progress" style={{ scaleX: pageProgress }} aria-hidden="true" />

        {/* Full-width minimal architectural header — ALL 5 sections always visible */}
        <header className={`ae-header ${scrolled ? "is-scrolled" : ""}`}>
          <div className="ae-header-inner">
            <button type="button" className="ae-header-brand" onClick={() => jumpTo("overview")}>
              <BrainCircuit size={16} />
              <span>Aether AI</span>
            </button>
            <nav className="ae-header-nav" aria-label="Primary sections">
              {NAV_ITEMS.map((item) => {
                const isActive = activeNav === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    className={`ae-header-link ${isActive ? "active" : ""}`}
                    onClick={() => jumpTo(item.id)}
                  >
                    <span>{item.label}</span>
                    {isActive && (
                      <motion.span
                        layoutId="ae-header-underline"
                        className="ae-header-underline"
                        transition={{ duration: 0.45, ease: EXPO_OUT }}
                      />
                    )}
                  </button>
                );
              })}
            </nav>
          </div>
        </header>

        {/* SECTION 1: OVERVIEW */}
        <section id="overview" ref={heroRef} className="ae-hero">
          <div className="ae-hero-vignette" aria-hidden="true" />
          <HeroConstellation3D />

          <motion.div className="ae-hero-grid" style={{ y: heroY, opacity: heroOpacity }}>
            <div className="ae-hero-copy">
              <motion.p
                className="ae-hero-kicker"
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.65, ease: EXPO_OUT }}
              >
                01 / Overview — Aether AI
              </motion.p>

              <h1 className="ae-hero-title" aria-label="Aether AI">
                {["Aether", "AI"].map((word, idx) => (
                  <span key={word} className="ae-mask">
                    <motion.span
                      className={`ae-word ${idx === 1 ? "ae-word-dim" : ""}`}
                      initial={{ y: 112, opacity: 0 }}
                      animate={{ y: 0, opacity: 1 }}
                      transition={{ duration: 0.9, delay: 0.08 + idx * 0.14, ease: EXPO_OUT }}
                    >
                      {word}
                    </motion.span>
                  </span>
                ))}
              </h1>

              <motion.p
                className="ae-hero-lede"
                initial={{ opacity: 0, y: 16 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.75, delay: 0.36, ease: EXPO_OUT }}
              >
                A voice-first multi-agent operating workspace built for precision, speed, and grounded citations.
              </motion.p>
            </div>

            <motion.div
              className="ae-auth-panel"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.2, ease: EXPO_OUT }}
            >
              <div className="ae-auth-tabs" role="tablist" aria-label="Authentication mode">
                <button
                  type="button"
                  role="tab"
                  aria-selected={authMode === "login"}
                  className={authMode === "login" ? "active" : ""}
                  onClick={() => {
                    setAuthMode("login");
                    setAuthError("");
                  }}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={authMode === "register"}
                  className={authMode === "register" ? "active" : ""}
                  onClick={() => {
                    setAuthMode("register");
                    setAuthError("");
                  }}
                >
                  Create Account
                </button>
              </div>

              <form className="ae-auth-form" onSubmit={onSubmit}>
                {authMode === "register" && (
                  <input
                    type="text"
                    value={authName}
                    onChange={(e) => setAuthName(e.target.value)}
                    placeholder="Full name"
                    aria-label="Full name"
                    required
                  />
                )}
                <input
                  type="email"
                  value={authEmail}
                  onChange={(e) => setAuthEmail(e.target.value)}
                  placeholder="Email address"
                  aria-label="Email address"
                  required
                />
                <input
                  type="password"
                  value={authPassword}
                  onChange={(e) => setAuthPassword(e.target.value)}
                  placeholder="Password (min 8 characters)"
                  aria-label="Password"
                  minLength={authMode === "register" ? 8 : 1}
                  required
                />
                {authError && <div className="ae-auth-error">{authError}</div>}
                <motion.button
                  className="ae-auth-submit"
                  type="submit"
                  disabled={authBusy}
                  whileHover={{ y: -2 }}
                  whileTap={{ scale: 0.99 }}
                  transition={{ duration: 0.25, ease: EXPO_OUT }}
                >
                  {authBusy ? <span className="spinner" /> : <Lock size={13} />}
                  {authMode === "register" ? "Create Account" : "Sign In"}
                </motion.button>
              </form>
            </motion.div>
          </motion.div>

          <button
            type="button"
            className="ae-scroll-cue"
            onClick={() => jumpTo("features")}
            aria-label="Scroll down to main features"
          >
            <span className="ae-scroll-track" aria-hidden="true">
              <motion.span
                className="ae-scroll-dot"
                animate={{ y: [0, 14], opacity: [1, 0] }}
                transition={{ duration: 1.7, repeat: Infinity, ease: [0.45, 0, 0.3, 1] }}
              />
            </span>
            <span>Scroll</span>
          </button>
        </section>

        {/* SECTION 2: MAIN FEATURES (Swiss hairline rows + sticky preview) */}
        <section id="features" className="ae-section">
          <motion.div
            className="ae-section-head"
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.3 }}
            transition={{ duration: 0.7, ease: EXPO_OUT }}
          >
            <span className="ae-eyebrow">02 / Main Features</span>
            <h2>Built for voice, agents, and verifiable answers.</h2>
          </motion.div>

          <div className="ae-features-layout">
            <div className="ae-feature-rows">
              {FEATURES.map((f, idx) => {
                const focused = activeFeatureIdx === idx;
                return (
                  <motion.article
                    key={f.id}
                    className={`ae-feature-row ${focused ? "is-focused" : ""}`}
                    initial={{ opacity: 0, y: 20 }}
                    whileInView={{ opacity: 1, y: 0 }}
                    viewport={{ once: false, amount: 0.45 }}
                    onViewportEnter={() => setActiveFeatureIdx(idx)}
                    transition={{ duration: 0.55, ease: EXPO_OUT }}
                    onMouseEnter={() => setActiveFeatureIdx(idx)}
                    onClick={() => setActiveFeatureIdx(idx)}
                  >
                    <div className="ae-feature-row-meta">
                      <span className="ae-mono-idx">{f.num}</span>
                      <span className="ae-feature-tag">{f.tag}</span>
                    </div>
                    <h3>{f.title}</h3>
                    <p>{f.body}</p>
                  </motion.article>
                );
              })}
            </div>

            <aside className="ae-sticky-aside">
              <div className="ae-preview">
                <div className="ae-preview-head">
                  <span>Live Architecture Preview</span>
                  <div className="ae-preview-dots" aria-hidden="true">
                    <motion.span animate={{ opacity: [0.3, 1, 0.3] }} transition={{ duration: 1.2, repeat: Infinity, delay: 0 }} />
                    <motion.span animate={{ opacity: [0.3, 1, 0.3] }} transition={{ duration: 1.2, repeat: Infinity, delay: 0.2 }} />
                    <motion.span animate={{ opacity: [0.3, 1, 0.3] }} transition={{ duration: 1.2, repeat: Infinity, delay: 0.4 }} />
                  </div>
                </div>

                <div className="ae-preview-turn user">
                  Summarize the top findings from my indexed documents with citations.
                </div>

                <div className="ae-preview-turn bot">
                  <div className="ae-preview-bot-head">
                    <strong>{activeFeature.title}</strong>
                    <span className="ae-preview-cite">{activeFeature.citation}</span>
                  </div>
                  <p>{activeFeature.sampleReply}</p>
                </div>

                <div className="ae-preview-agents">
                  <span className="ae-preview-label">Active LangGraph Agents</span>
                  <div className="ae-preview-agent-list">
                    {AGENTS.map((a) => {
                      const isLit = activeFeature.highlightAgents.includes(a.name);
                      return (
                        <div key={a.name} className={`ae-preview-agent ${isLit ? "is-lit" : ""}`}>
                          <span>{a.name}</span>
                          <small>{a.role}</small>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            </aside>
          </div>
        </section>

        {/* SECTION 3: HOW IT WORKS */}
        <ScrollPipeline />

        {/* SECTION 4: TECH STACK (Refined hairline grid) */}
        <section id="tech" className="ae-section">
          <motion.div
            className="ae-section-head"
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.3 }}
            transition={{ duration: 0.7, ease: EXPO_OUT }}
          >
            <span className="ae-eyebrow">04 / Tech Stack</span>
            <h2>Everything running in this repository.</h2>
          </motion.div>

          <div className="ae-hairline-grid">
            {TECH_STACK.map((t, idx) => (
              <motion.article
                key={t.title}
                className="ae-grid-cell"
                initial={{ opacity: 0, y: 18 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.25 }}
                transition={{ duration: 0.55, delay: idx * 0.06, ease: EXPO_OUT }}
              >
                <div className="ae-cell-top">
                  <span className="ae-mono-idx">{t.idx} · {t.category}</span>
                  <ArrowUpRight size={15} className="ae-cell-arrow" />
                </div>
                <h3>{t.title}</h3>
                <p>{t.detail}</p>
              </motion.article>
            ))}
          </div>
        </section>

        {/* SECTION 5: ABOUT */}
        <section id="about" className="ae-section ae-about-section">
          <motion.div
            className="ae-section-head"
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.3 }}
            transition={{ duration: 0.7, ease: EXPO_OUT }}
          >
            <span className="ae-eyebrow">05 / About</span>
            <h2>Calm, verifiable intelligence — stripped to signal.</h2>
            <p className="ae-about-lead">
              Aether AI brings real-time voice, multi-agent reasoning, and cited document intelligence
              together without visual clutter, hidden fallbacks, or fabricated metrics.
            </p>
          </motion.div>

          <div className="ae-about-cols">
            {ABOUT_PILLARS.map((item, idx) => (
              <motion.article
                key={item.title}
                className="ae-about-col"
                initial={{ opacity: 0, y: 18 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.25 }}
                transition={{ duration: 0.55, delay: idx * 0.08, ease: EXPO_OUT }}
              >
                <span className="ae-mono-idx">{item.num}</span>
                <h3>{item.title}</h3>
                <p>{item.body}</p>
              </motion.article>
            ))}
          </div>
        </section>

        <footer className="ae-footer">
          <span>Aether AI</span>
        </footer>
      </div>
    </MotionConfig>
  );
}
