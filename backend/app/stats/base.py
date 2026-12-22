"""引擎共用：錯誤、registry、參數驗證、格式化、表格。全部是純函式。"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
import pandas as pd


class AnalysisError(ValueError):
    """使用者可修正的錯誤；訊息一律繁體中文。"""


@dataclass
class Kind:
    kind: str
    label: str
    group: str
    description: str
    needs_dataset: bool
    params: list[dict]
    fn: Callable[[pd.DataFrame | None, dict], dict]

    def meta(self) -> dict:
        return {k: getattr(self, k) for k in ("kind", "label", "group", "description", "needs_dataset", "params")}


REGISTRY: dict[str, Kind] = {}


def register(kind: str, label: str, group: str, description: str, params: list[dict], needs_dataset: bool = True):
    def deco(fn):
        REGISTRY[kind] = Kind(kind, label, group, description, needs_dataset, params, fn)
        return fn

    return deco


def par(name, label, type, required=True, default=None, options=None, help="", numeric_only=False) -> dict:
    return {
        "name": name, "label": label, "type": type, "required": required, "default": default,
        "options": [{"value": v, "label": l} for v, l in (options or [])],
        "help": help, "numeric_only": numeric_only,
    }


def _empty(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _check_column(df: pd.DataFrame, col: Any, spec: dict) -> str:
    if not isinstance(col, str) or col not in df.columns:
        raise AnalysisError(f"「{spec['label']}」指定的欄位「{col}」不存在，請重新選擇欄位。")
    if spec["numeric_only"]:
        s = df[col]
        if not pd.api.types.is_numeric_dtype(s):
            raise AnalysisError(f"欄位「{col}」不是數值欄，「{spec['label']}」只能選數值欄位。")
        if np.isinf(s.to_numpy(dtype=float, na_value=np.nan)).any():
            raise AnalysisError(f"欄位「{col}」含有無限大數值，請修正原始資料後重新上傳。")
    return col


def validate(df: pd.DataFrame | None, specs: list[dict], params: dict) -> dict:
    out: dict[str, Any] = {}
    for s in specs:
        name, t, label = s["name"], s["type"], s["label"]
        v = params.get(name)
        if _empty(v):
            v = s["default"]
        if _empty(v):
            if s["required"]:
                raise AnalysisError(f"缺少必要參數「{label}」，請填寫後再執行。")
            out[name] = None
            continue
        if t == "column":
            v = _check_column(df, v, s)
        elif t == "columns":
            if not isinstance(v, list):
                raise AnalysisError(f"「{label}」必須是欄位清單。")
            v = list(dict.fromkeys(_check_column(df, c, s) for c in v))
        elif t == "columns_group":
            if not isinstance(v, dict):
                raise AnalysisError(f"「{label}」格式應為「名稱: [欄位, …]」。")
            groups = {}
            for g, cols in v.items():
                if not isinstance(cols, list) or not cols:
                    raise AnalysisError(f"「{label}」中的「{g}」至少要選一個欄位。")
                groups[str(g)] = [_check_column(df, c, s) for c in cols]
            v = groups
        elif t == "number":
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise AnalysisError(f"「{label}」必須是數字。") from None
            if not math.isfinite(v):
                raise AnalysisError(f"「{label}」必須是有限的數字。")
        elif t == "select":
            allowed = [o["value"] for o in s["options"]]
            if v not in allowed and str(v) in allowed:
                v = str(v)
            if v not in allowed:
                raise AnalysisError(f"「{label}」只能是：{'、'.join(map(str, allowed))}。")
        elif t == "boolean":
            v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes")
        else:
            v = str(v)
        out[name] = v
    return out


def complete(df: pd.DataFrame, cols: list[str], min_n: int = 3, varying: list[str] | None = None) -> tuple[pd.DataFrame, str]:
    """listwise 刪除缺失值，回傳 (資料, 有效 N 註記)。varying 內的欄位不得為常數。"""
    cols = list(dict.fromkeys(cols))
    d = df[cols].dropna()
    if len(d) < min_n:
        raise AnalysisError(f"有效樣本只有 {len(d)} 筆（至少需要 {min_n} 筆）。請檢查缺失值或減少變項。")
    for c in (cols if varying is None else varying):
        if d[c].nunique() < 2:
            raise AnalysisError(f"欄位「{c}」在有效樣本中只有單一數值（常數），無法分析，請移除該欄。")
    dropped = len(df) - len(d)
    note = f"有效 *N* = {len(d)}" + (f"（listwise 排除 {dropped} 筆缺失資料）" if dropped else "") + "。"
    return d, note


# ── 格式化 ────────────────────────────────────────────────────────────
def finite(x) -> bool:
    try:
        return math.isfinite(float(x))
    except (TypeError, ValueError):
        return False


def f2(x, digits: int = 2) -> str:
    if not finite(x):
        return "—"
    s = f"{float(x):.{digits}f}"
    return s[1:] if s.startswith("-") and float(s) == 0 else s


def nz(x, digits: int = 2) -> str:
    """不寫前導零（r、p、R²、α 等）。"""
    s = f2(x, digits)
    if s.startswith("0."):
        return s[1:]
    if s.startswith("-0."):
        return "-" + s[2:]
    return s


def fp(p) -> str:
    if not finite(p):
        return "—"
    if p < 0.001:
        return "< .001"
    if p > 0.999:
        return "> .999"
    return nz(p, 3)


def pt(p) -> str:
    s = fp(p)
    return f"*p* {s}" if s[0] in "<>" else f"*p* = {s}"


def stars(p) -> str:
    if not finite(p):
        return ""
    return "***" if p < 0.001 else "**" if p < 0.01 else "*" if p < 0.05 else ""


def fdf(x) -> str:
    return str(int(round(x))) if abs(x - round(x)) < 1e-9 else f2(x)


def table(title: str, columns: list[tuple], rows: list[dict], note: str = "") -> dict:
    cols = []
    for c in columns:
        key, label = c[0], c[1]
        col = {"key": key, "label": label, "align": "left" if len(cols) == 0 else "right"}
        if len(c) > 2 and c[2]:
            col["italic"] = True
        cols.append(col)
    return {"title": title, "columns": cols, "rows": rows, "note": note.replace("。 ", "。")}


def check(name: str, status: str, detail: str, suggestion: str = "", alternative: dict | None = None) -> dict:
    return {"name": name, "status": status, "detail": detail, "suggestion": suggestion, "alternative": alternative}


def alt(kind: str, label: str, params: dict) -> dict:
    return {"kind": kind, "label": label, "params": params}


def result(tables=(), figures=(), checks=(), text: str = "", stats: dict | None = None) -> dict:
    return {"tables": list(tables), "figures": list(figures), "checks": list(checks), "text": text, "stats": stats or {}}


def clean(o: Any) -> Any:
    """轉成合法 JSON：numpy 型別轉原生、NaN/Infinity 轉 None。"""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, np.ndarray)):
        return [clean(v) for v in o]
    if isinstance(o, (bool, np.bool_)):
        return bool(o)
    if isinstance(o, (int, np.integer)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return float(o) if math.isfinite(o) else None
    return o
