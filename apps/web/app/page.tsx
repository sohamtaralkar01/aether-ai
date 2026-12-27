"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertCircle,
  ArrowUp,
  BarChart3,
  Bot,
  BrainCircuit,
  CheckCircle2,
  Clock,
  ExternalLink,
  FileText,
  Lock,
  LogOut,
  Menu,
  Moon,
  Network,
  Play,
  Plus,
  Search,
  Settings2,
  Sparkles,
  Sun,
  Trash2,
  Upload,
  Workflow,
} from "lucide-react";

type View = "chat" | "agents" | "research" | "knowledge" | "graph" | "analytics" | "settings";
type Message = { id: string; role: "user" | "assistant"; content: string };
type Conversation = { id: string; title: string };
type ModelInfo = {
  id: string;
  name: string;
  provider: string;
  local: boolean;
  size_gb: number | null;
  is_default: boolean;
};
type AgentTask = {
  id: string;
  goal: string;
  status: "queued" | "running" | "completed" | "failed" | "budget_exceeded";
  model: string;
  plan_json: string | null;
  final_answer: string | null;
  error: string | null;
  iterations: number;
  max_iterations: number;
  prompt_tokens: number;
  completion_tokens: number;
  duration_ms: number | null;
  created_at: string;
};
type AgentEvent = {
  id: string;
  seq: number;
  agent_name: string;
  event_type: string;
  summary: string;
  duration_ms: number | null;
  created_at: string;
};
type PlanStep = { step_id: number; title: string; instruction: string };
type DocRecord = {
  id: string;
  filename: string;
  file_type: string;
  size_bytes: number;
  status: string;
  chunk_count: number;
  error: string | null;
  created_at: string;
};
type RetrievedSource = {
  chunk_id: string;
  document_id: string;
  filename: string;
  page_number: number | null;
  chunk_index: number;
  content: string;
  score: number;
  semantic_score: number;
  keyword_score: number;
  citation: string;
};
type AskResult = {
  question: string;
  answer: string;
  model: string;
  grounded: boolean;
  sources: RetrievedSource[];
};
type ResearchSource = {
  id: string;
  citation_label: string;
  source_type: string;
  title: string;
  url: string | null;
  snippet: string;
};
type ResearchClaim = {
  id: string;
  claim: string;
  verdict: string;
  evidence_note: string;
  source_labels_json: string | null;
};
type ResearchRun = {
  id: string;
  question: string;
  status: "queued" | "running" | "completed" | "no_sources" | "failed";
  search_available: boolean;
  search_provider: string | null;
  queries_json: string | null;
  report: string | null;
  error: string | null;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  duration_ms: number | null;
  created_at: string;
  sources?: ResearchSource[];
  claims?: ResearchClaim[];
};
type MemoryNote = {
  id: string;
  topic: string;
  content: string;
  source_type: string;
  created_at: string;
};
type GraphNode = { id: string; name: string; entity_type: string; source_doc_id: string | null };
type GraphEdge = { id: string; source_entity_id: string; target_entity_id: string; relation: string; evidence: string | null };
type AnalyticsData = {
  conversations: number;
  messages: number;
  agent_tasks_total: number;
  agent_tasks_completed: number;
  agent_tasks_failed: number;
  agent_tasks_budget_exceeded: number;
  agent_avg_duration_ms: number | null;
  agent_total_tokens: number;
  documents: number;
  document_chunks: number;
  research_runs: number;
  claims_supported: number;
  claims_partially_supported: number;
  claims_unverified: number;
  knowledge_entities: number;
  knowledge_relations: number;
  memory_notes: number;
};
type SystemInfo = {
  app_name: string;
  version: string;
  env: string;
  database_backend: string;
  ollama_base_url: string;
  default_model: string;
  fallback_model: string | null;
  embedding_model: string;
  num_ctx: number;
  max_upload_mb: number;
  default_max_agent_iterations: number;
  agent_max_execution_seconds: number;
  openai_configured: boolean;
  tavily_configured: boolean;
  auth_required: boolean;
  rate_limit_enabled: boolean;
};
type AuthUser = {
  id: string;
  email: string;
  display_name: string;
  is_authenticated: boolean;
};

function parseStringArray(raw: string | null): string[] {
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.map(String) : [];
  } catch {
    return [];
  }
}

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function parsePlan(planJson: string | null): PlanStep[] {
  if (!planJson) return [];
  try {
    const parsed = JSON.parse(planJson);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export default function Home() {
  const [dark, setDark] = useState(true);
  const [view, setView] = useState<View>("chat");
  const [sidebarOpen, setSidebarOpen] = useState(true);

  // Models
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [selectedModel, setSelectedModel] = useState<string>("");

  // Chat state
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // Agent Studio state
  const [goal, setGoal] = useState("");
  const [maxIterations, setMaxIterations] = useState(6);
  const [agentTasks, setAgentTasks] = useState<AgentTask[]>([]);
  const [activeTask, setActiveTask] = useState<AgentTask | null>(null);
  const [taskEvents, setTaskEvents] = useState<AgentEvent[]>([]);
  const [agentBusy, setAgentBusy] = useState(false);
  const [agentError, setAgentError] = useState("");

  // Knowledge Base (RAG) state
  const [documents, setDocuments] = useState<DocRecord[]>([]);
  const [uploading, setUploading] = useState(false);
  const [kbQuery, setKbQuery] = useState("");
  const [kbMode, setKbMode] = useState<"ask" | "search">("ask");
  const [kbBusy, setKbBusy] = useState(false);
  const [kbError, setKbError] = useState("");
  const [kbAnswer, setKbAnswer] = useState<AskResult | null>(null);
  const [kbResults, setKbResults] = useState<RetrievedSource[]>([]);

  // Research & Memory state
  const [researchQuestion, setResearchQuestion] = useState("");
  const [includeKB, setIncludeKB] = useState(true);
  const [researchRuns, setResearchRuns] = useState<ResearchRun[]>([]);
  const [activeRun, setActiveRun] = useState<ResearchRun | null>(null);
  const [researchBusy, setResearchBusy] = useState(false);
  const [researchError, setResearchError] = useState("");
  const [memories, setMemories] = useState<MemoryNote[]>([]);
  const [memTopic, setMemTopic] = useState("");
  const [memContent, setMemContent] = useState("");

  // Knowledge Graph, Analytics & Settings state
  const [graphNodes, setGraphNodes] = useState<GraphNode[]>([]);
  const [graphEdges, setGraphEdges] = useState<GraphEdge[]>([]);
  const [graphDocId, setGraphDocId] = useState("");
  const [graphBusy, setGraphBusy] = useState(false);
  const [graphMsg, setGraphMsg] = useState("");
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [systemInfo, setSystemInfo] = useState<SystemInfo | null>(null);

  // Auth state
  const [currentUser, setCurrentUser] = useState<AuthUser | null>(null);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authName, setAuthName] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState("");

  const apiFetch = useCallback(async (path: string, init: RequestInit = {}) => {
    const token = typeof window !== "undefined" ? localStorage.getItem("aether_token") : null;
    const headers = new Headers(init.headers || {});
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const res = await fetch(`${API}${path}`, { ...init, headers });
    if (res.status === 401) {
      setAuthModalOpen(true);
    }
    return res;
  }, []);

  const loadModels = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/models");
      if (!res.ok) return;
      const data = await res.json();
      setModels(data.models || []);
      setSelectedModel((prev) => prev || data.default_model || data.models?.[0]?.id || "");
    } catch {
      /* API may be starting */
    }
  }, [apiFetch]);

  const loadConversations = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/conversations");
      if (res.ok) setConversations(await res.json());
    } catch {
      /* API may not be running yet */
    }
  }, [apiFetch]);

  const loadAgentTasks = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/agents/tasks");
      if (res.ok) {
        const list: AgentTask[] = await res.json();
        setAgentTasks(list);
      }
    } catch {
      /* API may not be running yet */
    }
  }, [apiFetch]);

  const loadTaskDetail = useCallback(async (taskId: string) => {
    try {
      const [tRes, eRes] = await Promise.all([
        apiFetch(`/api/v1/agents/tasks/${taskId}`),
        apiFetch(`/api/v1/agents/tasks/${taskId}/events`),
      ]);
      if (tRes.ok) {
        const task: AgentTask = await tRes.json();
        setActiveTask(task);
        setAgentTasks((prev) => prev.map((item) => (item.id === task.id ? task : item)));
      }
      if (eRes.ok) {
        setTaskEvents(await eRes.json());
      }
    } catch {
      /* Ignore transient polling error */
    }
  }, [apiFetch]);

  const loadDocuments = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/documents");
      if (res.ok) setDocuments(await res.json());
    } catch {
      /* API may not be running yet */
    }
  }, [apiFetch]);

  const loadResearchRuns = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/research/runs");
      if (res.ok) setResearchRuns(await res.json());
    } catch {
      /* API may not be running yet */
    }
  }, [apiFetch]);

  const loadRunDetail = useCallback(async (runId: string) => {
    try {
      const res = await apiFetch(`/api/v1/research/runs/${runId}`);
      if (!res.ok) return;
      const detail: ResearchRun = await res.json();
      setActiveRun(detail);
      setResearchRuns((prev) => prev.map((r) => (r.id === detail.id ? detail : r)));
    } catch {
      /* Ignore transient poll error */
    }
  }, [apiFetch]);

  const loadMemories = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/memory");
      if (res.ok) setMemories(await res.json());
    } catch {
      /* API may not be running yet */
    }
  }, [apiFetch]);

  const loadGraph = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/graph");
      if (res.ok) {
        const data = await res.json();
        setGraphNodes(data.nodes || []);
        setGraphEdges(data.edges || []);
      }
    } catch {
      /* API may not be running yet */
    }
  }, [apiFetch]);

  const loadAnalytics = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/analytics");
      if (res.ok) setAnalytics(await res.json());
    } catch {
      /* API may not be running yet */
    }
  }, [apiFetch]);

  const loadSystemInfo = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/system/info");
      if (res.ok) setSystemInfo(await res.json());
    } catch {
      /* API may not be running yet */
    }
  }, [apiFetch]);

  const loadMe = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/auth/me");
      if (res.ok) setCurrentUser(await res.json());
    } catch {
      /* API may not be running yet */
    }
  }, [apiFetch]);

  useEffect(() => {
    loadMe();
    loadModels();
    loadConversations();
    loadAgentTasks();
    loadDocuments();
    loadResearchRuns();
    loadMemories();
    loadGraph();
    loadAnalytics();
    loadSystemInfo();
  }, [loadMe, loadModels, loadConversations, loadAgentTasks, loadDocuments, loadResearchRuns, loadMemories, loadGraph, loadAnalytics, loadSystemInfo]);

  useEffect(() => {
    if (!activeRun || (activeRun.status !== "queued" && activeRun.status !== "running")) return;
    const timer = setInterval(() => loadRunDetail(activeRun.id), 1800);
    return () => clearInterval(timer);
  }, [activeRun, loadRunDetail]);

  useEffect(() => {
    if (!activeTask || (activeTask.status !== "queued" && activeTask.status !== "running")) return;
    const timer = setInterval(() => {
      loadTaskDetail(activeTask.id);
    }, 1500);
    return () => clearInterval(timer);
  }, [activeTask, loadTaskDetail]);

  function newChat() {
    setView("chat");
    setConversationId(null);
    setMessages([]);
    setError("");
  }

  async function selectConversation(id: string) {
    setView("chat");
    setConversationId(id);
    setError("");
    try {
      const res = await apiFetch(`/api/v1/conversations/${id}/messages`);
      if (!res.ok) throw new Error("Could not load this conversation.");
      setMessages(await res.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load conversation.");
    }
  }

  async function deleteConversation(id: string) {
    try {
      const res = await apiFetch(`/api/v1/conversations/${id}`, { method: "DELETE" });
      if (!res.ok) return;
      if (conversationId === id) {
        setConversationId(null);
        setMessages([]);
      }
      await loadConversations();
    } catch {
      setError("Could not delete conversation.");
    }
  }

  async function sendMessage(e: FormEvent) {
    e.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    setError("");
    setMessages((prev) => [...prev, { id: crypto.randomUUID(), role: "user", content: text }]);
    setBusy(true);
    try {
      const res = await apiFetch("/api/v1/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: text,
          conversation_id: conversationId,
          model: selectedModel || undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "The request failed.");
      setConversationId(data.conversation_id);
      setMessages((prev) => [
        ...prev,
        { id: data.message.id, role: "assistant", content: data.message.content },
      ]);
      await loadConversations();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not reach AETHER API.");
    } finally {
      setBusy(false);
    }
  }

  async function startAgentTask(e: FormEvent) {
    e.preventDefault();
    const text = goal.trim();
    if (text.length < 3 || agentBusy) return;
    setAgentBusy(true);
    setAgentError("");
    try {
      const res = await apiFetch("/api/v1/agents/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          goal: text,
          model: selectedModel || undefined,
          max_iterations: maxIterations,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not start agent task.");
      setGoal("");
      setActiveTask(data);
      setTaskEvents([]);
      await loadAgentTasks();
    } catch (e) {
      setAgentError(e instanceof Error ? e.message : "Could not reach AETHER API.");
    } finally {
      setAgentBusy(false);
    }
  }

  async function handleUpload(file: File | null) {
    if (!file) return;
    setUploading(true);
    setKbError("");
    const formData = new FormData();
    formData.append("file", file);
    try {
      const res = await apiFetch("/api/v1/documents", { method: "POST", body: formData });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Upload failed.");
      await loadDocuments();
    } catch (e) {
      setKbError(e instanceof Error ? e.message : "Could not upload document.");
    } finally {
      setUploading(false);
    }
  }

  async function deleteDocument(id: string) {
    try {
      const res = await apiFetch(`/api/v1/documents/${id}`, { method: "DELETE" });
      if (res.ok) await loadDocuments();
    } catch {
      setKbError("Could not delete document.");
    }
  }

  async function runKnowledgeQuery(e: FormEvent) {
    e.preventDefault();
    const text = kbQuery.trim();
    if (text.length < 2 || kbBusy) return;
    setKbBusy(true);
    setKbError("");
    try {
      if (kbMode === "ask") {
        const res = await apiFetch("/api/v1/knowledge/ask", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question: text, top_k: 5, model: selectedModel || undefined }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Knowledge query failed.");
        setKbAnswer(data);
        setKbResults(data.sources || []);
      } else {
        const res = await apiFetch("/api/v1/knowledge/search", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query: text, top_k: 5 }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Hybrid search failed.");
        setKbAnswer(null);
        setKbResults(data.results || []);
      }
    } catch (e) {
      setKbError(e instanceof Error ? e.message : "Could not reach AETHER API.");
    } finally {
      setKbBusy(false);
    }
  }

  async function startResearchRun(e: FormEvent) {
    e.preventDefault();
    const text = researchQuestion.trim();
    if (text.length < 4 || researchBusy) return;
    setResearchBusy(true);
    setResearchError("");
    try {
      const res = await apiFetch("/api/v1/research/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: text,
          include_knowledge_base: includeKB,
          model: selectedModel || undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not start research run.");
      setResearchQuestion("");
      setActiveRun(data);
      await loadResearchRuns();
    } catch (e) {
      setResearchError(e instanceof Error ? e.message : "Could not reach AETHER API.");
    } finally {
      setResearchBusy(false);
    }
  }

  async function addMemoryNote(e: FormEvent) {
    e.preventDefault();
    if (memTopic.trim().length < 2 || memContent.trim().length < 3) return;
    const res = await apiFetch("/api/v1/memory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topic: memTopic.trim(), content: memContent.trim() }),
    });
    if (res.ok) {
      setMemTopic("");
      setMemContent("");
      await loadMemories();
    }
  }

  async function removeMemoryNote(id: string) {
    const res = await apiFetch(`/api/v1/memory/${id}`, { method: "DELETE" });
    if (res.ok) await loadMemories();
  }

  async function extractGraphFromDoc() {
    if (!graphDocId || graphBusy) return;
    setGraphBusy(true);
    setGraphMsg("");
    try {
      const res = await apiFetch("/api/v1/graph/extract", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ document_id: graphDocId, model: selectedModel || undefined }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Extraction failed.");
      setGraphMsg(`Added ${data.added_entities} entities and ${data.added_relations} relations.`);
      await loadGraph();
      await loadAnalytics();
    } catch (e) {
      setGraphMsg(e instanceof Error ? e.message : "Could not extract knowledge graph.");
    } finally {
      setGraphBusy(false);
    }
  }

  async function submitAuth(e: FormEvent) {
    e.preventDefault();
    setAuthBusy(true);
    setAuthError("");
    try {
      const path = authMode === "register" ? "/api/v1/auth/register" : "/api/v1/auth/login";
      const body =
        authMode === "register"
          ? { email: authEmail, password: authPassword, display_name: authName || "AETHER User" }
          : { email: authEmail, password: authPassword };
      const res = await fetch(`${API}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Authentication failed.");
      localStorage.setItem("aether_token", data.access_token);
      setCurrentUser(data.user);
      setAuthModalOpen(false);
      setAuthPassword("");
      await Promise.all([
        loadModels(),
        loadConversations(),
        loadAgentTasks(),
        loadDocuments(),
        loadResearchRuns(),
        loadMemories(),
        loadGraph(),
        loadAnalytics(),
        loadSystemInfo(),
      ]);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setAuthBusy(false);
    }
  }

  function signOut() {
    localStorage.removeItem("aether_token");
    setCurrentUser(null);
    setConversations([]);
    setMessages([]);
    setAgentTasks([]);
    setDocuments([]);
    setResearchRuns([]);
    setMemories([]);
    setGraphNodes([]);
    setGraphEdges([]);
    setAuthModalOpen(true);
  }

  const activePlan = parsePlan(activeTask?.plan_json ?? null);

  return (
    <main className={dark ? "shell dark" : "shell light"}>
      <aside className={`sidebar ${sidebarOpen ? "" : "collapsed"}`}>
        <div className="brand">
          <div className="brand-mark">
            <BrainCircuit size={21} />
          </div>
          <span>AETHER</span>
          <span className="brand-version">0.5</span>
        </div>

        <button className="new-chat" onClick={newChat}>
          <Plus size={17} /> New conversation
        </button>

        <div className="nav-label">WORKSPACE</div>
        <button className={`nav-item ${view === "chat" ? "active" : ""}`} onClick={() => setView("chat")}>
          <Bot size={17} /> AI Chat
        </button>
        <button className={`nav-item ${view === "agents" ? "active" : ""}`} onClick={() => { setView("agents"); loadAgentTasks(); }}>
          <Workflow size={17} /> Agent Studio
        </button>
        <button className={`nav-item ${view === "research" ? "active" : ""}`} onClick={() => { setView("research"); loadResearchRuns(); loadMemories(); }}>
          <Search size={17} /> Research
        </button>
        <button className={`nav-item ${view === "knowledge" ? "active" : ""}`} onClick={() => { setView("knowledge"); loadDocuments(); }}>
          <FileText size={17} /> Knowledge Base
        </button>
        <button className={`nav-item ${view === "graph" ? "active" : ""}`} onClick={() => { setView("graph"); loadGraph(); loadDocuments(); }}>
          <Network size={17} /> Knowledge Graph
        </button>
        <button className={`nav-item ${view === "analytics" ? "active" : ""}`} onClick={() => { setView("analytics"); loadAnalytics(); }}>
          <BarChart3 size={17} /> Analytics
        </button>

        <div className="history-head">
          <span className="nav-label">RECENT CHATS</span>
          <button onClick={loadConversations} aria-label="Refresh chats">
            <Activity size={14} />
          </button>
        </div>
        <div className="history-list">
          {conversations.map((c) => (
            <div key={c.id} className={`history-row ${conversationId === c.id && view === "chat" ? "selected" : ""}`}>
              <button className="history-item" onClick={() => selectConversation(c.id)}>
                {c.title}
              </button>
              <button
                className="history-del"
                onClick={() => deleteConversation(c.id)}
                aria-label={`Delete ${c.title}`}
              >
                <Trash2 size={13} />
              </button>
            </div>
          ))}
          {conversations.length === 0 && <p className="empty-history">Your conversations will appear here.</p>}
        </div>

        <div className="sidebar-bottom">
          <button className={`nav-item ${view === "settings" ? "active" : ""}`} onClick={() => { setView("settings"); loadSystemInfo(); }}>
            <Settings2 size={17} /> Settings
          </button>
          <div className="profile">
            <div className="avatar">{(currentUser?.display_name || "A")[0].toUpperCase()}</div>
            <div style={{ minWidth: 0, flex: 1 }}>
              <strong>{currentUser?.display_name || "AETHER Workspace"}</strong>
              <small>{currentUser?.is_authenticated ? currentUser.email : "Local Apple Silicon"}</small>
            </div>
            {currentUser?.is_authenticated ? (
              <button className="icon-mini" onClick={signOut} title="Sign out" aria-label="Sign out">
                <LogOut size={14} />
              </button>
            ) : (
              <button className="icon-mini" onClick={() => setAuthModalOpen(true)} title="Sign in" aria-label="Sign in">
                <Lock size={14} />
              </button>
            )}
          </div>
        </div>
      </aside>

      <section className="main-panel">
        <header className="topbar">
          <div className="top-left">
            <button
              className="icon-button mobile-menu"
              onClick={() => setSidebarOpen(!sidebarOpen)}
              aria-label="Toggle sidebar"
            >
              <Menu size={19} />
            </button>
            <span className="crumb">Workspace</span>
            <span className="slash">/</span>
            <strong>
              {view === "chat"
                ? "AI Chat"
                : view === "agents"
                  ? "Agent Studio"
                  : view === "research"
                    ? "Research"
                    : view === "knowledge"
                      ? "Knowledge Base"
                      : view === "graph"
                        ? "Knowledge Graph"
                        : view === "analytics"
                          ? "Analytics"
                          : "Settings"}
            </strong>
          </div>
          <div className="top-actions">
            <div className="model-pill">
              <span className={`status-dot ${models.length > 0 ? "online" : "offline"}`} />
              <select
                className="model-select"
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
                aria-label="Select model"
              >
                {models.length === 0 && <option value="">Sign in to load models</option>}
                {models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}{m.size_gb ? ` (${m.size_gb} GB)` : ""}
                  </option>
                ))}
              </select>
            </div>
            <button className="icon-button" onClick={() => setDark(!dark)} aria-label="Toggle theme">
              {dark ? <Sun size={18} /> : <Moon size={18} />}
            </button>
          </div>
        </header>

        {view === "chat" ? (
          <div className="chat-area">
            {messages.length === 0 ? (
              <div className="welcome">
                <div className="welcome-orb">
                  <Sparkles size={25} />
                </div>
                <div className="eyebrow">YOUR INTELLIGENCE WORKSPACE</div>
                <h1>
                  Think bigger.
                  <br />
                  <span>Build with AETHER.</span>
                </h1>
                <p>
                  Ask anything, explore ideas, or launch autonomous multi-agent tasks in Agent Studio.
                  <br />
                  Running locally with persistent SQLite memory.
                </p>
                <div className="suggestions">
                  {[
                    "Explain how multi-agent AI systems work",
                    "Help me design a scalable RAG pipeline",
                    "Create a Python FastAPI project structure",
                    "Compare vector and hybrid search",
                  ].map((s, i) => (
                    <button key={s} onClick={() => setInput(s)}>
                      <span>{["✳", "⌘", "{}", "◈"][i]}</span>
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="messages">
                {messages.map((m) => (
                  <div key={m.id} className={`message ${m.role}`}>
                    <div className="message-avatar">
                      {m.role === "assistant" ? <BrainCircuit size={17} /> : "Y"}
                    </div>
                    <div className="message-body">
                      <div className="message-name">{m.role === "assistant" ? "AETHER" : "You"}</div>
                      <div className="message-content">{m.content}</div>
                    </div>
                  </div>
                ))}
                {busy && (
                  <div className="message assistant">
                    <div className="message-avatar">
                      <BrainCircuit size={17} />
                    </div>
                    <div className="message-body">
                      <div className="message-name">AETHER</div>
                      <div className="typing">
                        <i />
                        <i />
                        <i />
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
            {error && <div className="error-banner">{error}</div>}
            <div className="composer-wrap">
              <form className="composer" onSubmit={sendMessage}>
                <textarea
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      sendMessage(e as unknown as FormEvent);
                    }
                  }}
                  placeholder="Message AETHER..."
                  rows={2}
                />
                <div className="composer-bottom">
                  <div className="composer-hint">
                    <Sparkles size={13} /> AI responses can make mistakes. Verify important information.
                  </div>
                  <button
                    className="send-button"
                    type="submit"
                    disabled={!input.trim() || busy}
                    aria-label="Send message"
                  >
                    {busy ? <span className="spinner" /> : <ArrowUp size={19} />}
                  </button>
                </div>
              </form>
              <div className="composer-foot">
                AETHER 0.5 · General AI chat · {selectedModel || "local inference"}
              </div>
            </div>
          </div>
        ) : view === "agents" ? (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">LANGGRAPH ORCHESTRATION</div>
                <h2>Agent Studio</h2>
                <p>
                  Run sequential multi-agent tasks (Planner → Supervisor → Executor → Analyzer → Critic → Writer)
                  with strict iteration budgets and persisted checkpoints.
                </p>
              </div>
            </div>

            <form className="studio-form" onSubmit={startAgentTask}>
              <textarea
                value={goal}
                onChange={(e) => setGoal(e.target.value)}
                placeholder="Describe a goal for the agent team (e.g., Design a local-first RAG architecture for 16 GB unified memory)..."
                rows={3}
              />
              <div className="studio-controls">
                <label className="budget-label">
                  Max iterations
                  <select
                    value={maxIterations}
                    onChange={(e) => setMaxIterations(Number(e.target.value))}
                  >
                    <option value={4}>4 (Fast)</option>
                    <option value={6}>6 (Balanced)</option>
                    <option value={8}>8 (Thorough)</option>
                  </select>
                </label>
                <button className="run-button" type="submit" disabled={goal.trim().length < 3 || agentBusy}>
                  {agentBusy ? <span className="spinner" /> : <Play size={15} />}
                  Run Task
                </button>
              </div>
            </form>

            {agentError && <div className="error-banner">{agentError}</div>}

            <div className="studio-grid">
              <div className="studio-card">
                <div className="card-head">
                  <h3>Recent Tasks</h3>
                  <button className="icon-mini" onClick={loadAgentTasks} aria-label="Refresh tasks">
                    <Activity size={14} />
                  </button>
                </div>
                {agentTasks.length === 0 ? (
                  <p className="muted-copy">No agent tasks yet. Submit a goal above to run the graph.</p>
                ) : (
                  <div className="task-list">
                    {agentTasks.map((t) => (
                      <button
                        key={t.id}
                        className={`task-item ${activeTask?.id === t.id ? "selected" : ""}`}
                        onClick={() => loadTaskDetail(t.id)}
                      >
                        <div className="task-item-top">
                          <span className={`badge ${t.status}`}>{t.status.replace("_", " ")}</span>
                          <span className="task-meta">{t.iterations}/{t.max_iterations} iter</span>
                        </div>
                        <div className="task-goal">{t.goal}</div>
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="studio-card monitor-card">
                {!activeTask ? (
                  <div className="monitor-empty">
                    <Workflow size={28} />
                    <p>Select a task or launch a new run to inspect live agent checkpoints.</p>
                  </div>
                ) : (
                  <>
                    <div className="monitor-head">
                      <div>
                        <span className={`badge ${activeTask.status}`}>
                          {activeTask.status === "completed" && <CheckCircle2 size={12} />}
                          {activeTask.status === "failed" && <AlertCircle size={12} />}
                          {(activeTask.status === "running" || activeTask.status === "queued") && <Clock size={12} />}
                          {activeTask.status.replace("_", " ")}
                        </span>
                        <h3>{activeTask.goal}</h3>
                      </div>
                      <div className="telemetry">
                        <span>Model: <strong>{activeTask.model}</strong></span>
                        <span>Tokens: <strong>{activeTask.prompt_tokens + activeTask.completion_tokens}</strong></span>
                        {activeTask.duration_ms !== null && (
                          <span>Duration: <strong>{(activeTask.duration_ms / 1000).toFixed(1)}s</strong></span>
                        )}
                      </div>
                    </div>

                    {activePlan.length > 0 && (
                      <div className="section-block">
                        <div className="section-label">EXECUTION PLAN</div>
                        <div className="plan-steps">
                          {activePlan.map((s) => (
                            <div key={s.step_id} className="plan-step">
                              <span className="step-num">{s.step_id}</span>
                              <div>
                                <strong>{s.title}</strong>
                                <p>{s.instruction}</p>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    <div className="section-block">
                      <div className="section-label">EXECUTION TIMELINE ({taskEvents.length} events)</div>
                      {taskEvents.length === 0 ? (
                        <p className="muted-copy">Waiting for first agent checkpoint...</p>
                      ) : (
                        <div className="timeline">
                          {taskEvents.map((ev) => (
                            <div key={ev.id} className="timeline-row">
                              <span className="agent-chip">{ev.agent_name}</span>
                              <div className="timeline-body">
                                <span>{ev.summary}</span>
                                {ev.duration_ms !== null && (
                                  <small>{(ev.duration_ms / 1000).toFixed(2)}s</small>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {activeTask.error && <div className="error-banner">{activeTask.error}</div>}

                    {activeTask.final_answer && (
                      <div className="section-block">
                        <div className="section-label">FINAL SYNTHESIS</div>
                        <div className="final-answer">{activeTask.final_answer}</div>
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          </div>
        ) : view === "research" ? (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">EVIDENCE-BACKED RESEARCH · CLAIM VERIFICATION</div>
                <h2>Research Engine</h2>
                <p>
                  Generates search queries, collects permitted web & Knowledge Base sources, verifies factual claims,
                  and clearly separates verified evidence from model synthesis. Never fabricates URLs or citations.
                </p>
              </div>
            </div>

            <form className="studio-form" onSubmit={startResearchRun}>
              <textarea
                value={researchQuestion}
                onChange={(e) => setResearchQuestion(e.target.value)}
                placeholder="Ask a research question (e.g., Compare FAISS and Qdrant for local RAG on 16 GB RAM)..."
                rows={2}
              />
              <div className="studio-controls">
                <label className="budget-label">
                  <input
                    type="checkbox"
                    checked={includeKB}
                    onChange={(e) => setIncludeKB(e.target.checked)}
                  />
                  Include Knowledge Base documents
                </label>
                <button className="run-button" type="submit" disabled={researchQuestion.trim().length < 4 || researchBusy}>
                  {researchBusy ? <span className="spinner" /> : <Search size={14} />}
                  Start Research
                </button>
              </div>
            </form>

            {researchError && <div className="error-banner">{researchError}</div>}

            <div className="studio-grid">
              <div className="stack-col">
                <div className="studio-card">
                  <div className="card-head">
                    <h3>Research Runs</h3>
                    <button className="icon-mini" onClick={loadResearchRuns} aria-label="Refresh runs">
                      <Activity size={14} />
                    </button>
                  </div>
                  {researchRuns.length === 0 ? (
                    <p className="muted-copy">No research runs yet.</p>
                  ) : (
                    <div className="task-list">
                      {researchRuns.map((r) => (
                        <button
                          key={r.id}
                          className={`task-item ${activeRun?.id === r.id ? "selected" : ""}`}
                          onClick={() => loadRunDetail(r.id)}
                        >
                          <div className="task-item-top">
                            <span className={`badge ${r.status}`}>{r.status.replace("_", " ")}</span>
                            <span className="task-meta">{r.search_provider || "pending"}</span>
                          </div>
                          <div className="task-goal">{r.question}</div>
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                <div className="studio-card">
                  <div className="card-head">
                    <h3>Project Memory ({memories.length})</h3>
                  </div>
                  <form className="mem-form" onSubmit={addMemoryNote}>
                    <input
                      type="text"
                      value={memTopic}
                      onChange={(e) => setMemTopic(e.target.value)}
                      placeholder="Topic (e.g., Architecture)"
                    />
                    <input
                      type="text"
                      value={memContent}
                      onChange={(e) => setMemContent(e.target.value)}
                      placeholder="Remember a key decision or note..."
                    />
                    <button className="run-button" type="submit" disabled={memTopic.trim().length < 2 || memContent.trim().length < 3}>
                      <Plus size={14} /> Save
                    </button>
                  </form>
                  {memories.length > 0 && (
                    <div className="task-list" style={{ marginTop: 10 }}>
                      {memories.map((m) => (
                        <div key={m.id} className="doc-row">
                          <div className="doc-info">
                            <strong>{m.topic}</strong>
                            <small style={{ display: "block", whiteSpace: "normal", marginTop: 2 }}>{m.content}</small>
                          </div>
                          <button className="history-del doc-del" onClick={() => removeMemoryNote(m.id)} aria-label="Delete memory">
                            <Trash2 size={13} />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              <div className="studio-card monitor-card">
                {!activeRun ? (
                  <div className="monitor-empty">
                    <Search size={28} />
                    <p>Start a research run or select a previous run to inspect sources, verified claims, and synthesis.</p>
                  </div>
                ) : (
                  <>
                    <div className="monitor-head">
                      <div>
                        <span className={`badge ${activeRun.status}`}>
                          {activeRun.status.replace("_", " ")}
                        </span>
                        <h3>{activeRun.question}</h3>
                      </div>
                      <div className="telemetry">
                        <span>Provider: <strong>{activeRun.search_provider || "none"}</strong></span>
                        <span>Tokens: <strong>{activeRun.prompt_tokens + activeRun.completion_tokens}</strong></span>
                        {activeRun.duration_ms !== null && (
                          <span>Duration: <strong>{(activeRun.duration_ms / 1000).toFixed(1)}s</strong></span>
                        )}
                      </div>
                    </div>

                    {parseStringArray(activeRun.queries_json).length > 0 && (
                      <div className="section-block">
                        <div className="section-label">GENERATED QUERIES</div>
                        <div className="query-chips">
                          {parseStringArray(activeRun.queries_json).map((q) => (
                            <span key={q} className="query-chip">{q}</span>
                          ))}
                        </div>
                      </div>
                    )}

                    {activeRun.error && <div className="error-banner" style={{ marginTop: 12 }}>{activeRun.error}</div>}

                    {activeRun.report && (
                      <div className="section-block">
                        <div className="section-label">
                          {activeRun.status === "no_sources" ? "SEARCH STATUS" : "RESEARCH REPORT"}
                        </div>
                        <div className="final-answer">{activeRun.report}</div>
                      </div>
                    )}

                    {activeRun.claims && activeRun.claims.length > 0 && (
                      <div className="section-block">
                        <div className="section-label">CLAIM VERIFICATION ({activeRun.claims.length})</div>
                        <div className="plan-steps">
                          {activeRun.claims.map((c) => (
                            <div key={c.id} className="plan-step">
                              <span className={`badge ${c.verdict === "supported" ? "completed" : c.verdict === "partially_supported" ? "budget_exceeded" : "failed"}`}>
                                {c.verdict.replace("_", " ")}
                              </span>
                              <div style={{ minWidth: 0, flex: 1 }}>
                                <strong>{c.claim}</strong>
                                <p>{c.evidence_note}</p>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {activeRun.sources && activeRun.sources.length > 0 && (
                      <div className="section-block">
                        <div className="section-label">COLLECTED SOURCES ({activeRun.sources.length})</div>
                        <div className="plan-steps">
                          {activeRun.sources.map((s) => (
                            <div key={s.id} className="plan-step">
                              <span className="step-num">{s.citation_label}</span>
                              <div style={{ minWidth: 0, flex: 1 }}>
                                <strong>
                                  {s.url ? (
                                    <a className="source-link" href={s.url} target="_blank" rel="noreferrer">
                                      {s.title} <ExternalLink size={11} />
                                    </a>
                                  ) : (
                                    s.title
                                  )}
                                </strong>
                                <small className="score-meta">{s.source_type}</small>
                                <p style={{ marginTop: 4 }}>{s.snippet}</p>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          </div>
        ) : view === "knowledge" ? (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">HYBRID RAG ENGINE · FAISS + BM25</div>
                <h2>Knowledge Base</h2>
                <p>
                  Upload PDF, TXT, Markdown, DOCX, or CSV documents. Chunks are embedded locally with{" "}
                  <code>nomic-embed-text</code> and retrieved via semantic + keyword hybrid search with citations.
                </p>
              </div>
            </div>

            <div className="studio-grid">
              <div className="studio-card">
                <div className="card-head">
                  <h3>Documents ({documents.length})</h3>
                  <button className="icon-mini" onClick={loadDocuments} aria-label="Refresh documents">
                    <Activity size={14} />
                  </button>
                </div>

                <label className="upload-drop">
                  <Upload size={18} />
                  <span>{uploading ? "Indexing document..." : "Upload PDF, TXT, MD, DOCX, CSV"}</span>
                  <input
                    type="file"
                    accept=".pdf,.txt,.md,.docx,.csv"
                    disabled={uploading}
                    onChange={(e) => {
                      handleUpload(e.target.files?.[0] ?? null);
                      e.target.value = "";
                    }}
                  />
                </label>

                {documents.length === 0 ? (
                  <p className="muted-copy" style={{ marginTop: 12 }}>
                    No documents indexed yet.
                  </p>
                ) : (
                  <div className="task-list" style={{ marginTop: 12 }}>
                    {documents.map((d) => (
                      <div key={d.id} className="doc-row">
                        <div className="doc-info">
                          <strong>{d.filename}</strong>
                          <small>
                            {d.file_type.toUpperCase()} · {(d.size_bytes / 1024).toFixed(1)} KB · {d.chunk_count} chunks
                          </small>
                        </div>
                        <button
                          className="history-del doc-del"
                          onClick={() => deleteDocument(d.id)}
                          aria-label={`Delete ${d.filename}`}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="studio-card">
                <div className="kb-tabs">
                  <button className={kbMode === "ask" ? "active" : ""} onClick={() => setKbMode("ask")}>
                    Ask with Citations
                  </button>
                  <button className={kbMode === "search" ? "active" : ""} onClick={() => setKbMode("search")}>
                    Hybrid Search
                  </button>
                </div>

                <form className="kb-form" onSubmit={runKnowledgeQuery}>
                  <input
                    type="text"
                    value={kbQuery}
                    onChange={(e) => setKbQuery(e.target.value)}
                    placeholder={
                      kbMode === "ask"
                        ? "Ask a question grounded in your uploaded documents..."
                        : "Search passages across your Knowledge Base..."
                    }
                  />
                  <button className="run-button" type="submit" disabled={kbQuery.trim().length < 2 || kbBusy}>
                    {kbBusy ? <span className="spinner" /> : <Search size={14} />}
                    {kbMode === "ask" ? "Ask" : "Search"}
                  </button>
                </form>

                {kbError && <div className="error-banner" style={{ marginTop: 12 }}>{kbError}</div>}

                {kbAnswer && (
                  <div className="section-block">
                    <div className="section-label">
                      {kbAnswer.grounded ? "GROUNDED ANSWER" : "NO EVIDENCE FOUND"} · {kbAnswer.model}
                    </div>
                    <div className="final-answer">{kbAnswer.answer}</div>
                  </div>
                )}

                {kbResults.length > 0 && (
                  <div className="section-block">
                    <div className="section-label">RETRIEVED SOURCES ({kbResults.length})</div>
                    <div className="plan-steps">
                      {kbResults.map((s, i) => (
                        <div key={s.chunk_id} className="plan-step">
                          <span className="step-num">{i + 1}</span>
                          <div style={{ minWidth: 0, flex: 1 }}>
                            <strong>{s.citation}</strong>
                            <small className="score-meta">
                              Semantic {s.semantic_score.toFixed(3)} · BM25 {s.keyword_score.toFixed(3)} · RRF {s.score.toFixed(4)}
                            </small>
                            <p style={{ marginTop: 5 }}>{s.content}</p>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        ) : view === "graph" ? (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">ENTITY & RELATIONSHIP EXPLORER</div>
                <h2>Knowledge Graph</h2>
                <p>Extract deduplicated entities and relationships from any indexed document, stored relationally in SQLite/PostgreSQL.</p>
              </div>
            </div>

            <div className="studio-form">
              <div className="studio-controls" style={{ borderTop: 0, paddingTop: 0 }}>
                <label className="budget-label" style={{ flex: 1 }}>
                  Source document
                  <select value={graphDocId} onChange={(e) => setGraphDocId(e.target.value)} style={{ minWidth: 200 }}>
                    <option value="">Select an indexed document...</option>
                    {documents.map((d) => (
                      <option key={d.id} value={d.id}>{d.filename}</option>
                    ))}
                  </select>
                </label>
                <button className="run-button" onClick={extractGraphFromDoc} disabled={!graphDocId || graphBusy}>
                  {graphBusy ? <span className="spinner" /> : <Network size={14} />}
                  Extract Graph
                </button>
              </div>
              {graphMsg && <p className="muted-copy" style={{ marginTop: 10 }}>{graphMsg}</p>}
            </div>

            <div className="studio-card">
              <div className="card-head">
                <h3>Extracted Entities ({graphNodes.length}) & Relations ({graphEdges.length})</h3>
                <button className="icon-mini" onClick={loadGraph} aria-label="Refresh graph"><Activity size={14} /></button>
              </div>
              {graphNodes.length === 0 ? (
                <p className="muted-copy">No graph entities yet. Select a document above and click Extract Graph.</p>
              ) : (
                <>
                  <div className="graph-wrap">
                    <svg viewBox="0 0 680 300" className="graph-svg" role="img" aria-label="Knowledge graph visualization">
                      {graphEdges.map((edge) => {
                        const sIdx = graphNodes.findIndex((n) => n.id === edge.source_entity_id);
                        const tIdx = graphNodes.findIndex((n) => n.id === edge.target_entity_id);
                        if (sIdx < 0 || tIdx < 0) return null;
                        const sAngle = (2 * Math.PI * sIdx) / Math.max(graphNodes.length, 1);
                        const tAngle = (2 * Math.PI * tIdx) / Math.max(graphNodes.length, 1);
                        const sx = 340 + 210 * Math.cos(sAngle);
                        const sy = 150 + 108 * Math.sin(sAngle);
                        const tx = 340 + 210 * Math.cos(tAngle);
                        const ty = 150 + 108 * Math.sin(tAngle);
                        return (
                          <g key={edge.id}>
                            <line x1={sx} y1={sy} x2={tx} y2={ty} stroke="#7664e588" strokeWidth="1.5" />
                            <text x={(sx + tx) / 2} y={(sy + ty) / 2 - 4} textAnchor="middle" fill="var(--muted)" fontSize="9">
                              {edge.relation}
                            </text>
                          </g>
                        );
                      })}
                      {graphNodes.map((node, idx) => {
                        const angle = (2 * Math.PI * idx) / Math.max(graphNodes.length, 1);
                        const cx = 340 + 210 * Math.cos(angle);
                        const cy = 150 + 108 * Math.sin(angle);
                        return (
                          <g key={node.id}>
                            <circle cx={cx} cy={cy} r="22" fill="var(--panel2)" stroke="var(--accent)" strokeWidth="2" />
                            <text x={cx} y={cy + 3} textAnchor="middle" fill="var(--text)" fontSize="9" fontWeight="600">
                              {node.name.slice(0, 12)}
                            </text>
                          </g>
                        );
                      })}
                    </svg>
                  </div>
                  <div className="query-chips" style={{ marginTop: 14 }}>
                    {graphNodes.map((n) => (
                      <span key={n.id} className="query-chip"><strong>{n.name}</strong> · {n.entity_type}</span>
                    ))}
                  </div>
                </>
              )}
            </div>
          </div>
        ) : view === "analytics" ? (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">REAL-TIME OBSERVABILITY</div>
                <h2>Analytics</h2>
                <p>Live counts and execution telemetry directly from your SQLite/PostgreSQL database. No synthetic metrics.</p>
              </div>
            </div>
            {!analytics ? (
              <p className="muted-copy">Loading analytics...</p>
            ) : (
              <div className="kpi-grid">
                <div className="kpi-card"><span>Conversations</span><strong>{analytics.conversations}</strong><small>{analytics.messages} messages</small></div>
                <div className="kpi-card"><span>Agent Tasks</span><strong>{analytics.agent_tasks_total}</strong><small>{analytics.agent_tasks_completed} completed · {analytics.agent_tasks_failed} failed</small></div>
                <div className="kpi-card"><span>Agent Tokens</span><strong>{analytics.agent_total_tokens.toLocaleString()}</strong><small>{analytics.agent_avg_duration_ms ? `Avg ${(analytics.agent_avg_duration_ms / 1000).toFixed(1)}s` : "No completed runs"}</small></div>
                <div className="kpi-card"><span>Knowledge Base</span><strong>{analytics.documents}</strong><small>{analytics.document_chunks} indexed chunks</small></div>
                <div className="kpi-card"><span>Research Runs</span><strong>{analytics.research_runs}</strong><small>{analytics.claims_supported} supported · {analytics.claims_partially_supported} partial</small></div>
                <div className="kpi-card"><span>Knowledge Graph</span><strong>{analytics.knowledge_entities}</strong><small>{analytics.knowledge_relations} relations · {analytics.memory_notes} notes</small></div>
              </div>
            )}
          </div>
        ) : (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">RUNTIME CONFIGURATION</div>
                <h2>Settings</h2>
                <p>Read-only server configuration. API keys and secrets remain strictly server-side in <code>apps/api/.env</code>.</p>
              </div>
            </div>
            {!systemInfo ? (
              <p className="muted-copy">Loading system info...</p>
            ) : (
              <div className="studio-card">
                <div className="settings-list">
                  <div><span>Version</span><strong>{systemInfo.version} ({systemInfo.env})</strong></div>
                  <div><span>Database Backend</span><strong>{systemInfo.database_backend}</strong></div>
                  <div><span>Ollama URL</span><strong>{systemInfo.ollama_base_url}</strong></div>
                  <div><span>Default Chat Model</span><strong>{systemInfo.default_model}</strong></div>
                  <div><span>Embedding Model</span><strong>{systemInfo.embedding_model}</strong></div>
                  <div><span>Context Limit</span><strong>{systemInfo.num_ctx} tokens</strong></div>
                  <div><span>Upload Limit</span><strong>{systemInfo.max_upload_mb} MB</strong></div>
                  <div><span>Agent Iteration Budget</span><strong>{systemInfo.default_max_agent_iterations} steps ({systemInfo.agent_max_execution_seconds}s max)</strong></div>
                  <div><span>Hosted OpenAI-Compatible Provider</span><strong>{systemInfo.openai_configured ? "Configured" : "Not configured"}</strong></div>
                  <div><span>Tavily Web Search</span><strong>{systemInfo.tavily_configured ? "Configured" : "Fallback (DuckDuckGo HTML)"}</strong></div>
                  <div><span>Authentication</span><strong>{systemInfo.auth_required ? "Required (JWT)" : "Optional (Local Dev)"}</strong></div>
                  <div><span>API Rate Limiting</span><strong>{systemInfo.rate_limit_enabled ? "Enabled" : "Disabled"}</strong></div>
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {authModalOpen && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Sign in to AETHER">
          <div className="modal-card">
            <div className="kb-tabs">
              <button className={authMode === "login" ? "active" : ""} onClick={() => { setAuthMode("login"); setAuthError(""); }}>
                Sign In
              </button>
              <button className={authMode === "register" ? "active" : ""} onClick={() => { setAuthMode("register"); setAuthError(""); }}>
                Create Account
              </button>
            </div>
            <form className="mem-form" onSubmit={submitAuth}>
              {authMode === "register" && (
                <input
                  type="text"
                  value={authName}
                  onChange={(e) => setAuthName(e.target.value)}
                  placeholder="Display name"
                  required
                />
              )}
              <input
                type="email"
                value={authEmail}
                onChange={(e) => setAuthEmail(e.target.value)}
                placeholder="Email address"
                required
              />
              <input
                type="password"
                value={authPassword}
                onChange={(e) => setAuthPassword(e.target.value)}
                placeholder="Password (min 8 chars)"
                minLength={authMode === "register" ? 8 : 1}
                required
              />
              {authError && <div className="error-banner" style={{ margin: "4px 0" }}>{authError}</div>}
              <div className="studio-controls" style={{ borderTop: 0, paddingTop: 6 }}>
                {!systemInfo?.auth_required && (
                  <button type="button" className="icon-mini" onClick={() => setAuthModalOpen(false)}>
                    Continue local
                  </button>
                )}
                <button className="run-button" type="submit" disabled={authBusy} style={{ marginLeft: "auto" }}>
                  {authBusy ? <span className="spinner" /> : <Lock size={14} />}
                  {authMode === "register" ? "Create Account" : "Sign In"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </main>
  );
}
