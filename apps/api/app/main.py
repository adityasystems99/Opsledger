import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Literal

from fastapi import FastAPI, Response
from pydantic import BaseModel

from app.api.limits import BodyLimit
from app.api.routes import Services, build_router
from app.config import Settings
from app.db import check_database
from app.transactions.reconciler import reconcile

# A timed-out refund stays visibly pending at least this long before it is queried.
RECONCILE_AFTER = timedelta(seconds=20)
RECONCILE_EVERY = 10.0
log = logging.getLogger("opsledger")


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    status: Literal["ready", "not_ready"]
    database: Literal["ok", "unreachable"]
    vector_extension: Literal["available", "missing"]


def _reconcile_until(stop: threading.Event, services: Services) -> None:
    """Pending refunds live in the database, so a restart picks them up again."""
    while not stop.wait(RECONCILE_EVERY):
        try:
            reconcile(services.factory, older_than=RECONCILE_AFTER)
        except Exception as exc:  # keep looping; the next pass retries
            log.warning("reconciliation pass failed: %s", type(exc).__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    # Fails at startup, not on first request, when DATABASE_URL is missing.
    config = settings or Settings()  # type: ignore[call-arg]
    services = Services(config)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        stop = threading.Event()
        worker = threading.Thread(target=_reconcile_until, args=(stop, services), daemon=True)
        worker.start()
        yield
        stop.set()

    app = FastAPI(
        title="OpsLedger API", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.add_middleware(BodyLimit)
    app.include_router(build_router(services))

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
