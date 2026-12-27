from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .config import settings
from .database import init_db
from .routers.agents import router as agents_router
from .routers.auth import router as auth_router
from .routers.chat import router as chat_router
from .routers.knowledge import router as knowledge_router
from .routers.models import router as models_router
from .routers.platform import router as platform_router
from .routers.research import router as research_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title=settings.app_name, version="0.5.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)
app.include_router(auth_router)
app.include_router(models_router)
app.include_router(chat_router)
app.include_router(agents_router)
app.include_router(knowledge_router)
app.include_router(research_router)
app.include_router(platform_router)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "aether-api",
        "version": "0.5.0",
        "default_model": settings.model,
    }
