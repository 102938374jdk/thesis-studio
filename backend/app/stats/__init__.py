"""量化分析引擎：run(df, kind, params) → 契約的 result dict。"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from .base import REGISTRY, AnalysisError, clean, validate
from . import descriptive, compare, models, cfa, sem, cluster, power, design, survey, lab, evidence  # noqa: F401  （匯入即註冊）

__all__ = ["REGISTRY", "AnalysisError", "run"]


def run(df: pd.DataFrame | None, kind: str, params: dict | None = None) -> dict:
    k = REGISTRY.get(kind)
    if k is None:
        raise AnalysisError(f"不支援的分析類型「{kind}」。")
    if k.needs_dataset and df is None:
        raise AnalysisError(f"「{k.label}」需要先選擇資料集。")
    clean_params = validate(df, k.params, params or {})
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            out = k.fn(df, clean_params)
        except AnalysisError:
            raise
        except (np.linalg.LinAlgError, ValueError, ZeroDivisionError, FloatingPointError, OverflowError) as e:
            raise AnalysisError(
                f"「{k.label}」計算失敗，常見原因是樣本不足、變項完全共線或變異為零。請檢查所選欄位。（{type(e).__name__}）"
            ) from e
    return clean(out)
