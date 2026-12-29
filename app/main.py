from __future__ import annotations

import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import models  # noqa: F401  (register every table before the first query)
from .accounts.router import router as accounts_router
from .core.web import mount_pwa
from .parents.admin_router import router as families_router
from .parents.router import invites_router
from .parents.router import router as parents_router
from .photos.router import router as photos_router
from .reports.router import router as reports_router
from .safety import alerts
from .safety.router import router as safety_router
from .sessions.router import router as sessions_router
from .students.consent_router import router as consents_router
from .students.router import router as students_router
from .tutoring.router import router as tutoring_router
from .usage.router import router as usage_router


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    stop = threading.Event()
    threading.Thread(target=alerts.run, args=(stop,), name="safety-alerts", daemon=True).start()
    yield
    stop.set()


def create_app() -> FastAPI:
    app = FastAPI(title="tutor-core API", version="0.1.0", lifespan=_lifespan)

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok"}

    app.include_router(accounts_router)
    app.include_router(tutoring_router)
    app.include_router(sessions_router)
    app.include_router(photos_router)
    app.include_router(students_router)
    app.include_router(consents_router)
    app.include_router(parents_router)
    app.include_router(invites_router)
    app.include_router(families_router)
    app.include_router(reports_router)
    app.include_router(safety_router)
    app.include_router(usage_router)
    mount_pwa(app)  # last, so API routes win
    return app


app = create_app()
