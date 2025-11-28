#!/usr/bin/env python3
# filename: cond_prob_4way.py
# 计算 P(gt=1|label=0), P(gt=0|label=1), P(label=1|gt=0), P(label=0|gt=1)

import os
import json
import pandas as pd
import numpy as np

# ====== 配置 ======
PRED_CSV = "/home/jzheng36/code/hackerone/h1_roberta_project/predictions.csv"
JSON_DIR = "/home/jzheng36/code/hackerone/json"
REPUTATION_SPLIT = "median"   # 或 "percentile_75"

# ====== 读取预测 ======
pred = pd.read_csv(PRED_CSV)
for c in ["prob_0", "prob_1"]:
    if c in pred.columns:
        pred[c] = pd.to_numeric(pred[c], errors="coerce")

# ====== 加 reputation ======
def load_reputation(report_id):
    rid = str(report_id).replace("tensor(", "").replace(")", "")
    path = os.path.join(JSON_DIR, f"{rid}.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            j = json.load(f)
        return float(j.get("stats_all_time", {}).get("Reputation", 0))
    except Exception:
        return 0.0

pred["report_id_clean"] = pred["report_id"].astype(str).str.replace("tensor\\(", "", regex=True).str.replace("\\)", "", regex=True)
pred["reputation"] = pred["report_id_clean"].apply(load_reputation)

# ====== 分组 high / low ======
if REPUTATION_SPLIT == "median":
    cutoff = pred["reputation"].median()
else:
    cutoff = pred["reputation"].quantile(0.75)
pred["group"] = np.where(pred["reputation"] >= cutoff, "high", "low")

# ====== 四个条件概率函数 ======
def cond_probs(df):
    res = {}
    # 1. P(gt=1 | label=0)
    if (df["label"] == 0).sum() > 0:
        res["P(gt=1|label=0)"] = (df.loc[df["label"] == 0, "gt"] == 1).mean()
    else:
        res["P(gt=1|label=0)"] = np.nan
    # 2. P(gt=0 | label=1)
    if (df["label"] == 1).sum() > 0:
        res["P(gt=0|label=1)"] = (df.loc[df["label"] == 1, "gt"] == 0).mean()
    else:
        res["P(gt=0|label=1)"] = np.nan
    # 3. P(label=1 | gt=0)
    if (df["gt"] == 0).sum() > 0:
        res["P(label=1|gt=0)"] = (df.loc[df["gt"] == 0, "label"] == 1).mean()
    else:
        res["P(label=1|gt=0)"] = np.nan
    # 4. P(label=0 | gt=1)
    if (df["gt"] == 1).sum() > 0:
        res["P(label=0|gt=1)"] = (df.loc[df["gt"] == 1, "label"] == 0).mean()
    else:
        res["P(label=0|gt=1)"] = np.nan
    return pd.Series(res)

# ====== 整体结果 ======
overall = cond_probs(pred)
print("\n=== Overall Conditional Probabilities ===")
print(overall.round(4))

# ====== 按 reputation 分组 ======
by_group = pred.groupby("group").apply(cond_probs)
print("\n=== By-Group Conditional Probabilities ===")
print(by_group.round(4))

# ====== 保存 ======
os.makedirs("analysis_results", exist_ok=True)
overall.to_csv("analysis_results/overall_4way_probs.csv")
by_group.to_csv("analysis_results/4way_probs_by_rep.csv")

print("\nResults saved to analysis_results/")
