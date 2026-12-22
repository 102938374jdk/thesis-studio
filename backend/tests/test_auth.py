import pytest

from app.core import auth

PW = "test-password-1"


@pytest.fixture(autouse=True)
def reset():
    auth._fails.update(n=0, until=0.0)


def test_local_login_is_optional_then_enforced(client):
    assert client.get("/api/projects").status_code == 200
    assert client.put("/api/auth/password", json={"new_password": "short"}).status_code == 422
    assert client.put("/api/auth/password", json={"new_password": PW}).json()["authenticated"]
    assert client.get("/api/projects").status_code == 200
    old = client.cookies[auth.COOKIE]
    client.post("/api/auth/logout")
    for path in ("/api/projects", "/api/settings", "/api/projects/x/archive.zip", "/openapi.json", "/docs"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/projects/demo").status_code == 401
    # 沒登入不能改密碼或關閉登入
    assert client.put("/api/auth/password", json={"new_password": "another-pass"}).status_code == 403
    assert client.post("/api/auth/disable", json={"password": "x"}).status_code == 403
    assert client.post("/api/auth/login", json={"password": PW}).status_code == 200
    # 換密碼後舊登入失效
    assert client.put("/api/auth/password", json={"new_password": "another-pass", "current_password": PW}).status_code == 200
    assert client.get("/api/projects").status_code == 200
    client.cookies.clear()
    assert client.get("/api/projects", headers={"Cookie": f"{auth.COOKIE}={old}"}).status_code == 401
    assert client.post("/api/auth/disable", json={"password": "another-pass"}).status_code == 200
    assert client.get("/api/projects").status_code == 200


def test_online_requires_password(client, monkeypatch):
    monkeypatch.setenv("THESIS_REQUIRE_LOGIN", "1")
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/auth").json() == {"required": True, "has_password": False, "authenticated": False}
    r = client.put("/api/auth/password", json={"new_password": PW})
    assert "Secure" in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"]
    token = r.headers["set-cookie"].split("=", 1)[1].split(";")[0]
    assert client.get("/api/projects", headers={"Cookie": f"{auth.COOKIE}={token}"}).status_code == 200
    assert client.post("/api/auth/disable", json={"password": PW}).status_code == 400
    exp, sig = token.split(".")
    for bad in (f"{int(exp) + 1}.{sig}", f"{exp}.", "x", "1." + sig):
        assert client.get("/api/projects", headers={"Cookie": f"{auth.COOKIE}={bad}"}).status_code == 401


def test_lockout_and_corrupt_file_fail_closed(client, tmp_path):
    client.put("/api/auth/password", json={"new_password": PW})
    client.cookies.clear()
    codes = [client.post("/api/auth/login", json={"password": "wrong"}).status_code for _ in range(5)]
    assert codes == [403] * 5
    assert client.post("/api/auth/login", json={"password": PW}).status_code == 429
    assert PW not in (tmp_path / "config" / "auth.json").read_text("utf-8")
    (tmp_path / "config" / "auth.json").write_text("{", "utf-8")
    with pytest.raises(ValueError):
        client.get("/api/projects")
