"""啟動驗證：在暫存資料夾啟動真正的伺服器、建立範例專案、逐一呼叫各模組並匯出 Word。不碰 workspaces/。

用法：backend/.venv/Scripts/python.exe scripts/verify.py
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    failed = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                                cwd=ROOT / "backend", env={**os.environ, "THESIS_STUDIO_HOME": home})
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=120) as c:
                for _ in range(120):
                    try:
                        c.get("/api/projects")
                        break
                    except httpx.TransportError:
                        if proc.poll() is not None:
                            print("伺服器啟動失敗")
                            return 1
                        time.sleep(0.5)

                def step(name: str, r: httpx.Response) -> httpx.Response:
                    nonlocal failed
                    ok = r.status_code == 200
                    failed += not ok
                    print(f"{'通過' if ok else '失敗'}  {name}" + ("" if ok else f"：{r.status_code} {r.text[:200]}"))
                    return r

                step("前端頁面", c.get("/"))
                demo = step("建立範例專案", c.post("/api/projects/demo"))
                if demo.status_code != 200:
                    return 1
                P = f"/api/projects/{demo.json()['slug']}"
                sec = c.get(f"{P}/outline").json()[1]["sections"][2]["id"]
                step("1 文獻庫搜尋", c.get(f"{P}/search", params={"q": "職業倦怠"}))
                step("2 填槽草稿", c.post(f"{P}/revisions", json={"section_id": sec}))
                step("3 量化結果", c.get(f"{P}/analyses"))
                step("3 質性編碼矩陣", c.get(f"{P}/code-matrix"))
                step("4 引用雙向比對", c.get(f"{P}/citations/report"))
                inst = c.get(f"{P}/instruments").json()[0]["id"]
                step("5 題項草稿", c.post(f"{P}/instruments/{inst}/generate", json={"per_dimension": 4, "reversed_per_dimension": 1}))
                step("5 CVI", c.get(f"{P}/instruments/{inst}/cvi"))
                step("6 缺口雷達", c.get(f"{P}/gaps"))
                step("7 口試模擬", c.post(f"{P}/reviews/run", json={"section_id": sec - 2, "personas": ["methodologist", "theorist", "practitioner", "apa_police"]}))
                step("8 樣本數估算", c.post(f"{P}/analyses", json={"kind": "power", "params": {k["name"]: k["default"] for x in c.get("/api/analysis-kinds").json()
                     if x["kind"] == "power" for k in x["params"] if k.get("default") is not None} | {"effect": 0.5}}))
                step("9 聯合展示表", c.get(f"{P}/joint-rows"))
                step("10 知識圖譜", c.get(f"{P}/graph"))
                step("11 快照", c.post(f"{P}/versions", json={"message": "驗證"}))
                step("11 健康度", c.get(f"{P}/health"))
                f = step("4 匯出 Word", c.post(f"{P}/exports", json={}))
                if f.status_code == 200:
                    step("4 下載 Word", c.get(f"{P}/exports/{f.json()['file']}"))
        finally:
            proc.terminate()
            proc.wait(15)
    print("全部通過" if not failed else f"{failed} 項失敗")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
