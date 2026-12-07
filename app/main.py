from __future__ import annotations

from fastapi import FastAPI

from .tutoring.router import router as tutoring_router


def create_app() -> FastAPI:
    app = FastAPI(title="tutor-core API", version="0.1.0")

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok"}

    app.include_router(tutoring_router)
    return app


app = create_app()
