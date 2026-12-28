"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { apiFetchWithAuth, clearAccessToken, getAccessToken, refreshAccessToken, safeReadJson, setAccessToken } from "./lib/authToken";
import {
  Activity,
  AlertCircle,
  ArrowUp,
  BarChart3,
  Bot,
  BrainCircuit,
  CheckCircle2,
  Clock,
  Cpu,
  Database,
  ExternalLink,
  FileText,
  FolderOpen,
  LayoutDashboard,
  ListChecks,
  Lock,
  LogOut,
  Menu,
  Mic,
  Network,
  Play,
  Plug,
  Plus,
  Search,
  Settings2,
  Sparkles,
  Trash2,
  Upload,
  Workflow,
  Zap,
} from "lucide-react";

import { MotionConfig, motion } from "framer-motion";
import VoicePanel from "./components/VoicePanel";
import AuthLanding from "./components/AuthLanding";
import {
  AnimatedCounter,
  DASH_EXPO_OUT,
  DashboardSkeletonCards,
  LivePipelineStrip,
} from "./components/DashboardMotion";

type View =
  | "dashboard"
  | "talk"
  | "chat"
  | "agents"
  | "tasks"
  | "research"
  | "knowledge"
  | "documents"
  | "memory"
  | "graph"
  | "models"
  | "automation"
  | "integrations"
  | "analytics"
  | "settings";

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
  status: "queued" | "running" | "completed" | "failed" | "budget_exceeded" | "cancelled";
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
  payload_json?: string | null;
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
type Workspace = {
  id: string;
  name: string;
  role: string;
};
type ProviderCatalogItem = {
  id: string;
  name: string;
  protocol: string;
  default_base_url: string;
  default_model: string;
  requires_api_key: boolean;
  local_only: boolean;
};
type ProviderConfigItem = {
  id: string;
  provider: string;
  display_name: string;
  base_url: string;
  masked_key: string | null;
  default_model: string;
  enabled: boolean;
  is_default: boolean;
  last_status: string | null;
  last_latency_ms: number | null;
  last_error: string | null;
};
type WorkflowItem = {
  id: string;
  name: string;
  description: string | null;
  trigger_type: string;
  steps_json: string;
  requires_approval: boolean;
  enabled: boolean;
};
type WorkflowRunItem = {
  id: string;
  workflow_id: string;
  status: string;
  logs_json: string;
  created_at: string;
};
type IntegrationItem = {
  id: string;
  name: string;
  category: string;
  status: string;
  description: string;
};

// Same-origin relative path proxies REST calls through Next.js rewrites so the
// HttpOnly refresh cookie is first-party. Direct backend origin is kept only for
// WebSockets and long-lived SSE streams (Next.js rewrites do not proxy WebSockets).
const API = "";
const BACKEND_ORIGIN = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").trim().replace(/\/$/, "");

const VIEW_LABELS: Record<View, string> = {
  dashboard: "Dashboard",
  talk: "Talk",
  chat: "AI Workspace",
  agents: "Agents",
  tasks: "Tasks",
  research: "Research Studio",
  knowledge: "Knowledge Base",
  documents: "Documents",
  memory: "Memory",
  graph: "Knowledge Graph",
  models: "Model Hub",
  automation: "Automation Studio",
  integrations: "Integrations",
  analytics: "Analytics",
  settings: "Settings",
};

function parsePlan(planJson: string | null): PlanStep[] {
  if (!planJson) return [];
  try {
    const parsed = JSON.parse(planJson);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function parseStringArray(raw: string | null): string[] {
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.map(String) : [];
  } catch {
    return [];
  }
}

export default function Home() {
  const [dark, setDark] = useState(true);
  const [view, setView] = useState<View>("dashboard");
  const [sidebarOpen, setSidebarOpen] = useState(true);

  useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth <= 760) {
      setSidebarOpen(false);
    }
  }, []);

  const navigateTo = useCallback((next: View) => {
    setView(next);
    if (typeof window !== "undefined" && window.innerWidth <= 760) {
      setSidebarOpen(false);
    }
  }, []);

  // Auth state (immediate login gate; zero guest bypass)
  const [authChecked, setAuthChecked] = useState(false);
  const [currentUser, setCurrentUser] = useState<AuthUser | null>(null);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authName, setAuthName] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState("");

  // Models
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [selectedModel, setSelectedModel] = useState<string>("");

  // Chat state
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [trialStatus, setTrialStatus] = useState<{
    enabled: boolean;
    model: string;
    daily_limit: number;
    used_today: number;
    remaining_today: number;
    global_daily_limit: number;
    global_remaining_today: number;
    has_own_gemini_key: boolean;
  } | null>(null);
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

  // Knowledge Base / Documents state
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
  const [memBusy, setMemBusy] = useState(false);
  const [memError, setMemError] = useState("");

  // Knowledge Graph, Analytics & Settings state
  const [graphNodes, setGraphNodes] = useState<GraphNode[]>([]);
  const [graphEdges, setGraphEdges] = useState<GraphEdge[]>([]);
  const [graphDocId, setGraphDocId] = useState("");
  const [graphBusy, setGraphBusy] = useState(false);
  const [graphMsg, setGraphMsg] = useState("");
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [systemInfo, setSystemInfo] = useState<SystemInfo | null>(null);

  // Model Hub (BYOK) state
  const [providerCatalog, setProviderCatalog] = useState<ProviderCatalogItem[]>([]);
  const [providerConfigs, setProviderConfigs] = useState<ProviderConfigItem[]>([]);
  const [newProviderId, setNewProviderId] = useState("gemini");
  const [newProviderKey, setNewProviderKey] = useState("");
  const [newProviderModel, setNewProviderModel] = useState("");
  const [providerBusy, setProviderBusy] = useState(false);
  const [providerMsg, setProviderMsg] = useState("");

  // Automation & Integrations state
  const [workflows, setWorkflows] = useState<WorkflowItem[]>([]);
  const [workflowRuns, setWorkflowRuns] = useState<WorkflowRunItem[]>([]);
  const [selectedWfId, setSelectedWfId] = useState<string | null>(null);
  const [wfName, setWfName] = useState("");
  const [wfStepsText, setWfStepsText] = useState("");
  const [wfRequireApproval, setWfRequireApproval] = useState(true);
  const [integrations, setIntegrations] = useState<IntegrationItem[]>([]);

  const apiFetch = useCallback(async (path: string, init: RequestInit = {}, allowRefresh = true): Promise<Response> => {
    return apiFetchWithAuth(path, init, {
      apiBase: API,
      allowRefresh,
      onUser: (user) => setCurrentUser(user),
    });
  }, []);

  const loadModels = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/models");
      if (!res.ok) return;
      const data = await res.json();
      setModels(data.models || []);
      setSelectedModel((prev) => prev || data.default_model || data.models?.[0]?.id || "");
    } catch {
      /* API offline */
    }
  }, [apiFetch]);

  const loadWorkspaces = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/workspaces");
      if (res.ok) setWorkspaces(await res.json());
    } catch {
      /* API offline */
    }
  }, [apiFetch]);

  const loadConversations = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/conversations");
      if (res.ok) setConversations(await res.json());
    } catch {
      /* API offline */
    }
  }, [apiFetch]);

  const loadAgentTasks = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/agents/tasks");
      if (res.ok) setAgentTasks(await res.json());
    } catch {
      /* API offline */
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
      if (eRes.ok) setTaskEvents(await eRes.json());
    } catch {
      /* Transient poll error */
    }
  }, [apiFetch]);

  const loadDocuments = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/documents");
      if (res.ok) setDocuments(await res.json());
    } catch {
      /* API offline */
    }
  }, [apiFetch]);

  const loadResearchRuns = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/research/runs");
      if (res.ok) setResearchRuns(await res.json());
    } catch {
      /* API offline */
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
      /* Transient poll error */
    }
  }, [apiFetch]);

  const loadMemories = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/memory");
      if (res.ok) setMemories(await res.json());
    } catch {
      /* API offline */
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
      /* API offline */
    }
  }, [apiFetch]);

  const loadAnalytics = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/analytics");
      if (res.ok) setAnalytics(await res.json());
    } catch {
      /* API offline */
    }
  }, [apiFetch]);

  const loadSystemInfo = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/system/info");
      if (res.ok) setSystemInfo(await res.json());
    } catch {
      /* API offline */
    }
  }, [apiFetch]);

  const loadProviders = useCallback(async () => {
    try {
      const [catRes, cfgRes] = await Promise.all([
        apiFetch("/api/v1/providers/catalog"),
        apiFetch("/api/v1/providers"),
      ]);
      if (catRes.ok) setProviderCatalog(await catRes.json());
      if (cfgRes.ok) setProviderConfigs(await cfgRes.json());
    } catch {
      /* API offline */
    }
  }, [apiFetch]);

  const loadWorkflows = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/workflows");
      if (res.ok) setWorkflows(await res.json());
    } catch {
      /* API offline */
    }
  }, [apiFetch]);

  const loadWorkflowRuns = useCallback(async (wfId: string) => {
    try {
      setSelectedWfId(wfId);
      const res = await apiFetch(`/api/v1/workflows/${wfId}/runs`);
      if (res.ok) setWorkflowRuns(await res.json());
    } catch {
      /* API offline */
    }
  }, [apiFetch]);

  const loadIntegrations = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/integrations/registry");
      if (res.ok) setIntegrations(await res.json());
    } catch {
      /* API offline */
    }
  }, [apiFetch]);

  const loadMe = useCallback(async () => {
    try {
      if (!getAccessToken()) {
        // Restore session silently from the first-party HttpOnly refresh cookie.
        const refreshed = await refreshAccessToken(API);
        if (!refreshed) {
          setCurrentUser(null);
          return;
        }
        setCurrentUser(refreshed.user);
      }
      const res = await apiFetch("/api/v1/auth/me");
      if (res.ok) {
        const user: AuthUser = await res.json();
        setCurrentUser(user.is_authenticated ? user : null);
      } else {
        clearAccessToken();
        setCurrentUser(null);
      }
    } catch {
      clearAccessToken();
      setCurrentUser(null);
    } finally {
      setAuthChecked(true);
    }
  }, [apiFetch]);

  useEffect(() => {
    loadMe();
  }, [loadMe]);

  useEffect(() => {
    if (!currentUser?.is_authenticated) return;
    loadWorkspaces();
    loadModels();
    loadConversations();
    loadTrialStatus();
    loadAgentTasks();
    loadDocuments();
    loadResearchRuns();
    loadMemories();
    loadGraph();
    loadAnalytics();
    loadSystemInfo();
    loadProviders();
  }, [
    currentUser,
    loadWorkspaces,
    loadModels,
    loadConversations,
    loadAgentTasks,
    loadDocuments,
    loadResearchRuns,
    loadMemories,
    loadGraph,
    loadAnalytics,
    loadSystemInfo,
    loadProviders,
  ]);

  useEffect(() => {
    if (!activeTask || (activeTask.status !== "queued" && activeTask.status !== "running")) return;
    const timer = setInterval(() => loadTaskDetail(activeTask.id), 1500);
    return () => clearInterval(timer);
  }, [activeTask, loadTaskDetail]);

  useEffect(() => {
    if (!activeRun || (activeRun.status !== "queued" && activeRun.status !== "running")) return;
    const timer = setInterval(() => loadRunDetail(activeRun.id), 1800);
    return () => clearInterval(timer);
  }, [activeRun, loadRunDetail]);

  function newChat() {
    navigateTo("chat");
    setConversationId(null);
    setMessages([]);
    setError("");
  }

  async function selectConversation(id: string) {
    navigateTo("chat");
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
    const res = await apiFetch(`/api/v1/conversations/${id}`, { method: "DELETE" });
    if (!res.ok) return;
    if (conversationId === id) {
      setConversationId(null);
      setMessages([]);
    }
    await loadConversations();
  }

  async function loadTrialStatus() {
    try {
      const res = await apiFetch("/api/v1/chat/trial-status");
      if (res.ok) setTrialStatus(await res.json());
    } catch {
      /* Ignore transient error */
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
      const { data, rawText } = await safeReadJson<{
        detail?: string;
        conversation_id?: string;
        message?: { id: string; content: string };
      }>(res);
      if (!res.ok || !data?.message || !data?.conversation_id) {
        throw new Error(
          data?.detail ||
            (rawText ? rawText.slice(0, 180) : `The request failed (HTTP ${res.status}).`)
        );
      }
      setConversationId(data.conversation_id);
      setMessages((prev) => [...prev, { id: data.message!.id, role: "assistant", content: data.message!.content }]);
      await Promise.all([loadConversations(), loadTrialStatus()]);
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
        body: JSON.stringify({ goal: text, model: selectedModel || undefined, max_iterations: maxIterations }),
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

  async function cancelTask(taskId: string) {
    const res = await apiFetch(`/api/v1/agents/tasks/${taskId}/cancel`, { method: "POST" });
    if (res.ok) await loadTaskDetail(taskId);
  }

  async function retryTask(taskId: string) {
    const res = await apiFetch(`/api/v1/agents/tasks/${taskId}/retry`, { method: "POST" });
    if (res.ok) {
      const created: AgentTask = await res.json();
      setActiveTask(created);
      setTaskEvents([]);
      await loadAgentTasks();
    }
  }

  async function approveTask(taskId: string) {
    const res = await apiFetch(`/api/v1/agents/tasks/${taskId}/approve`, { method: "POST" });
    if (res.ok) await loadTaskDetail(taskId);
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
      await loadAnalytics();
    } catch (e) {
      setKbError(e instanceof Error ? e.message : "Could not upload document.");
    } finally {
      setUploading(false);
    }
  }

  async function deleteDocument(id: string) {
    const res = await apiFetch(`/api/v1/documents/${id}`, { method: "DELETE" });
    if (res.ok) {
      await loadDocuments();
      await loadAnalytics();
    }
  }

  async function runKnowledgeQuery(e: FormEvent) {
    e.preventDefault();
    const text = kbQuery.trim();
    if (text.length < 2 || kbBusy) return;
    setKbBusy(true);
    setKbError("");
    try {
      const path = kbMode === "ask" ? "/api/v1/knowledge/ask" : "/api/v1/knowledge/search";
      const body =
        kbMode === "ask"
          ? { question: text, top_k: 5, model: selectedModel || undefined }
          : { query: text, top_k: 5 };
      const res = await apiFetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Knowledge query failed.");
      if (kbMode === "ask") {
        setKbAnswer(data);
        setKbResults(data.sources || []);
      } else {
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
        body: JSON.stringify({ question: text, include_knowledge_base: includeKB, model: selectedModel || undefined }),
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
    if (memTopic.trim().length < 2 || memContent.trim().length < 3 || memBusy) return;
    setMemBusy(true);
    setMemError("");
    try {
      const res = await apiFetch("/api/v1/memory", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ topic: memTopic.trim(), content: memContent.trim() }),
      });
      const { data, rawText } = await safeReadJson<{ detail?: string }>(res);
      if (!res.ok) {
        throw new Error(data?.detail || (rawText ? rawText.slice(0, 180) : `Failed to save memory (HTTP ${res.status}).`));
      }
      setMemTopic("");
      setMemContent("");
      await loadMemories();
      await loadAnalytics();
    } catch (err) {
      setMemError(err instanceof Error ? err.message : "Could not save memory note.");
    } finally {
      setMemBusy(false);
    }
  }

  async function removeMemoryNote(id: string) {
    setMemError("");
    try {
      const res = await apiFetch(`/api/v1/memory/${id}`, { method: "DELETE" });
      if (!res.ok) {
        const { data, rawText } = await safeReadJson<{ detail?: string }>(res);
        throw new Error(data?.detail || (rawText ? rawText.slice(0, 180) : `Failed to delete memory (HTTP ${res.status}).`));
      }
      await loadMemories();
      await loadAnalytics();
    } catch (err) {
      setMemError(err instanceof Error ? err.message : "Could not delete memory note.");
    }
  }

  async function saveProviderConfig(e: FormEvent) {
    e.preventDefault();
    setProviderBusy(true);
    setProviderMsg("");
    try {
      const res = await apiFetch("/api/v1/providers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider: newProviderId,
          api_key: newProviderKey.trim() || undefined,
          default_model: newProviderModel.trim() || undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not save provider.");
      setNewProviderKey("");
      setNewProviderModel("");
      setProviderMsg(`Saved ${data.display_name} (${data.masked_key || "no key required"}).`);
      await loadProviders();
    } catch (err) {
      setProviderMsg(err instanceof Error ? err.message : "Failed to save provider.");
    } finally {
      setProviderBusy(false);
    }
  }

  async function testProvider(id: string) {
    setProviderMsg("Testing connection...");
    const res = await apiFetch(`/api/v1/providers/${id}/test`, { method: "POST" });
    const data = await res.json();
    if (res.ok) {
      setProviderMsg(
        data.ok
          ? `Connection OK (${data.latency_ms} ms, ${data.models?.length || 0} models found).`
          : `Connection failed: ${data.error}`
      );
      await loadProviders();
    }
  }

  async function deleteProvider(id: string) {
    const res = await apiFetch(`/api/v1/providers/${id}`, { method: "DELETE" });
    if (res.ok) {
      setProviderMsg("Provider credentials removed.");
      await loadProviders();
    }
  }

  async function createWorkflow(e: FormEvent) {
    e.preventDefault();
    if (wfName.trim().length < 2) return;
    const steps = wfStepsText.split("\n").map((s) => s.trim()).filter(Boolean);
    const res = await apiFetch("/api/v1/workflows", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: wfName.trim(),
        trigger_type: "manual",
        steps,
        requires_approval: wfRequireApproval,
      }),
    });
    if (res.ok) {
      setWfName("");
      setWfStepsText("");
      await loadWorkflows();
    }
  }

  async function runWorkflow(wfId: string) {
    const res = await apiFetch(`/api/v1/workflows/${wfId}/run`, { method: "POST" });
    if (res.ok) await loadWorkflowRuns(wfId);
  }

  async function approveWorkflowRun(runId: string) {
    const res = await apiFetch(`/api/v1/workflows/runs/${runId}/approve`, { method: "POST" });
    if (res.ok && selectedWfId) await loadWorkflowRuns(selectedWfId);
  }

  async function deleteWorkflow(wfId: string) {
    const res = await apiFetch(`/api/v1/workflows/${wfId}`, { method: "DELETE" });
    if (res.ok) {
      if (selectedWfId === wfId) {
        setSelectedWfId(null);
        setWorkflowRuns([]);
      }
      await loadWorkflows();
    }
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
      const { data, rawText } = await safeReadJson<{
        detail?: string;
        added_entities?: number;
        added_relations?: number;
      }>(res);
      if (!res.ok) {
        throw new Error(data?.detail || (rawText ? rawText.slice(0, 180) : `Extraction failed (HTTP ${res.status}).`));
      }
      setGraphMsg(`Added ${data?.added_entities ?? 0} entities and ${data?.added_relations ?? 0} relations.`);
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
        credentials: "include",
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Authentication failed.");
      setAccessToken(data.access_token);
      setCurrentUser(data.user);
      setAuthPassword("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setAuthBusy(false);
    }
  }

  async function signOut() {
    try {
      await fetch(`${API}/api/v1/auth/logout`, {
        method: "POST",
        credentials: "include",
      });
    } catch {
      /* Clear local credentials regardless */
    }
    clearAccessToken();
    setCurrentUser(null);
    setWorkspaces([]);
    setConversations([]);
    setMessages([]);
    setAgentTasks([]);
    setDocuments([]);
    setResearchRuns([]);
    setMemories([]);
    setGraphNodes([]);
    setGraphEdges([]);
  }

  const activePlan = parsePlan(activeTask?.plan_json ?? null);
  const runningTasksCount = agentTasks.filter((t) => t.status === "running" || t.status === "queued").length;
  const geminiOnline = Boolean(systemInfo?.openai_configured || models.some((m) => m.id.toLowerCase().includes("gemini")));
  const qwenOnline = models.some((m) => m.local && m.id.toLowerCase().includes("qwen"));
  const activeWorkspace = workspaces[0];

  if (!authChecked) {
    return (
      <main className={dark ? "shell dark" : "shell light"}>
        <div className="auth-screen">
          <div style={{ display: "flex", alignItems: "center", gap: 10, color: "var(--muted)", fontSize: 13 }}>
            <span className="spinner" /> Checking session...
          </div>
        </div>
      </main>
    );
  }

  if (!currentUser?.is_authenticated) {
    return (
      <AuthLanding
        authMode={authMode}
        setAuthMode={setAuthMode}
        authName={authName}
        setAuthName={setAuthName}
        authEmail={authEmail}
        setAuthEmail={setAuthEmail}
        authPassword={authPassword}
        setAuthPassword={setAuthPassword}
        authError={authError}
        setAuthError={setAuthError}
        authBusy={authBusy}
        onSubmit={submitAuth}
      />
    );
  }

  return (
    <MotionConfig reducedMotion="user">
    <main className={dark ? "shell dark" : "shell light"}>
      {sidebarOpen && <div className="sidebar-backdrop" onClick={() => setSidebarOpen(false)} aria-hidden="true" />}
      <aside className={`sidebar ${sidebarOpen ? "" : "collapsed"}`}>
        <div className="brand">
          <div className="brand-mark"><BrainCircuit size={16} /></div>
          <span>AETHER</span>
          <span className="brand-version">0.6</span>
        </div>

        <div className="nav-group">
          <div className="nav-label">Platform</div>
          <button className={`nav-item ${view === "dashboard" ? "active" : ""}`} onClick={() => { navigateTo("dashboard"); loadAnalytics(); loadModels(); }}>
            <LayoutDashboard size={15} /> Dashboard
          </button>
          <button className={`nav-item ${view === "talk" ? "active" : ""}`} onClick={() => navigateTo("talk")}>
            <Mic size={15} /> Talk
          </button>
          <button className={`nav-item ${view === "chat" ? "active" : ""}`} onClick={() => navigateTo("chat")}>
            <Bot size={15} /> AI Workspace
          </button>
          <button className={`nav-item ${view === "agents" ? "active" : ""}`} onClick={() => { navigateTo("agents"); loadAgentTasks(); }}>
            <Workflow size={15} /> Agents
          </button>
          <button className={`nav-item ${view === "tasks" ? "active" : ""}`} onClick={() => { navigateTo("tasks"); loadAgentTasks(); }}>
            <ListChecks size={15} /> Tasks
          </button>
          <button className={`nav-item ${view === "research" ? "active" : ""}`} onClick={() => { navigateTo("research"); loadResearchRuns(); loadMemories(); }}>
            <Search size={15} /> Research Studio
          </button>
        </div>

        <div className="nav-group">
          <div className="nav-label">Intelligence</div>
          <button className={`nav-item ${view === "knowledge" ? "active" : ""}`} onClick={() => { navigateTo("knowledge"); loadDocuments(); }}>
            <Database size={15} /> Knowledge Base
          </button>
          <button className={`nav-item ${view === "documents" ? "active" : ""}`} onClick={() => { navigateTo("documents"); loadDocuments(); }}>
            <FolderOpen size={15} /> Documents
          </button>
          <button className={`nav-item ${view === "memory" ? "active" : ""}`} onClick={() => { navigateTo("memory"); loadMemories(); }}>
            <Sparkles size={15} /> Memory
          </button>
          <button className={`nav-item ${view === "graph" ? "active" : ""}`} onClick={() => { navigateTo("graph"); loadGraph(); loadDocuments(); }}>
            <Network size={15} /> Knowledge Graph
          </button>
        </div>

        <div className="nav-group">
          <div className="nav-label">System</div>
          <button className={`nav-item ${view === "models" ? "active" : ""}`} onClick={() => { navigateTo("models"); loadModels(); loadSystemInfo(); loadProviders(); }}>
            <Cpu size={15} /> Model Hub
          </button>
          <button className={`nav-item ${view === "automation" ? "active" : ""}`} onClick={() => { navigateTo("automation"); loadWorkflows(); }}>
            <Zap size={15} /> Automation Studio
          </button>
          <button className={`nav-item ${view === "integrations" ? "active" : ""}`} onClick={() => { navigateTo("integrations"); loadIntegrations(); }}>
            <Plug size={15} /> Integrations
          </button>
          <button className={`nav-item ${view === "analytics" ? "active" : ""}`} onClick={() => { navigateTo("analytics"); loadAnalytics(); }}>
            <BarChart3 size={15} /> Analytics
          </button>
          <button className={`nav-item ${view === "settings" ? "active" : ""}`} onClick={() => { navigateTo("settings"); loadSystemInfo(); }}>
            <Settings2 size={15} /> Settings
          </button>
        </div>

        <div className="history-head">
          <span className="nav-label">Recent Chats</span>
          <button onClick={loadConversations} aria-label="Refresh chats"><Activity size={13} /></button>
        </div>
        <div className="history-list">
          {conversations.map((c) => (
            <div key={c.id} className={`history-row ${conversationId === c.id && view === "chat" ? "selected" : ""}`}>
              <button className="history-item" onClick={() => selectConversation(c.id)}>{c.title}</button>
              <button className="history-del" onClick={() => deleteConversation(c.id)} aria-label={`Delete ${c.title}`}>
                <Trash2 size={12} />
              </button>
            </div>
          ))}
          {conversations.length === 0 && <p className="empty-history">No conversations yet.</p>}
        </div>

        <div className="sidebar-bottom">
          <div className="profile">
            <div className="avatar">{(currentUser.display_name || "A")[0].toUpperCase()}</div>
            <div style={{ minWidth: 0, flex: 1 }}>
              <strong>{currentUser.display_name}</strong>
              <small>{currentUser.email}</small>
            </div>
            <button className="icon-mini" onClick={signOut} title="Sign out" aria-label="Sign out">
              <LogOut size={14} />
            </button>
          </div>
        </div>
      </aside>

      <section className="main-panel">
        <header className="topbar">
          <div className="top-left">
            <button className="icon-button mobile-menu" onClick={() => setSidebarOpen(!sidebarOpen)} aria-label="Toggle sidebar">
              <Menu size={16} />
            </button>
            <span className="crumb">{activeWorkspace ? activeWorkspace.name : "Workspace"}</span>
            <span className="slash">/</span>
            <strong>{VIEW_LABELS[view]}</strong>
          </div>

          <div className="top-actions">
            <span className="provider-chip hide-md" title="Local Ollama Qwen status (local development only)">
              <span className={`status-dot ${qwenOnline ? "online" : "warn"}`} />
              Qwen
            </span>
            {runningTasksCount > 0 && (
              <span className="provider-chip">
                <span className="status-dot warn" />
                {runningTasksCount} active
              </span>
            )}
          </div>
        </header>

        {view === "dashboard" && (
          <motion.div
            key="dashboard-view"
            className="studio-area"
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, ease: DASH_EXPO_OUT }}
          >
            <div className="studio-header">
              <div>
                <div className="eyebrow">AETHER OPERATING OVERVIEW</div>
                <h2>Dashboard</h2>
                <p>Live workspace telemetry pulled directly from your authenticated database session.</p>
              </div>
            </div>

            <LivePipelineStrip
              isRunning={runningTasksCount > 0}
              activeStageIndex={runningTasksCount > 0 ? 1 : 0}
            />

            {!analytics ? (
              <DashboardSkeletonCards />
            ) : (
              <div className="kpi-grid">
                {[
                  {
                    label: "Conversations",
                    value: analytics.conversations ?? 0,
                    sub: `${analytics.messages ?? 0} total messages`,
                  },
                  {
                    label: "Agent Tasks",
                    value: analytics.agent_tasks_total ?? 0,
                    sub: `${analytics.agent_tasks_completed ?? 0} completed · ${runningTasksCount} active`,
                  },
                  {
                    label: "Tokens Used",
                    value: analytics.agent_total_tokens ?? 0,
                    sub: analytics.agent_avg_duration_ms
                      ? `Avg ${(analytics.agent_avg_duration_ms / 1000).toFixed(1)}s / task`
                      : "No completed tasks yet",
                  },
                  {
                    label: "Documents & RAG",
                    value: analytics.documents ?? 0,
                    sub: `${analytics.document_chunks ?? 0} indexed chunks`,
                  },
                  {
                    label: "Research Runs",
                    value: analytics.research_runs ?? 0,
                    sub: `${analytics.claims_supported ?? 0} supported claims`,
                  },
                  {
                    label: "Knowledge Graph",
                    value: analytics.knowledge_entities ?? 0,
                    sub: `${analytics.knowledge_relations ?? 0} relations · ${analytics.memory_notes ?? 0} memories`,
                  },
                ].map((kpi, idx) => (
                  <motion.div
                    key={kpi.label}
                    className="kpi-card ae-dash-card"
                    initial={{ opacity: 0, y: 14 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.4, delay: idx * 0.05, ease: DASH_EXPO_OUT }}
                    whileHover={{ y: -3 }}
                  >
                    <span>{kpi.label}</span>
                    <strong><AnimatedCounter value={kpi.value} /></strong>
                    <small>{kpi.sub}</small>
                  </motion.div>
                ))}
              </div>
            )}

            <div className="ae-dash-features">
              <div className="card-head" style={{ marginBottom: 12 }}>
                <h3>Features</h3>
                <span className="task-meta">Jump into any live workspace module</span>
              </div>
              <div className="ae-dash-feature-grid">
                {[
                  { icon: Mic, title: "Talk (Gemini Live)", desc: "Push-to-Talk, Hands-Free & barge-in", action: () => navigateTo("talk") },
                  { icon: Bot, title: "AI Workspace", desc: "Persistent chat with BYOK & 50/day trial", action: () => navigateTo("chat") },
                  { icon: Sparkles, title: "6-Agent Studio", desc: "LangGraph Plan → Execute → Validate → Remember", action: () => navigateTo("agents") },
                  { icon: Database, title: "Knowledge Base", desc: "Hybrid FAISS + BM25 RAG with citations", action: () => navigateTo("knowledge") },
                  { icon: Search, title: "Research Studio", desc: "Web search + claim verification", action: () => navigateTo("research") },
                  { icon: Network, title: "Knowledge Graph", desc: "Extracted entities & relations", action: () => navigateTo("graph") },
                  { icon: Zap, title: "Model Hub (BYOK)", desc: "Encrypted per-user provider keys", action: () => navigateTo("models") },
                  { icon: Workflow, title: "3D Core Stage", desc: "Live /stage view with 2D fallback", action: () => { window.location.href = "/stage"; } },
                ].map((feat, idx) => {
                  const Icon = feat.icon;
                  return (
                    <motion.button
                      key={feat.title}
                      type="button"
                      className="ae-dash-feature-card"
                      onClick={feat.action}
                      initial={{ opacity: 0, y: 12 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ duration: 0.36, delay: 0.12 + idx * 0.04, ease: DASH_EXPO_OUT }}
                      whileHover={{ y: -3 }}
                    >
                      <span className="ae-dash-feature-icon"><Icon size={16} /></span>
                      <strong>{feat.title}</strong>
                      <small>{feat.desc}</small>
                    </motion.button>
                  );
                })}
              </div>
            </div>

            <div className="dash-two-col">
              <motion.div
                className="studio-card ae-dash-card"
                initial={{ opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.42, delay: 0.25, ease: DASH_EXPO_OUT }}
              >
                <div className="card-head">
                  <h3>Model Availability</h3>
                  <button className="icon-mini" onClick={() => setView("models")}>Open</button>
                </div>
                <div className="settings-list">
                  <div><span>Default Active Model</span><strong>{systemInfo?.default_model || selectedModel || "none"}</strong></div>
                  <div><span>Google Gemini (Cloud)</span><strong>{geminiOnline ? "Configured" : "Not configured"}</strong></div>
                  <div><span>Qwen / Ollama (Local)</span><strong>{qwenOnline ? "Online (local)" : "Unavailable"}</strong></div>
                  <div><span>Database Backend</span><strong>{systemInfo?.database_backend || "—"}</strong></div>
                  <div><span>Auth & Rate Limiting</span><strong>{systemInfo?.auth_required ? "Mandatory" : "Optional"} · {systemInfo?.rate_limit_enabled ? "On" : "Off"}</strong></div>
                </div>
              </motion.div>

              <motion.div
                className="studio-card ae-dash-card"
                initial={{ opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.42, delay: 0.32, ease: DASH_EXPO_OUT }}
              >
                <div className="card-head">
                  <h3>Recent Agent Tasks</h3>
                  <button className="icon-mini" onClick={() => setView("agents")}>View all</button>
                </div>
                {agentTasks.length === 0 ? (
                  <p className="muted-copy">No agent tasks run yet. Launch one from Agents or Tasks.</p>
                ) : (
                  <div className="task-list">
                    {agentTasks.slice(0, 4).map((t) => (
                      <button
                        key={t.id}
                        className="task-item"
                        onClick={() => { setView("agents"); loadTaskDetail(t.id); }}
                      >
                        <div className="task-item-top">
                          <span className={`badge ${t.status}`}>{t.status.replace("_", " ")}</span>
                          <span className="task-meta">{t.model}</span>
                        </div>
                        <div className="task-goal">{t.goal}</div>
                      </button>
                    ))}
                  </div>
                )}
              </motion.div>
            </div>
          </motion.div>
        )}

        {view === "talk" && <VoicePanel apiBase={BACKEND_ORIGIN} apiFetch={apiFetch} />}

        {view === "chat" && (
          <div className="chat-area">
            {messages.length === 0 ? (
              <div className="welcome">
                <div className="welcome-orb"><Sparkles size={20} /></div>
                <div className="eyebrow">AETHER AI WORKSPACE</div>
                <h1>Think clearly.<br /><span>Execute autonomously.</span></h1>
                <p>Select any connected model from the top bar, ask questions, or launch multi-agent workflows.</p>
                <div className="suggestions">
                  {[
                    "Design a multi-agent research workflow",
                    "Compare Gemini 2.5 Flash and Qwen 3.5 4B",
                    "Outline a secure FastAPI auth architecture",
                    "Explain hybrid BM25 + FAISS retrieval",
                  ].map((s) => (
                    <button key={s} onClick={() => setInput(s)}>{s}</button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="messages">
                {messages.map((m) => (
                  <div key={m.id} className={`message ${m.role}`}>
                    <div className="message-avatar">{m.role === "assistant" ? <BrainCircuit size={14} /> : "Y"}</div>
                    <div className="message-body">
                      <div className="message-name">{m.role === "assistant" ? "AETHER" : currentUser.display_name}</div>
                      <div className="message-content">{m.content}</div>
                    </div>
                  </div>
                ))}
                {busy && (
                  <div className="message assistant">
                    <div className="message-avatar"><BrainCircuit size={14} /></div>
                    <div className="message-body">
                      <div className="message-name">AETHER</div>
                      <div className="typing"><i /><i /><i /></div>
                    </div>
                  </div>
                )}
              </div>
            )}
            {error && <div className="error-banner">{error}</div>}
            {trialStatus && trialStatus.enabled && !trialStatus.has_own_gemini_key && (
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 10,
                  margin: "0 20px 8px",
                  padding: "8px 12px",
                  borderRadius: 10,
                  border: "1px solid var(--border)",
                  background: "var(--surface-2)",
                  fontSize: 12,
                }}
              >
                {trialStatus.remaining_today > 0 && trialStatus.global_remaining_today > 0 ? (
                  <span>
                    Free trial (<code>gemini-3.5-flash</code>):{" "}
                    <strong>
                      {trialStatus.remaining_today}/{trialStatus.daily_limit}
                    </strong>{" "}
                    messages left today.
                  </span>
                ) : (
                  <span>
                    Free trial limit reached. Add your own Gemini API key in <strong>Model Hub</strong> to continue.
                  </span>
                )}
                <button
                  type="button"
                  className="icon-mini"
                  onClick={() => navigateTo("models")}
                  style={{ whiteSpace: "nowrap" }}
                >
                  {trialStatus.remaining_today > 0 && trialStatus.global_remaining_today > 0
                    ? "Add Own Key"
                    : "Open Model Hub"}
                </button>
              </div>
            )}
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
                  <div className="composer-hint">Model: {selectedModel || "default"} · Verify important information.</div>
                  <button className="send-button" type="submit" disabled={!input.trim() || busy} aria-label="Send message">
                    {busy ? <span className="spinner" /> : <ArrowUp size={15} />}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {view === "agents" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">AGENT ROSTER &amp; CAPABILITIES</div>
                <h2>Agents</h2>
                <p>Six specialized LangGraph agents collaborating on every autonomous run. Free trial included on Gemini 3.5 Flash.</p>
              </div>
              <button className="run-button" onClick={() => { navigateTo("tasks"); loadAgentTasks(); }}>
                <Play size={13} /> Open Task Studio
              </button>
            </div>
            {trialStatus?.enabled && !trialStatus.has_own_gemini_key && (
              <div className="studio-card" style={{ marginBottom: 14 }}>
                <div className="card-head">
                  <h3>Free Trial Allowance</h3>
                  <span className="task-meta">{trialStatus.remaining_today}/{trialStatus.daily_limit} remaining today</span>
                </div>
                <p className="muted-copy">Shared daily Gemini 3.5 Flash allowance across Chat, Agents, Research, and Knowledge Graph. Add your own key in Model Hub for unlimited usage.</p>
              </div>
            )}
            <div className="studio-grid">
              {[
                { name: "Planner", role: "Decomposes goals into 2–4 bounded, actionable steps.", tools: "None (planning only)" },
                { name: "Supervisor", role: "Routes execution steps and enforces time/iteration budgets.", tools: "Budget & loop control" },
                { name: "Executor", role: "Runs each step with untrusted-data framing and citations.", tools: "kb_search, web_search" },
                { name: "Analyzer", role: "Checks outputs for strengths, gaps, and unsupported claims.", tools: "Structured review" },
                { name: "Critic", role: "Scores quality (1–10) and requests targeted revisions.", tools: "Quality gate" },
                { name: "Writer", role: "Synthesizes the final answer with verified ## Sources.", tools: "Citation formatter" },
              ].map((agent) => (
                <div key={agent.name} className="studio-card">
                  <div className="card-head">
                    <h3>{agent.name}</h3>
                    <span className="agent-chip">{agent.tools}</span>
                  </div>
                  <p className="muted-copy">{agent.role}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {view === "tasks" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">LANGGRAPH ORCHESTRATION</div>
                <h2>Autonomous Task Studio</h2>
                <p>Run, track, cancel, and inspect multi-agent tasks with live tool-call badges and verified citations.</p>
              </div>
            </div>

            <form className="studio-form" onSubmit={startAgentTask}>
              <textarea
                value={goal}
                onChange={(e) => setGoal(e.target.value)}
                placeholder="Describe a goal for the agent team..."
                rows={3}
              />
              <div className="studio-controls">
                <label className="budget-label">
                  Max iterations
                  <select value={maxIterations} onChange={(e) => setMaxIterations(Number(e.target.value))}>
                    <option value={4}>4 (Fast)</option>
                    <option value={6}>6 (Balanced)</option>
                    <option value={8}>8 (Thorough)</option>
                  </select>
                </label>
                <button className="run-button" type="submit" disabled={goal.trim().length < 3 || agentBusy}>
                  {agentBusy ? <span className="spinner" /> : <Play size={13} />} Run Task
                </button>
              </div>
            </form>

            {agentError && <div className="error-banner">{agentError}</div>}

            <div className="studio-grid">
              <div className="studio-card">
                <div className="card-head">
                  <h3>Task History ({agentTasks.length})</h3>
                  <button className="icon-mini" onClick={loadAgentTasks} aria-label="Refresh tasks"><Activity size={13} /></button>
                </div>
                {agentTasks.length === 0 ? (
                  <p className="muted-copy">No tasks yet. Submit a goal above.</p>
                ) : (
                  <div className="task-list">
                    {agentTasks.map((t) => (
                      <button key={t.id} className={`task-item ${activeTask?.id === t.id ? "selected" : ""}`} onClick={() => loadTaskDetail(t.id)}>
                        <div className="task-item-top">
                          <span className={`badge ${t.status}`}>{t.status.replace("_", " ")}</span>
                          <span className="task-meta">{t.iterations}/{t.max_iterations}</span>
                        </div>
                        <div className="task-goal">{t.goal}</div>
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="studio-card monitor-card">
                {!activeTask ? (
                  <div className="monitor-empty"><Workflow size={26} /><p>Select a task to inspect execution checkpoints.</p></div>
                ) : (
                  <>
                    <div className="monitor-head">
                      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                        <span className={`badge ${activeTask.status}`}>
                          {activeTask.status === "completed" && <CheckCircle2 size={11} />}
                          {activeTask.status === "failed" && <AlertCircle size={11} />}
                          {(activeTask.status === "running" || activeTask.status === "queued") && <Clock size={11} />}
                          {activeTask.status.replace("_", " ")}
                        </span>
                        <div style={{ display: "flex", gap: 6 }}>
                          {(activeTask.status === "running" || activeTask.status === "queued") && (
                            <button className="icon-button" style={{ width: "auto", padding: "0 10px", fontSize: 11 }} onClick={() => cancelTask(activeTask.id)}>
                              Cancel
                            </button>
                          )}
                          <button className="icon-button" style={{ width: "auto", padding: "0 10px", fontSize: 11 }} onClick={() => approveTask(activeTask.id)}>
                            Approve
                          </button>
                          <button className="icon-button" style={{ width: "auto", padding: "0 10px", fontSize: 11 }} onClick={() => retryTask(activeTask.id)}>
                            Retry
                          </button>
                        </div>
                      </div>
                      <h3>{activeTask.goal}</h3>
                      <div className="telemetry">
                        <span>Model: <strong>{activeTask.model}</strong></span>
                        <span>Tokens: <strong>{activeTask.prompt_tokens + activeTask.completion_tokens}</strong></span>
                        {activeTask.duration_ms !== null && <span>Duration: <strong>{(activeTask.duration_ms / 1000).toFixed(1)}s</strong></span>}
                      </div>
                    </div>

                    {activePlan.length > 0 && (
                      <div className="section-block">
                        <div className="section-label">Execution Plan</div>
                        <div className="plan-steps">
                          {activePlan.map((s) => (
                            <div key={s.step_id} className="plan-step">
                              <span className="step-num">{s.step_id}</span>
                              <div><strong>{s.title}</strong><p>{s.instruction}</p></div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    <div className="section-block">
                      <div className="section-label">Timeline ({taskEvents.length} events)</div>
                      <div className="timeline">
                        {taskEvents.map((ev) => {
                          let toolMeta: {
                            tool?: string;
                            status?: "ok" | "skipped" | "failed" | "invalid_json";
                            query?: string;
                            citations?: string[];
                            error?: string | null;
                          } | null = null;
                          if (ev.event_type === "tool" && ev.payload_json) {
                            try {
                              toolMeta = JSON.parse(ev.payload_json);
                            } catch {
                              toolMeta = null;
                            }
                          }
                          const statusBadge =
                            toolMeta?.status && toolMeta.status !== "ok"
                              ? toolMeta.status === "invalid_json"
                                ? "INVALID JSON"
                                : toolMeta.status.toUpperCase()
                              : null;
                          return (
                            <div key={ev.id} className="timeline-row">
                              <span className="agent-chip">
                                {ev.event_type === "tool" && toolMeta?.tool ? toolMeta.tool : ev.agent_name}
                              </span>
                              <div className="timeline-body">
                                <span>
                                  {ev.summary}
                                  {statusBadge && (
                                    <span
                                      className="agent-chip"
                                      style={{ marginLeft: 8, fontSize: 10, padding: "1px 6px", opacity: 0.9 }}
                                    >
                                      {statusBadge}
                                    </span>
                                  )}
                                </span>
                                {toolMeta?.error && <small>{toolMeta.error}</small>}
                                {toolMeta?.citations && toolMeta.citations.length > 0 && (
                                  <small>Sources: {toolMeta.citations.slice(0, 4).join(" · ")}</small>
                                )}
                                {ev.duration_ms !== null && <small>{(ev.duration_ms / 1000).toFixed(2)}s</small>}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>

                    {activeTask.error && <div className="error-banner" style={{ marginTop: 12 }}>{activeTask.error}</div>}
                    {activeTask.final_answer && (
                      <div className="section-block">
                        <div className="section-label">Final Output</div>
                        <div className="final-answer">{activeTask.final_answer}</div>
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          </div>
        )}

        {view === "research" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">EVIDENCE-BACKED RESEARCH</div>
                <h2>Research Studio</h2>
                <p>Query generation, permitted search, Knowledge Base evidence, and claim verification without fabricated URLs.</p>
              </div>
            </div>
            <form className="studio-form" onSubmit={startResearchRun}>
              <textarea value={researchQuestion} onChange={(e) => setResearchQuestion(e.target.value)} placeholder="Ask a research question..." rows={2} />
              <div className="studio-controls">
                <label className="budget-label">
                  <input type="checkbox" checked={includeKB} onChange={(e) => setIncludeKB(e.target.checked)} />
                  Include Knowledge Base documents
                </label>
                <button className="run-button" type="submit" disabled={researchQuestion.trim().length < 4 || researchBusy}>
                  {researchBusy ? <span className="spinner" /> : <Search size={13} />} Start Research
                </button>
              </div>
            </form>
            {researchError && <div className="error-banner">{researchError}</div>}
            <div className="studio-grid">
              <div className="studio-card">
                <div className="card-head">
                  <h3>Research Runs ({researchRuns.length})</h3>
                  <button className="icon-mini" onClick={loadResearchRuns} aria-label="Refresh runs"><Activity size={13} /></button>
                </div>
                {researchRuns.length === 0 ? (
                  <p className="muted-copy">No research runs yet.</p>
                ) : (
                  <div className="task-list">
                    {researchRuns.map((r) => (
                      <button key={r.id} className={`task-item ${activeRun?.id === r.id ? "selected" : ""}`} onClick={() => loadRunDetail(r.id)}>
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
              <div className="studio-card monitor-card">
                {!activeRun ? (
                  <div className="monitor-empty"><Search size={26} /><p>Select or start a research run to inspect claims and sources.</p></div>
                ) : (
                  <>
                    <div className="monitor-head">
                      <span className={`badge ${activeRun.status}`}>{activeRun.status.replace("_", " ")}</span>
                      <h3>{activeRun.question}</h3>
                      <div className="telemetry">
                        <span>Provider: <strong>{activeRun.search_provider || "none"}</strong></span>
                        <span>Tokens: <strong>{activeRun.prompt_tokens + activeRun.completion_tokens}</strong></span>
                      </div>
                    </div>
                    {parseStringArray(activeRun.queries_json).length > 0 && (
                      <div className="section-block">
                        <div className="section-label">Generated Queries</div>
                        <div className="query-chips">{parseStringArray(activeRun.queries_json).map((q) => <span key={q} className="query-chip">{q}</span>)}</div>
                      </div>
                    )}
                    {activeRun.report && (
                      <div className="section-block">
                        <div className="section-label">Report</div>
                        <div className="final-answer">{activeRun.report}</div>
                      </div>
                    )}
                    {activeRun.claims && activeRun.claims.length > 0 && (
                      <div className="section-block">
                        <div className="section-label">Claim Verification ({activeRun.claims.length})</div>
                        <div className="plan-steps">
                          {activeRun.claims.map((c) => (
                            <div key={c.id} className="plan-step">
                              <span className={`badge ${c.verdict === "supported" ? "completed" : c.verdict === "failed" ? "failed" : "budget_exceeded"}`}>{c.verdict.replace("_", " ")}</span>
                              <div style={{ minWidth: 0, flex: 1 }}><strong>{c.claim}</strong><p>{c.evidence_note}</p></div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                    {activeRun.sources && activeRun.sources.length > 0 && (
                      <div className="section-block">
                        <div className="section-label">Sources ({activeRun.sources.length})</div>
                        <div className="plan-steps">
                          {activeRun.sources.map((s) => (
                            <div key={s.id} className="plan-step">
                              <span className="step-num">{s.citation_label}</span>
                              <div style={{ minWidth: 0, flex: 1 }}>
                                <strong>{s.url ? <a className="source-link" href={s.url} target="_blank" rel="noreferrer">{s.title} <ExternalLink size={11} /></a> : s.title}</strong>
                                <small className="score-meta">{s.source_type}</small>
                                <p>{s.snippet}</p>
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
        )}

        {view === "documents" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">FILE INGESTION &amp; INDEXING</div>
                <h2>Documents</h2>
                <p>Upload, inspect, and manage your indexed PDF, TXT, Markdown, DOCX, and CSV files.</p>
              </div>
              <button className="run-button" onClick={() => navigateTo("knowledge")}>
                <Search size={13} /> Search in Knowledge Base
              </button>
            </div>
            <div className="studio-card">
              <div className="card-head">
                <h3>Document Library ({documents.length})</h3>
                <button className="icon-mini" onClick={loadDocuments} aria-label="Refresh documents"><Activity size={13} /></button>
              </div>
              <label className="upload-drop">
                <Upload size={16} />
                <span>{uploading ? "Indexing..." : "Upload PDF, TXT, MD, DOCX, CSV"}</span>
                <input type="file" accept=".pdf,.txt,.md,.docx,.csv" disabled={uploading} onChange={(e) => { handleUpload(e.target.files?.[0] ?? null); e.target.value = ""; }} />
              </label>
              <div className="task-list" style={{ marginTop: 12 }}>
                {documents.map((d) => (
                  <div key={d.id} className="doc-row">
                    <div className="doc-info">
                      <strong>{d.filename}</strong>
                      <small>{d.file_type.toUpperCase()} · {(d.size_bytes / 1024).toFixed(1)} KB · {d.chunk_count} chunks · {d.status}</small>
                    </div>
                    <button className="history-del doc-del" onClick={() => deleteDocument(d.id)} aria-label={`Delete ${d.filename}`}><Trash2 size={12} /></button>
                  </div>
                ))}
                {documents.length === 0 && <p className="muted-copy">No documents uploaded yet.</p>}
              </div>
            </div>
          </div>
        )}

        {view === "knowledge" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">HYBRID RAG · FAISS + BM25 + RRF</div>
                <h2>Knowledge Base</h2>
                <p>Query your uploaded documents with Devanagari/Latin hybrid retrieval and grounded inline citations.</p>
              </div>
              <button className="icon-button" style={{ width: "auto", padding: "0 12px", fontSize: 12 }} onClick={() => { navigateTo("documents"); loadDocuments(); }}>
                <Upload size={13} style={{ marginRight: 6 }} /> Manage Documents
              </button>
            </div>
            <div className="studio-card">
              <div className="kb-tabs">
                <button className={kbMode === "ask" ? "active" : ""} onClick={() => setKbMode("ask")}>Ask with Citations</button>
                <button className={kbMode === "search" ? "active" : ""} onClick={() => setKbMode("search")}>Hybrid Search</button>
              </div>
              <form className="kb-form" onSubmit={runKnowledgeQuery}>
                <input type="text" value={kbQuery} onChange={(e) => setKbQuery(e.target.value)} placeholder="Ask or search your documents..." />
                <button className="run-button" type="submit" disabled={kbQuery.trim().length < 2 || kbBusy}>
                  {kbBusy ? <span className="spinner" /> : <Search size={13} />} {kbMode === "ask" ? "Ask" : "Search"}
                </button>
              </form>
              {kbError && <div className="error-banner" style={{ marginTop: 12 }}>{kbError}</div>}
              {kbAnswer && (
                <div className="section-block">
                  <div className="section-label">{kbAnswer.grounded ? "Grounded Answer" : "No Evidence"} · {kbAnswer.model}</div>
                  <div className="final-answer">{kbAnswer.answer}</div>
                </div>
              )}
              {kbResults.length > 0 && (
                <div className="section-block">
                  <div className="section-label">Retrieved Sources ({kbResults.length})</div>
                  <div className="plan-steps">
                    {kbResults.map((s, i) => (
                      <div key={s.chunk_id} className="plan-step">
                        <span className="step-num">{i + 1}</span>
                        <div style={{ minWidth: 0, flex: 1 }}>
                          <strong>{s.citation}</strong>
                          <small className="score-meta">Semantic {s.semantic_score.toFixed(3)} · BM25 {s.keyword_score.toFixed(3)} · RRF {s.score.toFixed(4)}</small>
                          <p>{s.content}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {view === "memory" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">PERSISTENT CONTEXT</div>
                <h2>Memory</h2>
                <p>User-isolated notes and project context stored in your database.</p>
              </div>
            </div>
            <div className="studio-grid">
              <div className="studio-card">
                <div className="card-head"><h3>Add Memory</h3></div>
                <form className="mem-form" onSubmit={addMemoryNote}>
                  <input type="text" value={memTopic} onChange={(e) => setMemTopic(e.target.value)} placeholder="Topic (e.g. Architecture)" />
                  <input type="text" value={memContent} onChange={(e) => setMemContent(e.target.value)} placeholder="Key fact or preference to remember..." />
                  <button className="run-button" type="submit" disabled={memTopic.trim().length < 2 || memContent.trim().length < 3 || memBusy}>
                    {memBusy ? <span className="spinner" /> : <Plus size={13} />} Save Memory
                  </button>
                </form>
                {memError && <div className="error-banner" style={{ marginTop: 10 }}>{memError}</div>}
              </div>
              <div className="studio-card">
                <div className="card-head"><h3>Stored Notes ({memories.length})</h3></div>
                {memories.length === 0 ? (
                  <p className="muted-copy">No memory notes saved yet.</p>
                ) : (
                  <div className="task-list">
                    {memories.map((m) => (
                      <div key={m.id} className="doc-row">
                        <div className="doc-info">
                          <strong>{m.topic}</strong>
                          <small style={{ display: "block", whiteSpace: "normal", marginTop: 2 }}>{m.content}</small>
                        </div>
                        <button className="history-del doc-del" onClick={() => removeMemoryNote(m.id)} aria-label="Delete memory"><Trash2 size={12} /></button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {view === "graph" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">ENTITY & RELATIONSHIP EXPLORER</div>
                <h2>Knowledge Graph</h2>
                <p>Real entities and relationships extracted from your indexed documents.</p>
              </div>
            </div>
            <div className="studio-form">
              <div className="studio-controls" style={{ borderTop: 0, paddingTop: 0 }}>
                <label className="budget-label" style={{ flex: 1 }}>
                  Source document
                  <select value={graphDocId} onChange={(e) => setGraphDocId(e.target.value)} style={{ minWidth: 200 }}>
                    <option value="">{documents.length === 0 ? "No documents uploaded yet" : "Select a document..."}</option>
                    {documents.map((d) => (
                      <option key={d.id} value={d.id} disabled={d.chunk_count === 0}>
                        {d.filename} ({d.status} · {d.chunk_count} chunks)
                      </option>
                    ))}
                  </select>
                </label>
                <button className="run-button" onClick={extractGraphFromDoc} disabled={!graphDocId || graphBusy}>
                  {graphBusy ? <span className="spinner" /> : <Network size={13} />} Extract Graph
                </button>
              </div>
              {graphMsg && <p className="muted-copy" style={{ marginTop: 8 }}>{graphMsg}</p>}
            </div>
            <div className="studio-card">
              <div className="card-head">
                <h3>Entities ({graphNodes.length}) & Relations ({graphEdges.length})</h3>
                <button className="icon-mini" onClick={loadGraph} aria-label="Refresh graph"><Activity size={13} /></button>
              </div>
              {graphNodes.length === 0 ? (
                <p className="muted-copy">No graph data extracted yet.</p>
              ) : (
                <>
                  <div className="graph-wrap">
                    <svg viewBox="0 0 680 300" className="graph-svg" role="img" aria-label="Knowledge graph">
                      {graphEdges.map((edge) => {
                        const sIdx = graphNodes.findIndex((n) => n.id === edge.source_entity_id);
                        const tIdx = graphNodes.findIndex((n) => n.id === edge.target_entity_id);
                        if (sIdx < 0 || tIdx < 0) return null;
                        const sA = (2 * Math.PI * sIdx) / Math.max(graphNodes.length, 1);
                        const tA = (2 * Math.PI * tIdx) / Math.max(graphNodes.length, 1);
                        const sx = 340 + 210 * Math.cos(sA);
                        const sy = 150 + 108 * Math.sin(sA);
                        const tx = 340 + 210 * Math.cos(tA);
                        const ty = 150 + 108 * Math.sin(tA);
                        return (
                          <g key={edge.id}>
                            <line x1={sx} y1={sy} x2={tx} y2={ty} stroke="var(--border-strong)" strokeWidth="1.5" />
                            <text x={(sx + tx) / 2} y={(sy + ty) / 2 - 4} textAnchor="middle" fill="var(--muted)" fontSize="9">{edge.relation}</text>
                          </g>
                        );
                      })}
                      {graphNodes.map((node, idx) => {
                        const angle = (2 * Math.PI * idx) / Math.max(graphNodes.length, 1);
                        const cx = 340 + 210 * Math.cos(angle);
                        const cy = 150 + 108 * Math.sin(angle);
                        return (
                          <g key={node.id}>
                            <circle cx={cx} cy={cy} r="22" fill="var(--surface-2)" stroke="var(--text)" strokeWidth="1.5" />
                            <text x={cx} y={cy + 3} textAnchor="middle" fill="var(--text)" fontSize="9" fontWeight="600">{node.name.slice(0, 12)}</text>
                          </g>
                        );
                      })}
                    </svg>
                  </div>
                  <div className="query-chips" style={{ marginTop: 12 }}>
                    {graphNodes.map((n) => <span key={n.id} className="query-chip"><strong>{n.name}</strong> · {n.entity_type}</span>)}
                  </div>
                </>
              )}
            </div>
          </div>
        )}

        {view === "models" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">MULTI-LLM GATEWAY · ENCRYPTED KEY VAULT</div>
                <h2>Model Hub</h2>
                <p>Configure 10+ AI providers with server-side Fernet encryption. Raw API keys are never returned to the browser.</p>
              </div>
            </div>
            <div className="kpi-grid">
              <div className="kpi-card">
                <span>Google Gemini</span>
                <strong>{geminiOnline ? "Online" : "Offline"}</strong>
                <small>Cloud default (OpenAI-compatible)</small>
              </div>
              <div className="kpi-card">
                <span>Ollama (Qwen Local)</span>
                <strong>{qwenOnline ? "Online" : "Unavailable"}</strong>
                <small>Local Apple Silicon only</small>
              </div>
              <div className="kpi-card">
                <span>Connected Providers</span>
                <strong>{providerConfigs.length}</strong>
                <small>{providerCatalog.length} supported adapters</small>
              </div>
            </div>

            <div className="studio-grid" style={{ marginTop: 16 }}>
              <div className="studio-card">
                <div className="card-head"><h3>Add Provider (BYOK)</h3></div>
                <form className="mem-form" onSubmit={saveProviderConfig}>
                  <select
                    value={newProviderId}
                    onChange={(e) => setNewProviderId(e.target.value)}
                    style={{ background: "var(--surface-2)", border: "1px solid var(--border)", borderRadius: 8, padding: "9px 11px", color: "var(--text)", fontSize: 12.5 }}
                  >
                    {providerCatalog.map((p) => (
                      <option key={p.id} value={p.id}>{p.name}</option>
                    ))}
                    {providerCatalog.length === 0 && <option value="gemini">Google Gemini</option>}
                  </select>
                  <input
                    type="password"
                    value={newProviderKey}
                    onChange={(e) => setNewProviderKey(e.target.value)}
                    placeholder="API Key (stored encrypted at rest)"
                  />
                  <input
                    type="text"
                    value={newProviderModel}
                    onChange={(e) => setNewProviderModel(e.target.value)}
                    placeholder="Default model (optional)"
                  />
                  <button className="run-button" type="submit" disabled={providerBusy}>
                    {providerBusy ? <span className="spinner" /> : <Plus size={13} />} Save Provider
                  </button>
                </form>
                {providerMsg && <p className="muted-copy" style={{ marginTop: 10 }}>{providerMsg}</p>}
              </div>

              <div className="studio-card">
                <div className="card-head"><h3>Your Saved Providers ({providerConfigs.length})</h3></div>
                {providerConfigs.length === 0 ? (
                  <p className="muted-copy">No personal provider keys saved yet. Add one on the left.</p>
                ) : (
                  <div className="task-list">
                    {providerConfigs.map((cfg) => (
                      <div key={cfg.id} className="doc-row">
                        <div className="doc-info">
                          <strong>{cfg.display_name} · {cfg.default_model}</strong>
                          <small>
                            {cfg.masked_key || "no key"} · {cfg.last_status || "untested"}
                            {cfg.last_latency_ms !== null ? ` · ${cfg.last_latency_ms}ms` : ""}
                          </small>
                        </div>
                        <button className="icon-mini" onClick={() => testProvider(cfg.id)} title="Test connection">
                          <Zap size={13} />
                        </button>
                        <button className="history-del doc-del" onClick={() => deleteProvider(cfg.id)} aria-label="Remove provider">
                          <Trash2 size={12} />
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                <div className="section-block">
                  <div className="section-label">Gateway-Detected Runtime Models ({models.length})</div>
                  <div className="settings-list">
                    {models.map((m) => (
                      <div key={m.id}>
                        <span>{m.name} ({m.provider})</span>
                        <strong>{m.local ? "local" : "cloud"}{m.size_gb ? ` · ${m.size_gb} GB` : ""}</strong>
                      </div>
                    ))}
                    {models.length === 0 && <p className="muted-copy">No active gateway models detected.</p>}
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {view === "automation" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">APPROVAL-GATED WORKFLOWS</div>
                <h2>Automation Studio</h2>
                <p>Create repeatable workflows with explicit human approval before execution.</p>
              </div>
            </div>
            <div className="studio-grid">
              <div className="studio-card">
                <div className="card-head"><h3>Create Workflow</h3></div>
                <form className="mem-form" onSubmit={createWorkflow}>
                  <input type="text" value={wfName} onChange={(e) => setWfName(e.target.value)} placeholder="Workflow name" required />
                  <textarea
                    value={wfStepsText}
                    onChange={(e) => setWfStepsText(e.target.value)}
                    placeholder="One step per line..."
                    rows={3}
                    style={{ background: "var(--surface-2)", border: "1px solid var(--border)", borderRadius: 8, padding: "9px 11px", color: "var(--text)", fontSize: 12.5 }}
                  />
                  <label className="budget-label">
                    <input type="checkbox" checked={wfRequireApproval} onChange={(e) => setWfRequireApproval(e.target.checked)} />
                    Require human approval
                  </label>
                  <button className="run-button" type="submit" disabled={wfName.trim().length < 2}>
                    <Plus size={13} /> Save Workflow
                  </button>
                </form>
              </div>

              <div className="studio-card">
                <div className="card-head"><h3>Saved Workflows ({workflows.length})</h3></div>
                {workflows.length === 0 ? (
                  <p className="muted-copy">No workflows yet. Create one on the left.</p>
                ) : (
                  <div className="task-list">
                    {workflows.map((w) => (
                      <div key={w.id} className="doc-row">
                        <div className="doc-info" style={{ cursor: "pointer" }} onClick={() => loadWorkflowRuns(w.id)}>
                          <strong>{w.name}</strong>
                          <small>{w.trigger_type} · {w.requires_approval ? "approval required" : "auto-run"}</small>
                        </div>
                        <button className="icon-mini" onClick={() => runWorkflow(w.id)} title="Run workflow"><Play size={13} /></button>
                        <button className="history-del doc-del" onClick={() => deleteWorkflow(w.id)} aria-label="Delete workflow"><Trash2 size={12} /></button>
                      </div>
                    ))}
                  </div>
                )}

                {selectedWfId && (
                  <div className="section-block">
                    <div className="section-label">Runs ({workflowRuns.length})</div>
                    <div className="task-list">
                      {workflowRuns.map((r) => (
                        <div key={r.id} className="doc-row">
                          <div className="doc-info">
                            <strong><span className={`badge ${r.status === "completed" ? "completed" : "budget_exceeded"}`}>{r.status.replace("_", " ")}</span></strong>
                            <small>{new Date(r.created_at).toLocaleString()}</small>
                          </div>
                          {r.status === "awaiting_approval" && (
                            <button className="icon-button" style={{ width: "auto", padding: "0 10px", fontSize: 11 }} onClick={() => approveWorkflowRun(r.id)}>
                              Approve
                            </button>
                          )}
                        </div>
                      ))}
                      {workflowRuns.length === 0 && <p className="muted-copy">No runs yet. Click play to trigger.</p>}
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {view === "integrations" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">TOOL & MODULE REGISTRY</div>
                <h2>Integrations</h2>
                <p>Live status of registered platform modules and external adapters.</p>
              </div>
            </div>
            <div className="studio-card">
              <div className="settings-list">
                {integrations.map((item) => (
                  <div key={item.id}>
                    <span><strong>{item.name}</strong><br /><small style={{ color: "var(--muted)" }}>{item.description}</small></span>
                    <strong>{item.status.replace("_", " ")}</strong>
                  </div>
                ))}
                {integrations.length === 0 && <p className="muted-copy">Loading tool registry...</p>}
              </div>
            </div>
          </div>
        )}

        {view === "analytics" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">REAL-TIME OBSERVABILITY</div>
                <h2>Analytics</h2>
                <p>Live SQL aggregates scoped strictly to your authenticated account.</p>
              </div>
            </div>
            <div className="kpi-grid">
              <div className="kpi-card"><span>Conversations</span><strong>{analytics?.conversations ?? 0}</strong><small>{analytics?.messages ?? 0} messages</small></div>
              <div className="kpi-card"><span>Agent Tasks</span><strong>{analytics?.agent_tasks_total ?? 0}</strong><small>{analytics?.agent_tasks_completed ?? 0} ok · {analytics?.agent_tasks_failed ?? 0} failed</small></div>
              <div className="kpi-card"><span>Agent Tokens</span><strong>{(analytics?.agent_total_tokens ?? 0).toLocaleString()}</strong><small>{analytics?.agent_avg_duration_ms ? `Avg ${(analytics.agent_avg_duration_ms / 1000).toFixed(1)}s` : "—"}</small></div>
              <div className="kpi-card"><span>Documents</span><strong>{analytics?.documents ?? 0}</strong><small>{analytics?.document_chunks ?? 0} chunks</small></div>
              <div className="kpi-card"><span>Research Claims</span><strong>{(analytics?.claims_supported ?? 0) + (analytics?.claims_partially_supported ?? 0) + (analytics?.claims_unverified ?? 0)}</strong><small>{analytics?.claims_supported ?? 0} supported · {analytics?.claims_partially_supported ?? 0} partial</small></div>
              <div className="kpi-card"><span>Graph & Memory</span><strong>{analytics?.knowledge_entities ?? 0}</strong><small>{analytics?.knowledge_relations ?? 0} relations · {analytics?.memory_notes ?? 0} notes</small></div>
            </div>
          </div>
        )}

        {view === "settings" && (
          <div className="studio-area">
            <div className="studio-header">
              <div>
                <div className="eyebrow">RUNTIME CONFIGURATION</div>
                <h2>Settings</h2>
                <p>Read-only runtime status. API keys and secrets remain strictly server-side.</p>
              </div>
            </div>
            {!systemInfo ? (
              <p className="muted-copy">Loading system info...</p>
            ) : (
              <div className="studio-card">
                <div className="settings-list">
                  <div><span>Version</span><strong>{systemInfo.version} ({systemInfo.env})</strong></div>
                  <div><span>Database Backend</span><strong>{systemInfo.database_backend}</strong></div>
                  <div><span>Default Model</span><strong>{systemInfo.default_model}</strong></div>
                  <div><span>Embedding Model</span><strong>{systemInfo.embedding_model}</strong></div>
                  <div><span>Context Limit</span><strong>{systemInfo.num_ctx} tokens</strong></div>
                  <div><span>Upload Limit</span><strong>{systemInfo.max_upload_mb} MB</strong></div>
                  <div><span>Agent Iteration Budget</span><strong>{systemInfo.default_max_agent_iterations} ({systemInfo.agent_max_execution_seconds}s max)</strong></div>
                  <div><span>Hosted OpenAI-Compatible Provider</span><strong>{systemInfo.openai_configured ? "Configured" : "Not configured"}</strong></div>
                  <div><span>Tavily Web Search</span><strong>{systemInfo.tavily_configured ? "Configured" : "Fallback (DuckDuckGo HTML)"}</strong></div>
                  <div><span>Authentication</span><strong>{systemInfo.auth_required ? "Required (JWT + Refresh)" : "Local Dev Mode"}</strong></div>
                  <div><span>API Rate Limiting</span><strong>{systemInfo.rate_limit_enabled ? "Enabled" : "Disabled"}</strong></div>
                </div>
              </div>
            )}
          </div>
        )}
      </section>
    </main>
    </MotionConfig>
  );
}
