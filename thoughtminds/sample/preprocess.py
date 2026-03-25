"""
XGBoost Model-Chain Preprocessing Pipeline
===========================================
Reads data.xlsx -> engineers features -> splits train/test -> outputs 4 model-chain CSVs.

Model Chain:
  Model 1: predict impressions
  Model 2: predict clicks       (uses predicted impressions as input)
  Model 3: predict conversions   (uses predicted impressions + clicks)
  Model 4: predict revenue       (uses predicted impressions + clicks + conversions)

Post-prediction KPIs:
  CTR  = clicks / impressions
  CPC  = budget / clicks
  CPA  = budget / conversions
  ROAS = revenue / budget
"""

import os
import json
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder

# ─── Config ──────────────────────────────────────────────────────────────────
DATA_DIR   = os.path.dirname(os.path.abspath(__file__))
INPUT_FILE = os.path.join(DATA_DIR, "data.xlsx")
OUTPUT_DIR = os.path.join(DATA_DIR, "processed")
RANDOM_STATE = 42
TEST_SIZE    = 0.2   # 80/20 train/test split (train will be used for K-fold CV)

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ─── 1. Load Data ────────────────────────────────────────────────────────────
print("=" * 70)
print("STEP 1: Loading data")
print("=" * 70)

df = pd.read_excel(INPUT_FILE)
print(f"  Loaded {df.shape[0]} rows x {df.shape[1]} columns")

# ─── 2. Parse Date ───────────────────────────────────────────────────────────
print("\nSTEP 2: Parsing date column")

df["date"] = pd.to_datetime(df["date"], format="%d-%m-%Y")

# Validate existing date features match parsed date
assert (df["month"] == df["date"].dt.month).all(),        "month mismatch!"
assert (df["quarter"] == df["date"].dt.quarter).all(),     "quarter mismatch!"
assert (df["week_of_year"] == df["date"].dt.isocalendar().week.astype(int)).all(), "week_of_year mismatch!"
print("  [OK] Existing month/quarter/week_of_year validated against parsed date")

# Encode weekday as integer (Monday=0 ... Sunday=6)
weekday_map = {
    "Monday": 0, "Tuesday": 1, "Wednesday": 2, "Thursday": 3,
    "Friday": 4, "Saturday": 5, "Sunday": 6,
}
df["weekday_num"] = df["weekday"].map(weekday_map)
print("  [OK] weekday encoded as integer (Mon=0 ... Sun=6)")

# ─── 3. Drop Zero-Variance & Derived Columns ────────────────────────────────
print("\nSTEP 3: Dropping unnecessary columns")

drop_cols = [
    "platform",   # Only 'Google Ads' -- zero variance
    "CTR",        # Derived metric (post-prediction)
    "CPC",        # Derived metric (post-prediction)
    "CPA",        # Derived metric (post-prediction)
    "ROAS",       # Derived metric (post-prediction)
    "date",       # Already extracted all features
    "weekday",    # Replaced by weekday_num
]
df.drop(columns=drop_cols, inplace=True)
print(f"  Dropped: {drop_cols}")

# ─── 4. Label Encode Categoricals ───────────────────────────────────────────
print("\nSTEP 4: Label encoding categorical features")

cat_cols = ["campaign_type", "industry", "country"]
label_encoders = {}

for col in cat_cols:
    le = LabelEncoder()
    df[col] = le.fit_transform(df[col])
    label_encoders[col] = {
        "classes": le.classes_.tolist(),
        "mapping": {cls: int(idx) for idx, cls in enumerate(le.classes_)},
    }
    print(f"  {col}: {label_encoders[col]['mapping']}")

# Save encoders
enc_path = os.path.join(OUTPUT_DIR, "label_encoders.json")
with open(enc_path, "w") as f:
    json.dump(label_encoders, f, indent=2)
print(f"  [OK] Saved label encoders -> {enc_path}")

# ─── 5. Feature Engineering ─────────────────────────────────────────────────
print("\nSTEP 5: Engineering new features")

# 5a. Weekend flag
df["is_weekend"] = (df["weekday_num"] >= 5).astype(int)
print("  + is_weekend (1 if Sat/Sun)")

# 5b. Log-transformed ad spend (reduce right-skew)
df["ad_spend_log"] = np.log1p(df["ad_spend"])
print("  + ad_spend_log = log1p(ad_spend)")

# 5c. Cyclical encoding for month
df["month_sin"] = np.sin(2 * np.pi * df["month"] / 12)
df["month_cos"] = np.cos(2 * np.pi * df["month"] / 12)
print("  + month_sin, month_cos")

# 5d. Cyclical encoding for weekday
df["weekday_sin"] = np.sin(2 * np.pi * df["weekday_num"] / 7)
df["weekday_cos"] = np.cos(2 * np.pi * df["weekday_num"] / 7)
print("  + weekday_sin, weekday_cos")

# 5e. Cyclical encoding for week of year
df["week_sin"] = np.sin(2 * np.pi * df["week_of_year"] / 52)
df["week_cos"] = np.cos(2 * np.pi * df["week_of_year"] / 52)
print("  + week_sin, week_cos")

# 5f. Q4 flag (holiday-season spending surge)
df["is_q4"] = (df["quarter"] == 4).astype(int)
print("  + is_q4 (quarter == 4)")

# 5g. Relative spend within industry (spend / industry mean)
industry_mean_spend = df.groupby("industry")["ad_spend"].transform("mean")
df["spend_vs_industry"] = df["ad_spend"] / industry_mean_spend
print("  + spend_vs_industry (ad_spend / industry group mean)")

# 5h. Holiday as int
df["holiday"] = df["holiday"].astype(int)
print("  [OK] holiday cast to int")

print(f"\n  Final column count: {df.shape[1]}")

# ─── 6. Define Feature Sets for Each Model ──────────────────────────────────
print("\nSTEP 6: Defining model-chain feature sets")

# Base features (inputs that are known before prediction)
base_features = [
    "ad_spend", "campaign_type", "industry", "country",
    "month", "quarter", "weekday_num", "week_of_year", "holiday",
    # Engineered
    "is_weekend", "ad_spend_log",
    "month_sin", "month_cos",
    "weekday_sin", "weekday_cos",
    "week_sin", "week_cos",
    "is_q4", "spend_vs_industry",
]

# Targets in chain order
targets = ["impressions", "clicks", "conversions", "revenue"]

# Each model adds previous targets as cascading features
model_configs = {
    "model1_impressions":  {"features": base_features,                                                        "target": "impressions"},
    "model2_clicks":       {"features": base_features + ["impressions"],                                      "target": "clicks"},
    "model3_conversions":  {"features": base_features + ["impressions", "clicks"],                             "target": "conversions"},
    "model4_revenue":      {"features": base_features + ["impressions", "clicks", "conversions"],              "target": "revenue"},
}

for name, cfg in model_configs.items():
    print(f"  {name}: {len(cfg['features'])} features -> target: {cfg['target']}")

# ─── 7. Train / Test Split ──────────────────────────────────────────────────
print(f"\nSTEP 7: Splitting into train ({int((1-TEST_SIZE)*100)}%) / test ({int(TEST_SIZE*100)}%)")

# Use a SINGLE consistent split across all 4 models so rows align
train_idx, test_idx = train_test_split(
    df.index,
    test_size=TEST_SIZE,
    random_state=RANDOM_STATE,
    shuffle=True,
)
print(f"  Train (for K-fold CVS): {len(train_idx)} rows  |  Hold-out Test: {len(test_idx)} rows")

# ─── 8. Save Model-Specific Datasets ────────────────────────────────────────
print("\nSTEP 8: Saving train/test CSVs per model")

feature_lists = {}

for name, cfg in model_configs.items():
    cols = cfg["features"] + [cfg["target"]]
    subset = df[cols]

    train_df = subset.loc[train_idx]
    test_df  = subset.loc[test_idx]

    train_path = os.path.join(OUTPUT_DIR, f"{name}_train.csv")
    test_path  = os.path.join(OUTPUT_DIR, f"{name}_test.csv")

    train_df.to_csv(train_path, index=False)
    test_df.to_csv(test_path, index=False)

    feature_lists[name] = {
        "features": cfg["features"],
        "target": cfg["target"],
        "train_shape": list(train_df.shape),
        "test_shape": list(test_df.shape),
    }

    print(f"  {name}:")
    print(f"    Train -> {train_path}  ({train_df.shape[0]}x{train_df.shape[1]})")
    print(f"    Test  -> {test_path}  ({test_df.shape[0]}x{test_df.shape[1]})")

# Save feature lists
fl_path = os.path.join(OUTPUT_DIR, "feature_lists.json")
with open(fl_path, "w") as f:
    json.dump(feature_lists, f, indent=2)
print(f"\n  [OK] Saved feature lists -> {fl_path}")

# ─── 9. Summary ─────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("PREPROCESSING COMPLETE")
print("=" * 70)

print(f"\nOutput directory: {OUTPUT_DIR}")
print(f"Files generated:")
for fname in sorted(os.listdir(OUTPUT_DIR)):
    fpath = os.path.join(OUTPUT_DIR, fname)
    size_kb = os.path.getsize(fpath) / 1024
    print(f"  {fname:40s}  ({size_kb:.1f} KB)")

print(f"\nTrain/Test split: {len(train_idx)}/{len(test_idx)} (random_state={RANDOM_STATE})")
print(f"Base features ({len(base_features)}): {base_features}")

print("\n-- Target Statistics --")
for t in targets:
    print(f"  {t:15s}  mean={df[t].mean():>12.2f}   std={df[t].std():>12.2f}   "
          f"min={df[t].min():>10.2f}   max={df[t].max():>12.2f}")

print("\n-- Post-Prediction KPI Formulas --")
print("  CTR  = clicks / impressions")
print("  CPC  = ad_spend / clicks")
print("  CPA  = ad_spend / conversions")
print("  ROAS = revenue / ad_spend")
print("\nDone!")
