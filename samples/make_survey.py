"""產生模擬問卷 survey.csv（全部為虛構資料，固定 seed）。"""
from pathlib import Path

import numpy as np
import pandas as pd

SEED, N, N_SCHOOLS = 20260101, 160, 10


def make() -> pd.DataFrame:
    rng = np.random.default_rng(SEED)
    school = np.repeat(np.arange(N_SCHOOLS), N // N_SCHOOLS)
    u_support = rng.normal(0, 0.35, N_SCHOOLS)[school]
    u_burnout = rng.normal(0, 0.40, N_SCHOOLS)[school]
    gender = rng.choice(["女", "男"], N, p=[0.65, 0.35])
    years = np.clip(np.round(rng.gamma(3.0, 4.0, N)), 1, 35).astype(int)

    # 支持 → 效能 → 倦怠（中介），另有壓力與少量直接效果
    support = u_support + rng.normal(0, 0.9, N)
    efficacy = 0.55 * support + 0.01 * (years - 12) + rng.normal(0, 0.8, N)
    stress = -0.20 * support + rng.normal(0, 0.95, N)
    burnout = -0.50 * efficacy + 0.40 * stress - 0.10 * support + u_burnout + rng.normal(0, 0.55, N)

    df = pd.DataFrame({"id": [f"T{i + 1:03d}" for i in range(N)],
                       "school": [f"S{s + 1:02d}" for s in school], "gender": gender, "years": years})
    scales = [("se", efficacy, 3.6, 5, {4}), ("st", stress, 3.2, 5, {5}),
              ("bo", burnout, 2.7, 5, set()), ("ss", support, 3.4, 4, set())]
    for prefix, latent, center, k, reversed_items in scales:
        z = (latent - latent.mean()) / latent.std()
        for i in range(1, k + 1):
            raw = center + rng.uniform(0.65, 0.85) * z + rng.normal(0, 0.55, N)
            item = np.clip(np.round(raw), 1, 5)
            df[f"{prefix}{i}"] = 6 - item if i in reversed_items else item

    pre = np.clip(df[[f"bo{i}" for i in range(1, 6)]].mean(axis=1) + rng.normal(0, 0.15, N), 1, 5)
    post = np.clip(pre - 0.25 + rng.normal(0, 0.35, N), 1, 5)
    df["pre_burnout"], df["post_burnout"] = pre.round(2), post.round(2)

    cols = [c for c in df.columns if c[:2] in ("se", "st", "bo", "ss")] + ["post_burnout"]
    for c in cols:
        df.loc[rng.random(N) < 0.008, c] = np.nan
    for c in cols[:-1]:
        df[c] = df[c].astype("Int64")
    return df


if __name__ == "__main__":
    make().to_csv(Path(__file__).with_name("survey.csv"), index=False, encoding="utf-8-sig")
    print("已寫入 survey.csv")
