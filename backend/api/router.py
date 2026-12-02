from fastapi import APIRouter, Depends

from backend.api.routes import chat, concept, detailed_design, healthchecks, speech
from backend.api.security import require_api_key

api_router = APIRouter()
# Probes stay open: Docker / the reverse proxy call them without the key.
api_router.include_router(healthchecks.router)

# Everything else needs `Authorization: Bearer <API_KEY>`.
protected = [Depends(require_api_key)]
api_router.include_router(chat.router, dependencies=protected)
api_router.include_router(speech.router, dependencies=protected)
api_router.include_router(concept.router, dependencies=protected)
api_router.include_router(detailed_design.router, dependencies=protected)
