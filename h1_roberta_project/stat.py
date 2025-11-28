import pandas as pd

df = pd.read_csv("./predictions.csv")

tp = ((df["ground_truth"] == 1) & (df["prediction"] == 1)).sum()
tn = ((df["ground_truth"] == 0) & (df["prediction"] == 0)).sum()
fp = ((df["ground_truth"] == 0) & (df["prediction"] == 1)).sum()
fn = ((df["ground_truth"] == 1) & (df["prediction"] == 0)).sum()

print("TP:", tp)
print("TN:", tn)
print("FP:", fp)
print("FN:", fn)
