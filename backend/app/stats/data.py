"""資料檔讀取、欄位摘要與 transforms 重放。原始檔只讀不寫。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .base import AnalysisError

EXTENSIONS = (".csv", ".xlsx", ".xls", ".sav")


def load_file(path: Path) -> tuple[pd.DataFrame, dict[str, str]]:
    ext = path.suffix.lower()
    labels: dict[str, str] = {}
    if ext not in EXTENSIONS:
        raise AnalysisError("只支援 csv、xlsx、xls、sav 檔。")
    try:
        if ext == ".csv":
            for enc in ("utf-8-sig", "cp950"):
                try:
                    df = pd.read_csv(path, encoding=enc)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                raise AnalysisError("CSV 編碼無法辨識，請另存為 UTF-8 或 Big5（cp950）。")
        elif ext == ".sav":
            import pyreadstat

            df, meta = pyreadstat.read_sav(str(path))
            labels = {str(k): v for k, v in meta.column_names_to_labels.items() if v}
        else:
            df = pd.read_excel(path)
    except AnalysisError:
        raise
    except ImportError:
        raise AnalysisError("目前環境缺少讀取此格式的套件，請另存為 xlsx 或 csv 後再上傳。") from None
    except Exception as e:  # 各解析器例外型別不一
        raise AnalysisError(f"檔案解析失敗，請確認檔案未損毀且第一列為欄位名稱。（{type(e).__name__}）") from e

    df.columns = [str(c).strip() for c in df.columns]
    if df.columns.duplicated().any():
        raise AnalysisError("欄位名稱重複，請修改後重新上傳。")
    df = df.dropna(how="all").reset_index(drop=True)
    if df.empty or not len(df.columns):
        raise AnalysisError("檔案沒有任何資料列。")
    for c in df.columns:
        s = df[c]
        if pd.api.types.is_bool_dtype(s):
            df[c] = s.astype(int)
        elif not (pd.api.types.is_numeric_dtype(s) or pd.api.types.is_datetime64_any_dtype(s)):
            s = s.map(lambda v: v.strip() if isinstance(v, str) else v).replace("", np.nan)
            num = pd.to_numeric(s, errors="coerce")
            df[c] = num if s.notna().any() and num.notna().sum() == s.notna().sum() else s
    return df, labels


def _need(df: pd.DataFrame, col, numeric=True) -> str:
    if col not in df.columns:
        raise AnalysisError(f"欄位「{col}」不存在。")
    if numeric and not pd.api.types.is_numeric_dtype(df[col]):
        raise AnalysisError(f"欄位「{col}」不是數值欄，無法做此轉換。")
    return col


def _new(df: pd.DataFrame, name) -> str:
    name = str(name or "").strip()
    if not name:
        raise AnalysisError("請輸入新欄位名稱。")
    if name in df.columns:
        raise AnalysisError(f"欄位「{name}」已存在，請換一個名稱。")
    return name


def apply_transform(df: pd.DataFrame, t: dict) -> pd.DataFrame:
    df = df.copy()
    kind = t.get("type")
    try:
        if kind == "reverse":
            cols = t.get("columns") or []
            if not cols:
                raise AnalysisError("請選擇要反向計分的欄位。")
            lo, hi = float(t["min"]), float(t["max"])
            if not lo < hi:
                raise AnalysisError("量尺最小值必須小於最大值。")
            for c in cols:
                _need(df, c)
                s = df[c].dropna()
                if ((s < lo) | (s > hi)).any():
                    raise AnalysisError(f"欄位「{c}」有超出 {lo:g}–{hi:g} 的數值，請確認量尺範圍。")
                df[_new(df, f"{c}_r")] = lo + hi - df[c]
        elif kind in ("mean", "sum"):
            cols = t.get("columns") or []
            if not cols:
                raise AnalysisError("請選擇要合成的題項。")
            for c in cols:
                _need(df, c)
            name = _new(df, t.get("name"))
            mv = t.get("min_valid")
            mv = len(cols) if mv in (None, "") else int(mv)
            if not 1 <= mv <= len(cols):
                raise AnalysisError(f"最少有效題數必須介於 1 與 {len(cols)}。")
            sub = df[cols]
            m = sub.mean(axis=1).where(sub.notna().sum(axis=1) >= mv)
            # sum 有缺題時以平均 × 題數插補，避免低估總分
            df[name] = m if kind == "mean" else m * len(cols)
        elif kind == "difference":
            a, b = _need(df, t.get("minuend")), _need(df, t.get("subtrahend"))
            df[_new(df, t.get("name"))] = df[a] - df[b]
        elif kind == "center":
            c = _need(df, t.get("column"))
            df[_new(df, t.get("name"))] = df[c] - df[c].mean()
        else:
            raise AnalysisError(f"不支援的轉換類型「{kind}」。")
    except (KeyError, TypeError, ValueError) as e:
        if isinstance(e, AnalysisError):
            raise
        raise AnalysisError("轉換參數不完整或格式錯誤。") from e
    return df


def replay(df: pd.DataFrame, transforms: list[dict]) -> pd.DataFrame:
    for t in transforms:
        df = apply_transform(df, t)
    return df


def column_info(df: pd.DataFrame, labels: dict[str, str] | None = None) -> list[dict]:
    out = []
    for c in df.columns:
        s = df[c]
        is_date = pd.api.types.is_datetime64_any_dtype(s)
        is_num = pd.api.types.is_numeric_dtype(s)
        lo = hi = None
        if s.notna().any():
            if is_num:
                lo, hi = float(s.min()), float(s.max())
                lo, hi = (lo if np.isfinite(lo) else None), (hi if np.isfinite(hi) else None)
            elif is_date:
                lo, hi = s.min().isoformat(), s.max().isoformat()
        out.append({
            "name": c, "dtype": "datetime" if is_date else "numeric" if is_num else "text",
            "missing": int(s.isna().sum()), "unique": int(s.nunique()),
            "min": lo, "max": hi, "label": (labels or {}).get(c, ""),
        })
    return out


def records(df: pd.DataFrame, limit: int) -> list[dict]:
    head = df.head(limit)
    rows = []
    for rec in head.to_dict("records"):
        row = {}
        for k, v in rec.items():
            if pd.isna(v) or (isinstance(v, float) and not np.isfinite(v)):
                row[k] = None
            elif hasattr(v, "isoformat"):
                row[k] = v.isoformat()
            else:
                row[k] = v.item() if isinstance(v, np.generic) else v
        rows.append(row)
    return rows
