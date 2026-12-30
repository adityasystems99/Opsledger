import os

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.main import create_app

# Port 1 has no PostgreSQL, so connections are refused.
UNREACHABLE = "postgresql://nobody:s3cret-marker@127.0.0.1:1/none"


def client_for(url: str) -> TestClient:
    settings = Settings(database_url=SecretStr(url), db_connect_timeout_seconds=2)
    return TestClient(create_app(settings))


def test_liveness_does_not_need_the_database() -> None:
    response = client_for(UNREACHABLE).get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_is_503_when_database_is_down() -> None:
    response = client_for(UNREACHABLE).get("/readyz")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "database": "unreachable",
        "vector_extension": "missing",
    }
    assert "s3cret-marker" not in response.text


def test_startup_fails_without_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError):
        create_app()


@pytest.mark.integration
@pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="DATABASE_URL not set")
def test_readiness_is_200_against_real_postgres() -> None:
    response = client_for(os.environ["DATABASE_URL"]).get("/readyz")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "database": "ok",
        "vector_extension": "available",
    }
