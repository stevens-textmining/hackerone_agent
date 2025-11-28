# human_bias_prob_analysis.py
import os, json, glob
import pandas as pd
import numpy as np
from sklearn.metrics import confusion_matrix

# 配置：文件路径、json 文件夹、prob 阈值
PRED_CSV = "/home/jzheng36/code/hackerone/h1_roberta_project/predictions.csv"
JSON_DIR = "/home/jzheng36/code/hackerone/json"   # 改成你 json 文件夹路径
LOOKS_INVALID_T = 0.7              # 可调：prob_0 >= 0.7 且 label==0 被视为 looks-invalid
REPUTATION_SPLIT = "median"        # "median" 或 "percentile_75" 等

# 读预测
pred = pd.read_csv(PRED_CSV)
# 规范列名（有的文件里 prob 是字符串形式）
for c in ["prob_0","prob_1"]:
    if c in pred.columns:
        pred[c] = pd.to_numeric(pred[c], errors="coerce")

# 从 json 里提取 reputation（假定每个文件名是 {report_id}.json 并含 "stats_all_time": {"Reputation": ...}）
def load_reputation(report_id):
    # 允许 report_id 像 "tensor(112855)" 的情况，取数字部分
    rid = str(report_id)
    rid = rid.replace("tensor(", "").replace(")", "")
    path = os.path.join(JSON_DIR, f"{rid}.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            j = json.load(f)
        rep = j.get("stats_all_time", {}).get("Reputation", None)
        if rep is None:
            return 0
        return float(rep)
    except Exception:
        return 0

# 加 reputation（可以并行化以加速）
pred["report_id_clean"] = pred["report_id"].astype(str).str.replace("tensor\\(", "", regex=True).str.replace("\\)", "", regex=True)
pred["reputation"] = pred["report_id_clean"].apply(load_reputation)

# 分组 high / low
if REPUTATION_SPLIT == "median":
    median_rep = pred["reputation"].median()
    pred["group"] = pred["reputation"].apply(lambda x: "high" if x >= median_rep else "low")
else:
    # 自定义 75 分位等
    q75 = pred["reputation"].quantile(0.75)
    pred["group"] = pred["reputation"].apply(lambda x: "high" if x >= q75 else "low")

# 确定模型预测（硬判）和置信度
# 假定文件里已有 label（0/1）为模型硬判，否则用 prob_1>=0.5
if "label" not in pred.columns:
    pred["label"] = (pred["prob_1"] >= 0.5).astype(int)
pred["prob_1"] = pred["prob_1"].astype(float)
pred["prob_0"] = pred["prob_0"].astype(float)

# 定义看起来像 invalid 的桶
pred["looks_invalid"] = ((pred["label"] == 0) & (pred["prob_0"] >= LOOKS_INVALID_T))

# 计算指标的函数
def group_metrics(df):
    # confusion based on model hard label vs gt
    tn, fp, fn, tp = confusion_matrix(df["gt"], df["label"], labels=[0,1]).ravel()
    tpr = tp / (tp + fn) if (tp+fn)>0 else np.nan
    fpr = fp / (fp + tn) if (fp+tn)>0 else np.nan
    fnr = fn / (fn + tp) if (fn+tp)>0 else np.nan

    # P(gt=1 | looks_invalid)
    if df["looks_invalid"].sum() > 0:
        accept_rate_in_looks_invalid = df.loc[df["looks_invalid"], "gt"].mean()
    else:
        accept_rate_in_looks_invalid = np.nan

    # 新增：P(gt=0 | label=1) → 模型判有效但实际无效
    if (df["label"] == 1).sum() > 0:
        invalid_among_pred_valid = (df.loc[df["label"] == 1, "gt"] == 0).mean()
    else:
        invalid_among_pred_valid = np.nan

    # 新增：P(label=0 | gt=1) → 真实有效但模型拒绝
    if (df["gt"] == 1).sum() > 0:
        pred_invalid_among_true_valid = (df.loc[df["gt"] == 1, "label"] == 0).mean()
    else:
        pred_invalid_among_true_valid = np.nan

    return {
        "count": len(df),
        "mean_rep": df["reputation"].mean(),
        "TPR": tpr,
        "FPR": fpr,
        "FNR": fnr

    }


metrics = pred.groupby("group").apply(group_metrics).apply(pd.Series)
print("\n=== Group metrics ===")
print(metrics)

# 输出差异
diff = metrics.loc["high"] - metrics.loc["low"]
print("\n=== Differences high - low ===")
print(diff[["TPR","FPR","FNR"]])

# 如果需要把表写为 LaTeX-friendly 或 csv
metrics.round(3).to_csv("boundary_fairness_by_rep.csv")

# ====== 绘图部分：决策边界可视化 ======
import matplotlib.pyplot as plt

# # 仅考虑真实有效报告（gt=1）
# valids = pred[pred["gt"] == 1]

# # 各组置信度分布
# high = valids[valids["group"] == "high"]["prob_1"].dropna()
# low = valids[valids["group"] == "low"]["prob_1"].dropna()

# # 1️⃣ 画置信度分布直方图
# plt.figure(figsize=(6,4))
# plt.hist(high, bins=25, alpha=0.6, label="High reputation", density=True)
# plt.hist(low, bins=25, alpha=0.6, label="Low reputation", density=True)
# plt.xlabel("Model predicted probability (valid)")
# plt.ylabel("Density")
# plt.title("Distribution of predicted validity (gt=1)")
# plt.legend()
# plt.tight_layout()
# plt.savefig("decision_boundary_prob_dist.png", dpi=300)
# plt.close()

# 2️⃣ 计算不同阈值下的 TPR 曲线
thresholds = np.linspace(0, 1, 101)

def calc_tpr(df, t):
    tp = ((df["prob_1"] >= t) & (df["gt"] == 1)).sum()
    fn = ((df["prob_1"] < t) & (df["gt"] == 1)).sum()
    return tp / (tp + fn) if (tp + fn) > 0 else np.nan

tpr_high = [calc_tpr(pred[pred["group"] == "high"], t) for t in thresholds]
tpr_low = [calc_tpr(pred[pred["group"] == "low"], t) for t in thresholds]

# 3️⃣ 画 TPR 曲线
plt.figure(figsize=(6,4))
plt.plot(thresholds, tpr_high, label="High reputation", linewidth=2)
plt.plot(thresholds, tpr_low, label="Low reputation", linewidth=2)
plt.xlabel("Decision threshold (prob_valid ≥ threshold)")
plt.ylabel("True Positive Rate (TPR)")
plt.title("Decision Boundary Comparison")
# plt.grid(alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig("decision_boundary_tpr_curve.png", dpi=300)
plt.close()