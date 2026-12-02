import os
from pathlib import Path

import pytest
from dotenv import dotenv_values

# pytest does not load .env.backend (only Taskfile does): load the template's
# settings so services and loggers created at import time can configure themselves.
_template = dotenv_values(Path(__file__).resolve().parents[1] / ".env.backend.template")
for _key in (
    "LOG_LEVEL",
    "LOG_FORMAT",
    "KEYWORD_WEIGHT",
    "CATEGORY_WEIGHT",
    "BLOCKED_HOSTS",
    "IMAGE_RANK_BATCH_SIZE",
    "IMAGE_SEARCH_TOP_K",
    "CORS_ORIGINS",
    "API_KEY",
):
    os.environ.setdefault(_key, _template[_key])


@pytest.fixture(autouse=True)
def _open_api():
    """Route tests call the API without a key; test_api_key.py exercises the real check."""
    from backend.api.main import app
    from backend.api.security import require_api_key

    app.dependency_overrides[require_api_key] = lambda: None
    yield
    app.dependency_overrides.pop(require_api_key, None)
