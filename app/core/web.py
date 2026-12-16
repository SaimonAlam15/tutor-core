"""Serves the built PWA (web/dist) under /app, on the same site as the API so the refresh cookie
works. Build it with `npm run build` in web/. Without a build, /app is simply not mounted."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


def mount_pwa(app: FastAPI, dist: Path = WEB_DIST) -> None:
    if not (dist / "index.html").is_file():
        return
    root = dist.resolve()

    @app.get("/app", include_in_schema=False)
    def pwa_root() -> RedirectResponse:
        return RedirectResponse("/app/")

    @app.get("/app/{path:path}", include_in_schema=False)
    def pwa(path: str) -> FileResponse:
        """A real file (JS, CSS, sw.js, the manifest) if there is one, otherwise index.html,
        so client-side routes like /app/admin/safety/7 survive a reload."""
        file = (root / path).resolve()
        if path and file.is_file() and file.is_relative_to(root):
            # the service worker must always be re-checked, or updates never arrive
            no_cache = file.name in ("sw.js", "index.html", "manifest.webmanifest")
            headers = {"Cache-Control": "no-cache"} if no_cache else None
            return FileResponse(file, headers=headers)
        if "." in Path(path).name:  # a missing asset, not a page
            raise HTTPException(404)
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
