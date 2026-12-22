"""單一使用者密碼登入。本機可不設；線上（THESIS_ALLOWED_HOSTS 有值）一定要設。

config/auth.json 只存 scrypt 雜湊與簽章金鑰；忘記密碼就刪掉這個檔案重設。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

from .. import config

COOKIE = "thesis_session"
DAYS = 30
MAX_FAILS, LOCK_SECONDS = 5, 60
_lock = threading.Lock()
_fails = {"n": 0, "until": 0.0}


class AuthError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def extra_hosts() -> list[str]:
    return [h.strip() for h in os.environ.get("THESIS_ALLOWED_HOSTS", "").split(",") if h.strip() and "*" not in h]


def required() -> bool:
    return bool(extra_hosts()) or os.environ.get("THESIS_REQUIRE_LOGIN") == "1"


def _path():
    return config.settings_path().with_name("auth.json")


def _load() -> dict | None:
    # 檔案損毀時讓例外往外丟（拒絕存取），不可當成沒設密碼
    p = _path()
    return json.loads(p.read_text("utf-8")) if p.exists() else None


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26)


def _check(data: dict, password: str) -> None:
    """呼叫者須持有 _lock，讓猜密碼只能一個一個來。"""
    if time.monotonic() < _fails["until"]:
        raise AuthError("嘗試太多次，請一分鐘後再試", 429)
    if hmac.compare_digest(_hash(password, base64.b64decode(data["salt"])), base64.b64decode(data["hash"])):
        _fails.update(n=0, until=0.0)
        return
    _fails["n"] += 1
    if _fails["n"] >= MAX_FAILS:
        _fails.update(n=0, until=time.monotonic() + LOCK_SECONDS)
    raise AuthError("密碼不正確", 403)


def login(password: str) -> None:
    with _lock:
        data = _load()
        if not data:
            raise AuthError("尚未設定密碼")
        _check(data, password)


def set_password(new: str, current: str) -> None:
    """設定或更換密碼；換金鑰，讓其他裝置的登入全部失效。"""
    with _lock:
        if data := _load():
            _check(data, current)
        salt = secrets.token_bytes(16)
        body = {"salt": base64.b64encode(salt).decode(), "hash": base64.b64encode(_hash(new, salt)).decode(), "secret": secrets.token_hex(32)}
        tmp = _path().with_suffix(".tmp")
        tmp.touch(mode=0o600)
        tmp.write_text(json.dumps(body), "utf-8")
        tmp.replace(_path())


def remove_password(current: str) -> None:
    with _lock:
        if required():
            raise AuthError("線上使用時不能關閉登入")
        if data := _load():
            _check(data, current)
            _path().unlink()


def _sign(data: dict, exp: str) -> str:
    return hmac.new(bytes.fromhex(data["secret"]), exp.encode(), hashlib.sha256).hexdigest()


def issue() -> str:
    exp = str(int(time.time()) + DAYS * 86400)
    return f"{exp}.{_sign(_load(), exp)}"


def valid(token: str | None, data: dict) -> bool:
    exp, _, sig = (token or "").partition(".")
    return exp.isascii() and exp.isdigit() and sig.isascii() and hmac.compare_digest(sig, _sign(data, exp)) and int(exp) > time.time()


def status(token: str | None) -> dict:
    data = _load()
    return {"required": required(), "has_password": bool(data), "authenticated": valid(token, data) if data else not required()}
