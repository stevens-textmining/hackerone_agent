import pandas as pd
import os


df = pd.read_csv("/home/jzheng36/hackerone/h1_roberta_project/predictions.csv")
# df = pd.read_csv("./classification_results.csv")

# ## 只计算 Information Disclosure
# folder = "/home/jzheng36/code/hackerone/organized_reports/Information_Disclosure"
# report_ids = {os.path.splitext(f)[0] for f in os.listdir(folder) if f.endswith(".json")}
# df = df[df["report_id"].astype(str).isin(report_ids)]


def clean_tensor_id(x):
    x = str(x)
    if x.startswith("tensor(") and x.endswith(")"):
        return x[7:-1]   # 只保留括号里的数字
    return x

df["report_id"] = df["report_id"].apply(clean_tensor_id)

## 只计算 curl
curl_df = pd.read_csv("/home/jzheng36/hackerone/curl_full_data.csv")
curl_ids = set(curl_df["report_id"].astype(str))

df = df[df["report_id"].astype(str).isin(curl_ids)]
# df.to_csv("./deepseek_results_curl.csv", index=False)

# df = df[df["gt"] == 0]  # 只计算正样本的 agreement rate
# 计算 agreement rate
agreement_rate = (df["gt"] == df["label"]).mean()

print(agreement_rate)
# all 0.8208609937638303, invalid 0.25214285714285717, valid 0.9140716459845469
# ds  all 0.775799637899819, invalid 0.45357142857142857, valid 0.8286115663778975

tp = ((df["gt"] == 1) & (df["label"] == 1)).sum()
tn = ((df["gt"] == 0) & (df["label"] == 0)).sum()
fp = ((df["gt"] == 0) & (df["label"] == 1)).sum()
fn = ((df["gt"] == 1) & (df["label"] == 0)).sum()

print("TP:", tp)
print("TN:", tn)
print("FP:", fp)
print("FN:", fn)

