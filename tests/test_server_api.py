from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from server.api.main import app


@pytest.mark.parametrize(
    "origin",
    ["http://localhost:5173", "http://127.0.0.1:5173"],
)
def test_health_allows_vite_origins(origin: str) -> None:
    response = TestClient(app).get("/api/health", headers={"Origin": origin})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
