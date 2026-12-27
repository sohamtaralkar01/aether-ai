from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AETHER API"
    env: str = "development"
    database_url: str = "sqlite+aiosqlite:///./aether.db"

    # Local Ollama settings
    ollama_base_url: str = "http://localhost:11434"
    model: str = "qwen3.5:4b"
    embedding_provider: str = "ollama"
    embedding_model: str = "nomic-embed-text"
    openai_embedding_model: str = "gemini-embedding-001"
    upload_dir: str = "./data/uploads"
    max_upload_mb: int = 15
    fallback_model: str = ""
    request_timeout_seconds: float = 120
    max_retries: int = 2
    enable_thinking: bool = False
    num_ctx: int = 4096

    # Optional OpenAI-compatible hosted provider (server-side only)
    openai_base_url: str = ""
    openai_api_key: str = ""
    openai_model: str = ""

    # Optional permitted web search provider (server-side only)
    tavily_api_key: str = ""
    research_search_timeout_seconds: float = 12

    # Agent safety & execution budget (tuned for 16 GB Apple Silicon)
    default_max_agent_iterations: int = 6
    agent_max_execution_seconds: float = 180

    # Security / Auth / Rate Limiting / CORS
    auth_required: bool = False
    jwt_secret: str = "dev-only-change-me-in-production"
    encryption_key: str = ""
    jwt_expire_hours: int = 2
    refresh_expire_days: int = 30
    cookie_secure: bool = False
    rate_limit_enabled: bool = True
    rate_limit_llm_per_minute: int = 15
    rate_limit_read_per_minute: int = 90
    cors_origins: str = "http://localhost:3000"

    model_config = SettingsConfigDict(env_prefix="AETHER_", env_file=".env", extra="ignore")

    @property
    def is_production(self) -> bool:
        return self.env.lower() == "production"

    @property
    def allowed_origins(self) -> list[str]:
        origins = [origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()]
        if self.is_production:
            return [o for o in origins if o != "*"]
        return origins

    def validate_production_security(self) -> None:
        if self.is_production:
            if not self.auth_required:
                raise RuntimeError("AETHER_AUTH_REQUIRED must be true in production.")
            if not self.jwt_secret or self.jwt_secret == "dev-only-change-me-in-production" or len(self.jwt_secret) < 24:
                raise RuntimeError(
                    "AETHER_JWT_SECRET must be set to a strong random value (>= 24 chars) in production."
                )

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_base_url.strip() and self.openai_api_key.strip() and self.openai_model.strip())


settings = Settings()
