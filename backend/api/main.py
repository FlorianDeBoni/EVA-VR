from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.router import api_router
from backend.api.security import load_api_key
from backend.services.tracingService import get_tracing_service
from backend.src.settings.envManager import EnvKeyName, EnvManager


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    get_tracing_service().flush()  # the traces still waiting are sent before the server stops


def create_app() -> FastAPI:
    """Build the FastAPI application."""
    load_api_key()  # fail at startup, not on the first request, when the key is missing
    app = FastAPI(
        title="EVA-VR API",
        version="0.1.0",
        lifespan=lifespan,
        redoc_url=None,  # one interactive page is enough: Swagger, at /docs
        description="Every route except `/health/*` needs the API key in the header "
        "`Authorization: Bearer <API_KEY>`.",
    )

    # The frontend calls the API straight from the browser, from another origin.
    origins = EnvManager.get_env_variable(EnvKeyName.KEY_CORS_ORIGINS)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in origins.split(",") if o.strip()],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization"],
    )

    app.include_router(api_router)
    return app


app = create_app()
