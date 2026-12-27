from datetime import datetime
from pydantic import BaseModel, Field, field_validator


class ConversationOut(BaseModel):
    id: str
    title: str
    created_at: datetime
    model_config = {"from_attributes": True}


class MessageOut(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    created_at: datetime
    model_config = {"from_attributes": True}


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    conversation_id: str | None = None
    model: str | None = None


class ChatResponse(BaseModel):
    conversation_id: str
    message: MessageOut
    model: str
    trial_remaining: int | None = None


class FreeTrialStatusOut(BaseModel):
    enabled: bool
    model: str
    daily_limit: int
    used_today: int
    remaining_today: int
    global_daily_limit: int
    global_remaining_today: int
    has_own_gemini_key: bool


class ModelInfo(BaseModel):
    id: str
    name: str
    provider: str
    local: bool
    size_gb: float | None = None
    is_default: bool = False
    context_limit: int | None = None


class ModelsResponse(BaseModel):
    default_model: str
    fallback_model: str | None = None
    models: list[ModelInfo]


class AgentTaskCreate(BaseModel):
    goal: str = Field(min_length=3, max_length=4000)
    conversation_id: str | None = None
    model: str | None = None
    max_iterations: int = Field(default=6, ge=2, le=10)


class AgentEventOut(BaseModel):
    id: str
    task_id: str
    seq: int
    agent_name: str
    event_type: str
    summary: str
    payload_json: str | None = None
    duration_ms: int | None = None
    created_at: datetime
    model_config = {"from_attributes": True}


class AgentTaskOut(BaseModel):
    id: str
    conversation_id: str | None = None
    goal: str
    status: str
    model: str
    plan_json: str | None = None
    final_answer: str | None = None
    error: str | None = None
    iterations: int
    max_iterations: int
    prompt_tokens: int
    completion_tokens: int
    duration_ms: int | None = None
    created_at: datetime
    completed_at: datetime | None = None
    model_config = {"from_attributes": True}


class DocumentOut(BaseModel):
    id: str
    filename: str
    file_type: str
    size_bytes: int
    status: str
    chunk_count: int
    error: str | None = None
    created_at: datetime
    model_config = {"from_attributes": True}


class RetrievedChunk(BaseModel):
    chunk_id: str
    document_id: str
    filename: str
    page_number: int | None = None
    chunk_index: int
    content: str
    score: float
    semantic_score: float = 0.0
    keyword_score: float = 0.0
    citation: str


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    document_ids: list[str] | None = None


class KnowledgeSearchResponse(BaseModel):
    query: str
    results: list[RetrievedChunk]


class KnowledgeAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=12)
    document_ids: list[str] | None = None
    model: str | None = None


class KnowledgeAskResponse(BaseModel):
    question: str
    answer: str
    model: str
    grounded: bool
    sources: list[RetrievedChunk]


class ResearchRunCreate(BaseModel):
    question: str = Field(min_length=4, max_length=2000)
    include_knowledge_base: bool = True
    model: str | None = None


class ResearchSourceOut(BaseModel):
    id: str
    citation_label: str
    source_type: str
    title: str
    url: str | None = None
    snippet: str
    model_config = {"from_attributes": True}


class ResearchClaimOut(BaseModel):
    id: str
    claim: str
    verdict: str
    evidence_note: str
    source_labels_json: str | None = None
    model_config = {"from_attributes": True}


class ResearchRunOut(BaseModel):
    id: str
    question: str
    status: str
    search_available: bool
    search_provider: str | None = None
    queries_json: str | None = None
    report: str | None = None
    error: str | None = None
    model: str
    prompt_tokens: int
    completion_tokens: int
    duration_ms: int | None = None
    created_at: datetime
    completed_at: datetime | None = None
    model_config = {"from_attributes": True}


class ResearchRunDetailOut(ResearchRunOut):
    sources: list[ResearchSourceOut] = Field(default_factory=list)
    claims: list[ResearchClaimOut] = Field(default_factory=list)


class MemoryNoteCreate(BaseModel):
    topic: str = Field(min_length=2, max_length=120)
    content: str = Field(min_length=3, max_length=4000)
    source_type: str = Field(default="user", max_length=30)


class MemoryNoteOut(BaseModel):
    id: str
    topic: str
    content: str
    source_type: str
    created_at: datetime
    model_config = {"from_attributes": True}


class GraphExtractRequest(BaseModel):
    document_id: str | None = None
    text: str | None = Field(default=None, max_length=6000)
    model: str | None = None


class GraphEntityOut(BaseModel):
    id: str
    name: str
    entity_type: str
    source_doc_id: str | None = None
    model_config = {"from_attributes": True}


class GraphRelationOut(BaseModel):
    id: str
    source_entity_id: str
    target_entity_id: str
    relation: str
    evidence: str | None = None
    model_config = {"from_attributes": True}


class KnowledgeGraphOut(BaseModel):
    nodes: list[GraphEntityOut]
    edges: list[GraphRelationOut]


class AnalyticsOut(BaseModel):
    conversations: int
    messages: int
    agent_tasks_total: int
    agent_tasks_completed: int
    agent_tasks_failed: int
    agent_tasks_budget_exceeded: int
    agent_avg_duration_ms: int | None
    agent_total_tokens: int
    documents: int
    document_chunks: int
    research_runs: int
    claims_supported: int
    claims_partially_supported: int
    claims_unverified: int
    knowledge_entities: int
    knowledge_relations: int
    memory_notes: int


class SystemInfoOut(BaseModel):
    app_name: str
    version: str
    env: str
    database_backend: str
    ollama_base_url: str
    default_model: str
    fallback_model: str | None
    embedding_model: str
    num_ctx: int
    max_upload_mb: int
    default_max_agent_iterations: int
    agent_max_execution_seconds: float
    openai_configured: bool
    tavily_configured: bool
    auth_required: bool
    rate_limit_enabled: bool


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default="AETHER User", min_length=2, max_length=120)

    @field_validator("password")
    @classmethod
    def reject_blank_password(cls, value: str) -> str:
        if not value.strip() or len(value.strip()) < 8:
            raise ValueError("Password must contain at least 8 non-whitespace characters.")
        return value


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: str
    email: str
    display_name: str
    is_authenticated: bool


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    user: UserOut


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


class PasswordResetRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def reject_blank_new_password(cls, value: str) -> str:
        if not value.strip() or len(value.strip()) < 8:
            raise ValueError("Password must contain at least 8 non-whitespace characters.")
        return value


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    default_model: str | None = Field(default=None, max_length=120)


class WorkspaceOut(BaseModel):
    id: str
    name: str
    slug: str
    owner_id: str
    role: str
    default_model: str | None = None
    created_at: datetime


class WorkspaceMemberInvite(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    role: str = Field(default="member")


class WorkspaceMemberOut(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    email: str
    display_name: str
    role: str
    created_at: datetime


class AuditLogOut(BaseModel):
    id: str
    user_id: str | None = None
    workspace_id: str | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    metadata_json: str | None = None
    created_at: datetime
    model_config = {"from_attributes": True}
