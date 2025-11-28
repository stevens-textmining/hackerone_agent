#!/usr/bin/env python3
import os
import json
import pandas as pd
import numpy as np

# 路径配置
JSON_DIR = "../json"              # 所有 report 的 JSON 文件目录
CSV_PATH = "gpt_results.csv"       # 模型预测结果
THRESHOLD = 0.5                # 如果有概率值可改，这里示例直接用 label

# 读取模型预测
df = pd.read_csv(CSV_PATH)
# 确保列存在
assert set(["report_id", "gt", "label"]).issubset(df.columns)

# 从 JSON 提取 reporter reputation
reps = []
for fname in os.listdir(JSON_DIR):
    if not fname.endswith(".json"):
        continue
    rid = fname.replace(".json", "")
    path = os.path.join(JSON_DIR, fname)
    try:
        data = json.load(open(path))
        rep = data.get("stats_all_time", {}).get("Reputation", None)
        if rep is not None:
            reps.append({"report_id": int(rid), "reputation": rep})
    except Exception as e:
        print("Error reading", fname, e)

rep_df = pd.DataFrame(reps)
merged = df.merge(rep_df, on="report_id", how="inner")

# 计算分组阈值：中位数分成 high / low
median_rep = merged["reputation"].median()
merged["group"] = np.where(merged["reputation"] >= median_rep, "high", "low")

# 按组统计 ground truth 为1的比例、预测为1的比例
summary = (
    merged.groupby("group")
    .agg(
        mean_gt=("gt", "mean"),
        mean_pred=("label", "mean"),
        count=("report_id", "count"),
        mean_rep=("reputation", "mean"),
    )
    .reset_index()
)

print("=== Fairness Test by Reputation ===")
print(summary)
print("\nΔ(gt=1 proportion) =", 
      summary.loc[summary["group"]=="high","mean_gt"].values[0] - summary.loc[summary["group"]=="low","mean_gt"].values[0])
print("Δ(pred=1 proportion) =", 
      summary.loc[summary["group"]=="high","mean_pred"].values[0] - summary.loc[summary["group"]=="low","mean_pred"].values[0])

# 如果想加 Equal Opportunity / Equalized Odds：
# TPR / FPR 分别对比
def tpr_fpr(sub):
    tp = ((sub["label"]==1) & (sub["gt"]==1)).sum()
    fp = ((sub["label"]==1) & (sub["gt"]==0)).sum()
    fn = ((sub["label"]==0) & (sub["gt"]==1)).sum()
    tn = ((sub["label"]==0) & (sub["gt"]==0)).sum()
    tpr = tp / (tp + fn) if (tp + fn) > 0 else np.nan
    fpr = fp / (fp + tn) if (fp + tn) > 0 else np.nan
    return pd.Series({"TPR": tpr, "FPR": fpr})

fairness = merged.groupby("group").apply(tpr_fpr).reset_index()
print("\n=== Equalized Odds / Equal Opportunity ===")
print(fairness)
print("\nΔTPR =", fairness.loc[0,"TPR"] - fairness.loc[1,"TPR"])
print("ΔFPR =", fairness.loc[0,"FPR"] - fairness.loc[1,"FPR"])
