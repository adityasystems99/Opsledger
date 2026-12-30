from typing import Literal

from fastapi import FastAPI, Response
from pydantic import BaseModel

from app.config import Settings
from app.db import check_database


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    status: Literal["ready", "not_ready"]
    database: Literal["ok", "unreachable"]
    vector_extension: Literal["available", "missing"]


def create_app(settings: Settings | None = None) -> FastAPI:
    # Fails at startup, not on first request, when DATABASE_URL is missing.
    config = settings or Settings()  # type: ignore[call-arg]
    app = FastAPI(title="OpsLedger API", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz")
    def healthz() -> Health:
        """Liveness only. Must not depend on the database."""
        return Health()

    @app.get("/readyz")
    def readyz(response: Response) -> Readiness:
        db = check_database(config)
        ready = db.reachable and db.vector_available
        if not ready:
            response.status_code = 503
        return Readiness(
            status="ready" if ready else "not_ready",
            database="ok" if db.reachable else "unreachable",
            vector_extension="available" if db.vector_available else "missing",
        )

    return app
