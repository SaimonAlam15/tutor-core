"""The PWA is served under /app with an index.html fallback for client-side routes."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.web import mount_pwa


def _client(tmp_path) -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<div id=root></div>")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "sw.js").write_text("// sw")
    (tmp_path.parent / "secret.txt").write_text("nope")
    app = FastAPI()
    mount_pwa(app, tmp_path)
    return TestClient(app)


def test_serves_files_and_falls_back_to_index(tmp_path):
    client = _client(tmp_path)
    assert client.get("/app/assets/app.js").text == "console.log(1)"
    r = client.get("/app/admin/safety/7")
    assert r.status_code == 200 and "root" in r.text
    assert r.headers["cache-control"] == "no-cache"
    assert client.get("/app/sw.js").headers["cache-control"] == "no-cache"
    assert client.get("/app", follow_redirects=False).headers["location"] == "/app/"


def test_missing_assets_and_escapes_are_404(tmp_path):
    client = _client(tmp_path)
    assert client.get("/app/assets/gone.js").status_code == 404
    assert client.get("/app/..%2Fsecret.txt").status_code == 404


def test_not_mounted_without_a_build(tmp_path):
    app = FastAPI()
    mount_pwa(app, tmp_path)
    assert TestClient(app).get("/app/").status_code == 404
