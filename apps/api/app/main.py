from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from .config import settings
from .database import init_db
from .routers.agents import router as agents_router
from .routers.auth import router as auth_router
from .routers.automation import router as automation_router
from .routers.chat import router as chat_router
from .routers.knowledge import router as knowledge_router
from .routers.models import router as models_router
from .routers.platform import router as platform_router
from .routers.providers import router as providers_router
from .routers.research import router as research_router
from .routers.voice import router as voice_router
from .routers.workspaces import router as workspaces_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_production_security()
    await init_db()
    yield


app = FastAPI(title=settings.app_name, version="0.6.0", lifespan=lifespan)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)
app.include_router(auth_router)
app.include_router(workspaces_router)
app.include_router(models_router)
app.include_router(providers_router)
app.include_router(chat_router)
app.include_router(agents_router)
app.include_router(knowledge_router)
app.include_router(research_router)
app.include_router(automation_router)
app.include_router(voice_router)
app.include_router(platform_router)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "aether-api",
        "version": "0.6.0",
        "default_model": settings.model,
    }
