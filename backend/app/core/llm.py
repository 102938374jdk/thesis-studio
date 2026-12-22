"""LLM 抽象層。預設 offline：完全不連網，由各模組的規則／樣板產出。"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from abc import ABC, abstractmethod
from typing import Any
from urllib.parse import urlsplit

from .. import config


class LLMError(RuntimeError):
    """呼叫失敗；main.py 會轉成 502 並把訊息給使用者看。"""


class LLMProvider(ABC):
    name = "base"
    is_ai = True        # False = 呼叫端改走規則／樣板
    is_local = False    # True = 資料不離開本機

    @abstractmethod
    def generate(self, system: str, prompt: str, max_tokens: int = 8000) -> str: ...

    def status(self) -> dict[str, Any]:
        return {"ready": True, "detail": ""}


class OfflineProvider(LLMProvider):
    name, is_ai, is_local = "offline", False, True

    def generate(self, system: str, prompt: str, max_tokens: int = 8000) -> str:
        raise LLMError("目前是離線樣板模式，沒有可用的語言模型")

    def status(self) -> dict[str, Any]:
        return {"ready": True, "detail": "離線樣板模式：不呼叫任何模型"}


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, model: str, timeout: float):
        self.model, self.timeout = model, timeout

    def status(self) -> dict[str, Any]:
        ok = bool(os.environ.get("ANTHROPIC_API_KEY"))
        return {"ready": ok, "detail": self.model if ok else "缺少環境變數 ANTHROPIC_API_KEY"}

    def generate(self, system: str, prompt: str, max_tokens: int = 8000) -> str:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise LLMError("缺少環境變數 ANTHROPIC_API_KEY")
        data = _post(
            "https://api.anthropic.com/v1/messages",
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
            {"model": self.model, "max_tokens": max_tokens, "system": system,
             "messages": [{"role": "user", "content": prompt}]},
            self.timeout,
        )
        if data.get("stop_reason") == "max_tokens":
            raise LLMError("模型輸出被長度上限截斷，請縮小範圍再試")
        if data.get("stop_reason") == "refusal":
            raise LLMError("模型拒絕了這個請求")
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


class OpenAICompatibleProvider(LLMProvider):
    """OpenAI、Ollama、LM Studio 等 /chat/completions 相容端點。"""

    name = "openai_compatible"

    def __init__(self, base_url: str, model: str, timeout: float):
        self.base_url, self.model, self.timeout = base_url.rstrip("/"), model, timeout
        host = urlsplit(self.base_url).hostname or ""
        self.is_local = host in ("localhost", "127.0.0.1", "::1")

    def status(self) -> dict[str, Any]:
        if not self.model:
            return {"ready": False, "detail": "尚未設定模型名稱"}
        if not self.is_local and not os.environ.get("OPENAI_API_KEY"):
            return {"ready": False, "detail": "缺少環境變數 OPENAI_API_KEY"}
        return {"ready": True, "detail": f"{self.model} @ {self.base_url}"}

    def generate(self, system: str, prompt: str, max_tokens: int = 8000) -> str:
        st = self.status()
        if not st["ready"]:
            raise LLMError(st["detail"])
        headers = {}
        if key := os.environ.get("OPENAI_API_KEY"):
            headers["Authorization"] = f"Bearer {key}"
        data = _post(
            f"{self.base_url}/chat/completions", headers,
            {"model": self.model, "messages": [
                {"role": "system", "content": system}, {"role": "user", "content": prompt}]},
            self.timeout,
        )
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError) as e:
            raise LLMError("端點回傳格式不是 chat/completions") from e


class CLIProvider(LLMProvider):
    """
    橋接本機已登入的 CLI（用訂閱額度）。prompt 走 stdin，不進命令列；
    在空白暫存目錄執行並關閉／限制工具，避免文獻內的惡意指令操作檔案。
    """

    name = "cli"
    PRESETS: dict[str, list[str]] = {
        "claude": ["claude", "-p", "--output-format", "text", "--tools", ""],
        "codex": ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only", "-"],
        "gemini": ["gemini"],
    }

    def __init__(self, preset: str, timeout: float):
        self.preset, self.timeout = preset, timeout

    def status(self) -> dict[str, Any]:
        if self.preset not in self.PRESETS:
            return {"ready": False, "detail": f"不支援的 CLI：{self.preset}"}
        ok = shutil.which(self.PRESETS[self.preset][0]) is not None
        return {"ready": ok, "detail": f"{self.preset} CLI" + ("" if ok else "（找不到指令）")}

    def generate(self, system: str, prompt: str, max_tokens: int = 8000) -> str:
        st = self.status()
        if not st["ready"]:
            raise LLMError(st["detail"])
        cmd = list(self.PRESETS[self.preset])
        cmd[0] = shutil.which(cmd[0]) or cmd[0]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as cwd:
            try:
                r = subprocess.run(
                    cmd, input=f"{system}\n\n---\n\n{prompt}", capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=self.timeout, cwd=cwd,
                )
            except subprocess.TimeoutExpired as e:
                raise LLMError(f"{self.preset} CLI 逾時（{self.timeout:.0f} 秒）") from e
        if r.returncode != 0:
            raise LLMError(f"{self.preset} CLI 失敗：{(r.stderr or r.stdout).strip()[:300]}")
        return r.stdout.strip()


def _post(url: str, headers: dict, body: dict, timeout: float) -> dict[str, Any]:
    import httpx

    try:
        r = httpx.post(url, headers=headers, json=body, timeout=timeout)
    except httpx.HTTPError as e:
        raise LLMError(f"連線失敗：{type(e).__name__}") from e
    if r.status_code >= 400:
        raise LLMError(f"API 回應 {r.status_code}：{r.text[:300]}")
    return r.json()


def get_provider(settings: dict[str, Any] | None = None) -> LLMProvider:
    s = settings or config.load_settings()
    t = float(s["timeout_seconds"])
    match s["provider"]:
        case "anthropic":
            return AnthropicProvider(s["anthropic_model"], t)
        case "openai_compatible":
            return OpenAICompatibleProvider(s["openai_base_url"], s["openai_model"], t)
        case "cli":
            return CLIProvider(s["cli_preset"], t)
        case _:
            return OfflineProvider()


def provider_for_sensitive() -> LLMProvider:
    """逐字稿等敏感資料專用：除非使用者明確允許，外部模型一律退回離線規則。"""
    p = get_provider()
    if p.is_ai and not p.is_local and not config.load_settings()["allow_sensitive_to_llm"]:
        return OfflineProvider()
    return p


def parse_json(text: str) -> Any:
    """從模型輸出取出第一個 JSON 值（容忍 ``` 圍欄與前後說明）。"""
    text = re.sub(r"```(?:json)?", "", text)
    dec = json.JSONDecoder()
    for m in re.finditer(r"[\[{]", text):
        try:
            return dec.raw_decode(text[m.start():])[0]
        except json.JSONDecodeError:
            continue
    raise LLMError("模型沒有回傳有效的 JSON，請再試一次")
