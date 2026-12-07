from __future__ import annotations

from fastapi import FastAPI

from .routes import tutor


def create_app() -> FastAPI:
    app = FastAPI(title="tutor-core API", version="0.1.0")

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok"}

    app.include_router(tutor.router)
    return app


app = create_app()
