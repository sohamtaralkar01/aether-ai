from fastapi import APIRouter, Depends
from ..config import settings
from ..schemas import ModelsResponse
from ..services.auth import AuthUser
from ..services.model_gateway import list_available_models
from ..services.rate_limit import limit_read_requests

router = APIRouter(prefix="/api/v1", tags=["models"])


@router.get("/models", response_model=ModelsResponse)
async def get_models(_user: AuthUser = Depends(limit_read_requests)):
    models = await list_available_models()
    return ModelsResponse(
        default_model=settings.model,
        fallback_model=settings.fallback_model or None,
        models=models,
    )
