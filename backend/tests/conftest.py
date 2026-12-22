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
    if sys.platform == "emscripten":  # 瀏覽器版 Python：沒有執行緒，改走正式的 app.web 橋接
        from web_client import WebClient

        yield WebClient()
        return
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture()
def P(client):
    r = client.post("/api/projects", json={"name": "Test Thesis"})
    assert r.status_code == 200, r.text
    return f"/api/projects/{r.json()['slug']}"


# 瀏覽器版沒有這些功能：外部 AI 金鑰、自架站台的網域限制與密碼、SPSS .sav
WEB_SKIP = {"test_settings_never_store_keys", "test_extra_hosts_are_exact", "test_upload_formats_and_original_untouched"}


def pytest_collection_modifyitems(items):
    if sys.platform == "emscripten":
        for it in items:
            if it.originalname in WEB_SKIP or it.path.name == "test_auth.py":
                it.add_marker(pytest.mark.skip(reason="瀏覽器版不適用"))
