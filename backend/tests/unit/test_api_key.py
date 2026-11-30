import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app

KEY = "s3cret-key"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("API_KEY", KEY)
    return TestClient(create_app())  # a fresh app: no test override


def _bearer(value: str) -> dict[str, str]:
    return {"Authorization": value}


@pytest.mark.parametrize("path", ["/concept/00000000-0000-0000-0000-000000000000/final"])
def test_missing_key_is_rejected(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_wrong_key_is_rejected(client: TestClient) -> None:
    response = client.post("/chat", json={"messages": []}, headers=_bearer("Bearer nope"))

    assert response.status_code == 401


def test_wrong_scheme_is_rejected(client: TestClient) -> None:
    response = client.post("/chat", json={"messages": []}, headers=_bearer(f"Basic {KEY}"))

    assert response.status_code == 401


def test_right_key_gets_past_the_check(client: TestClient) -> None:
    # 422 = the body is invalid, so the request went through authentication.
    response = client.post("/chat", json={}, headers=_bearer(f"Bearer {KEY}"))

    assert response.status_code == 422


def test_every_protected_router_checks_the_key(client: TestClient) -> None:
    for method, path in [
        ("post", "/chat"),
        ("post", "/speech/transcribe"),
        ("get", "/concept/00000000-0000-0000-0000-000000000000/final"),
        ("post", "/detailed-design/00000000-0000-0000-0000-000000000000/validate"),
    ]:
        assert getattr(client, method)(path).status_code == 401, path


def test_probes_stay_open(client: TestClient) -> None:
    assert client.get("/health/live").status_code == 200


def test_cors_preflight_needs_no_key_and_allows_authorization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("API_KEY", KEY)
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")
    client = TestClient(create_app())

    response = client.options(
        "/chat",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert response.status_code == 200
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


@pytest.mark.parametrize("value", [None, "", "   "])
def test_app_refuses_to_start_without_a_key(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv("API_KEY", raising=False)
    else:
        monkeypatch.setenv("API_KEY", value)

    with pytest.raises(KeyError):
        create_app()
