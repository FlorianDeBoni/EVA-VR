import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.src.settings.envManager import EnvKeyName, EnvManager

# auto_error=False: a missing header is answered with our own 401 (HTTPBearer's default is 403).
_bearer = HTTPBearer(auto_error=False, description="The API key: `Authorization: Bearer <key>`")


def load_api_key() -> str:
    """The API key the backend expects (raises when it is not configured or empty)."""
    key = EnvManager.get_env_variable(EnvKeyName.KEY_API_KEY).strip()
    if not key:
        raise KeyError(f"Environment variable '{EnvKeyName.KEY_API_KEY.value}' is empty.")
    return key


def require_api_key(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    """Reject the request unless it carries `Authorization: Bearer <API_KEY>`."""
    expected = load_api_key()
    given = credentials.credentials if credentials else ""
    # Constant-time comparison, so the key cannot be guessed from response times.
    if not secrets.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
