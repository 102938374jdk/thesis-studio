"""把後端與純 Python 相依打包成瀏覽器版用的 zip（輸出到 frontend/public/py/）。

用法：backend/.venv/Scripts/python.exe scripts/build_web.py [--tests]
編譯型套件（pandas、scipy…）由 Pyodide 的 CDN 提供，不在這裡打包。
"""
import json
import sys
import zipfile
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend" / "public" / "py"
# 套件名 → 匯入名；pdfplumber 需要編譯型 pypdfium2，瀏覽器版改用 pypdf
PURE = {"python-multipart": "python_multipart", "semopy": "semopy", "numdifftools": "numdifftools", "openpyxl": "openpyxl",
        "et-xmlfile": "et_xmlfile", "pypdf": "pypdf", "python-docx": "docx", "bibtexparser": "bibtexparser", "rispy": "rispy", "jieba": "jieba"}
SKIP = ("__pycache__", "/tests/", "/test/", "jieba/analyse/", "jieba/lac_small/", "jieba/posseg/")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    versions = {}
    with zipfile.ZipFile(OUT / "app.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        def tree(base: Path, folder: Path, prefix: str = "") -> None:
            for f in sorted(folder.rglob("*")):
                name = prefix + f.relative_to(base).as_posix()
                if f.is_file() and not any(s in "/" + name for s in SKIP) and f.suffix not in (".pyc", ".pyd", ".so"):
                    z.write(f, name)

        for dist, mod in PURE.items():
            d = distribution(dist)
            base = Path(str(d.locate_file("")))
            versions[dist] = d.version
            tree(base, base / mod, "thesis/site/")
            for f in d.files or []:  # 附上授權檔
                if ".dist-info" in str(f) and "licen" in f.name.lower() and ".." not in f.parts:
                    z.write(d.locate_file(f), "thesis/site/" + f.as_posix())
        tree(ROOT, ROOT / "backend" / "app", "thesis/")
        tree(ROOT, ROOT / "samples", "thesis/")
        if "--tests" in sys.argv:
            for f in (ROOT / "backend" / "tests").glob("*.py"):
                z.write(f, "thesis/" + f.relative_to(ROOT).as_posix())
    print(json.dumps(versions), f"{(OUT / 'app.zip').stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
