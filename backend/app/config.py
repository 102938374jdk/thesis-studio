"""路徑與全域設定。THESIS_STUDIO_HOME 可覆寫資料根目錄（測試用）。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

WEB = sys.platform == "emscripten"  # 瀏覽器版（Pyodide）：沒有子程序、執行緒、LanceDB
ROOT = Path(__file__).resolve().parents[2]


def home() -> Path:
    return Path(os.environ.get("THESIS_STUDIO_HOME") or ROOT)


def workspaces_dir() -> Path:
    p = home() / "workspaces"
    p.mkdir(parents=True, exist_ok=True)
    return p


def samples_dir() -> Path:
    return ROOT / "samples"


def settings_path() -> Path:
    p = home() / "config"
    p.mkdir(parents=True, exist_ok=True)
    return p / "settings.json"


DEFAULT_SETTINGS: dict[str, Any] = {
    # offline | anthropic | openai_compatible | cli
    "provider": "offline",
    "anthropic_model": "claude-opus-5-6",
    "openai_base_url": "http://localhost:11434/v1",
    "openai_model": "",
    "cli_preset": "claude",  # claude | codex | gemini
    "timeout_seconds": 240,
    "strict_grounding": True,
    # 質性資料預設不送往外部模型
    "allow_sensitive_to_llm": False,
}


def load_settings() -> dict[str, Any]:
    data = dict(DEFAULT_SETTINGS)
    p = settings_path()
    if p.exists():
        stored = json.loads(p.read_text("utf-8"))
        data.update({k: v for k, v in stored.items() if k in DEFAULT_SETTINGS})
    if WEB:
        data["provider"] = "offline"  # 瀏覽器版不呼叫外部模型
    return data


def save_settings(patch: dict[str, Any]) -> dict[str, Any]:
    data = load_settings()
    data.update({k: v for k, v in patch.items() if k in DEFAULT_SETTINGS})
    settings_path().write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    return data
