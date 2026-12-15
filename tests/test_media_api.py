from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from server.api.main import app
from server.api.routes import media
from contentos.media.generation import MediaRequestRejected


def test_generate_endpoint_returns_controlled_media_urls(monkeypatch):
    monkeypatch.setattr(
        media,
        "generate_media_bundle",
        lambda prompt, **kwargs: {
            "id": "a" * 32,
            "status": "complete",
            "thumbnail": {"provider": "pollinations", "width": 1200, "height": 1200},
            "video": {"provider": "agnes", "duration_seconds": 4},
            "errors": {},
        },
    )

    response = TestClient(app).post(
        "/api/media/generate",
        json={
            "prompt": "A product launch visual",
            "platform": "linkedin",
            "duration_seconds": 4,
        },
    )

    assert response.status_code == 200
    assert response.json()["thumbnail"]["url"] == f"/api/media/{'a' * 32}/thumbnail"
    assert response.json()["video"]["url"] == f"/api/media/{'a' * 32}/video"


def test_generate_endpoint_returns_provider_rejection_without_fallback(monkeypatch):
    def reject(*args, **kwargs):
        raise MediaRequestRejected("provider rejected the request")

    monkeypatch.setattr(media, "generate_media_bundle", reject)
    response = TestClient(app).post(
        "/api/media/generate",
        json={"prompt": "An unsafe prompt", "platform": "linkedin"},
    )

    assert response.status_code == 422
    assert "provider rejected" in response.json()["detail"]


def test_generated_media_endpoint_serves_only_resolved_file(monkeypatch, tmp_path: Path):
    media_file = tmp_path / "asset.jpg"
    media_file.write_bytes(b"generated-image")
    monkeypatch.setattr(
        media,
        "media_file_path",
        lambda media_id, kind: media_file if media_id == "a" * 32 and kind == "thumbnail" else None,
    )

    client = TestClient(app)
    response = client.get(f"/api/media/{'a' * 32}/thumbnail")
    missing = client.get(f"/api/media/{'../outside'}/thumbnail")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content == b"generated-image"
    assert missing.status_code == 404
