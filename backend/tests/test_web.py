"""瀏覽器版的同步打包與版本儲存；邏輯與平台無關，本機也測。"""
import pytest

from app import web
from app.core import webgit


def test_sync_roundtrip_conflict_and_archive(client, P, tmp_path):
    slug = P.split("/")[-1]
    sha, data = web.sync_export(slug, None)
    assert data and web.sync_export(slug, sha) == (sha, None)
    web.sync_mark(slug, False, "c1", 1, sha)
    # 另一台裝置拉下來：雜湊一致，下次不會誤判成有修改
    new = web.sync_pull(data, None, None, "Test Thesis", "c1", 1)
    assert new != slug and web.sync_export(new, sha) == (sha, None)
    # 本機改過 → 雜湊不同；拿舊雜湊來覆蓋會被拒絕
    sec = client.get(f"{P}/outline").json()[0]["sections"][0]["id"]
    r = client.put(f"{P}/sections/{sec}/blocks", json={"blocks": [{"type": "paragraph", "text": "本機新寫的句子"}]})
    assert r.status_code == 200, r.text
    assert web.sync_export(slug, sha)[1]
    assert web.sync_pull(data, slug, sha, "", "c1", 2) is None
    fork = web.sync_fork(slug)
    assert "這台裝置的版本" in client.get(f"/api/projects/{fork}").json()["name"]
    assert "本機新寫的句子" in client.get(f"/api/projects/{fork}/sections/{sec}").text
    (tmp_path / "workspaces" / slug / "sources" / "a.pdf").write_bytes(b"x")
    assert web.sync_pull(data, slug, web.sync_export(slug, None)[0], "", "c1", 2) == slug
    assert "本機新寫的句子" not in client.get(f"{P}/sections/{sec}").text
    assert (tmp_path / "workspaces" / slug / "sources" / "a.pdf").exists()
    with pytest.raises(Exception):
        web.sync_pull(b"broken", slug, web.sync_export(slug, None)[0], "", "c1", 3)
    assert client.get(P).status_code == 200  # 壞檔不影響原專案
    # 封存、復原、永久刪除
    client.delete(P)
    item = client.get("/api/archived").json()[0]
    assert next(x for x in web.sync_list() if x["archived"])["cid"] == "c1"
    back = client.post(f"/api/archived/{item['id']}/restore").json()["slug"]
    client.delete(f"/api/projects/{back}")
    item = client.get("/api/archived").json()[0]
    assert client.delete(f"/api/archived/{item['id']}").status_code == 200
    assert client.get("/api/archived").json() == [] and client.delete("/api/archived/..").status_code in (404, 405)


def test_webgit_matches_history_semantics(tmp_path):
    d = tmp_path / "drafts"
    d.mkdir()
    g = lambda *a: webgit.run(tmp_path, a)  # noqa: E731
    g("init", "-b", "main")
    (d / "ch01.md").write_text("一", "utf-8")
    assert g("status", "--porcelain")
    g("commit", "-q", "-m", "首版")
    a = g("rev-parse", "HEAD")
    assert not g("status", "--porcelain")
    g("switch", "-q", "-c", "試寫")
    (d / "ch01.md").write_text("二", "utf-8")
    g("commit", "-q", "-m", "改寫")
    assert g("show", f"{a[:7]}:drafts/ch01.md") == "一" and len(g("log", "-9").splitlines()) == 2
    g("switch", "-q", "main")
    assert (d / "ch01.md").read_text("utf-8") == "一" and g("symbolic-ref", "--short", "HEAD") == "main"
    with pytest.raises(webgit.WebGitError):
        g("rev-parse", "--verify", "-q", "deadbeef^{commit}")
