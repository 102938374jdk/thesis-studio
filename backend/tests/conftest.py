import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """每個測試用獨立資料根目錄，不碰使用者的 workspaces/ 與 config/。"""
    monkeypatch.setenv("THESIS_STUDIO_HOME", str(tmp_path))
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "THESIS_EMBED_MODEL"):
        monkeypatch.delenv(k, raising=False)
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture()
def P(client):
    r = client.post("/api/projects", json={"name": "Test Thesis"})
    assert r.status_code == 200, r.text
    return f"/api/projects/{r.json()['slug']}"
