"""
Interactive Inference Script for XGBoost Model Chain
====================================================
Prompts the user for campaign inputs and cascade-predicts:
  Impressions -> Clicks -> Conversions -> Revenue
Then computes KPIs (CTR, CPC, CPA, ROAS).
"""

import os
import json
import warnings
import numpy as np
import pandas as pd
import xgboost as xgb
import pickle
from datetime import datetime

# Suppress sklearn/xgboost warnings for cleaner CLI
warnings.filterwarnings("ignore")

DATA_DIR = os.path.dirname(os.path.abspath(__file__))
PROCESSED_DIR = os.path.join(DATA_DIR, "processed")
MODELS_DIR = os.path.join(DATA_DIR, "models")

# Load Label Encoders
enc_path = os.path.join(PROCESSED_DIR, "label_encoders.json")
try:
    with open(enc_path, "r") as f:
        LE_DICT = json.load(f)
except FileNotFoundError:
    print(f"Error: {enc_path} not found. Run preprocessing first.")
    exit(1)

# Helper to encode category
def encode_cat(col, val):
    mapping = LE_DICT[col]["mapping"]
    if val not in mapping:
        print(f"Warning: '{val}' unseen in training for {col}. Defaulting to 0.")
        return 0
    return mapping[val]

# Load Models
def load_models():
    models = {}
    names = ["model1_impressions", "model2_clicks", "model3_conversions", "model4_revenue"]
    for name in names:
        path = os.path.join(MODELS_DIR, f"{name}.pkl")
        if not os.path.exists(path):
            print(f"Error: {path} not found. Run train.py first.")
            exit(1)
        with open(path, "rb") as f:
            model = pickle.load(f)
        models[name] = model
    return models

# ─── 1. Get User Input ────────────────────────────────────────────────────────
def get_user_input():
    print("\\n===" + " XGBoost Campaign Predictor ".center(40, "=") + "===")
    print("Enter the details of your requested campaign:")
    
    # Ad Spend
    while True:
        try:
            spend_str = input("  1. Ad Budget ($) [e.g., 5000]: ").strip()
            ad_spend = float(spend_str)
            break
        except ValueError:
            print("     Invalid amount. Enter a number.")

    # Date
    while True:
        date_str = input("  2. Start Date (DD-MM-YYYY) [e.g., 15-11-2024]: ").strip()
        try:
            dt = datetime.strptime(date_str, "%d-%m-%Y")
            break
        except ValueError:
            print("     Invalid format. Use DD-MM-YYYY.")

    # Campaign Type
    valid_camps = LE_DICT["campaign_type"]["classes"]
    while True:
        print(f"     Valid types: {', '.join(valid_camps)}")
        camp_str = input("  3. Campaign Type: ").strip()
        if camp_str in valid_camps:
            break
        print("     Invalid campaign type.")

    # Industry
    valid_inds = LE_DICT["industry"]["classes"]
    while True:
        print(f"     Valid industries: {', '.join(valid_inds)}")
        ind_str = input("  4. Industry: ").strip()
        if ind_str in valid_inds:
            break
        print("     Invalid industry.")

    # Country
    valid_ctrys = LE_DICT["country"]["classes"]
    while True:
        print(f"     Valid countries: {', '.join(valid_ctrys)}")
        ctry_str = input("  5. Country: ").strip()
        if ctry_str in valid_ctrys:
            break
        print("     Invalid country.")

    # Holiday (optional)
    holi_str = input("  6. Is it a major holiday? (y/n) [n]: ").strip().lower()
    holiday = 1 if holi_str == "y" else 0

    return {
        "ad_spend": ad_spend,
        "date_obj": dt,
        "campaign_type": camp_str,
        "industry": ind_str,
        "country": ctry_str,
        "holiday": holiday
    }

# ─── 2. Preprocess Input ──────────────────────────────────────────────────────
def preprocess_input(ui):
    dt = ui["date_obj"]
    
    # Basic date extractions
    month = dt.month
    quarter = (month - 1) // 3 + 1
    weekday_num = dt.weekday()  # Monday=0, Sunday=6
    week_of_year = dt.isocalendar()[1]
    
    # Encode categoricals
    camp_enc = encode_cat("campaign_type", ui["campaign_type"])
    ind_enc = encode_cat("industry", ui["industry"])
    ctry_enc = encode_cat("country", ui["country"])
    
    # Engineered features
    is_weekend = 1 if weekday_num >= 5 else 0
    ad_spend_log = np.log1p(ui["ad_spend"])
    
    month_sin = np.sin(2 * np.pi * month / 12)
    month_cos = np.cos(2 * np.pi * month / 12)
    
    weekday_sin = np.sin(2 * np.pi * weekday_num / 7)
    weekday_cos = np.cos(2 * np.pi * weekday_num / 7)
    
    week_sin = np.sin(2 * np.pi * week_of_year / 52)
    week_cos = np.cos(2 * np.pi * week_of_year / 52)
    
    is_q4 = 1 if quarter == 4 else 0
    
    # spend_vs_industry (Hack: We need the mean spend of the industry from the training phase)
    # If we don't have it, we can approximate that it's 1.0 or read the original dataset.
    # To be precise, let's load the training set quickly to get the mean.
    try:
        df_train = pd.read_csv(os.path.join(PROCESSED_DIR, "model1_impressions_train.csv"))
        # The 'industry' is already encoded in the CSV, filter by ind_enc
        ind_mean = df_train[df_train["industry"] == ind_enc]["ad_spend"].mean()
        spend_vs_industry = ui["ad_spend"] / ind_mean if not np.isnan(ind_mean) else 1.0
    except:
        spend_vs_industry = 1.0
        
    return {
        "ad_spend": ui["ad_spend"],
        "campaign_type": camp_enc,
        "industry": ind_enc,
        "country": ctry_enc,
        "month": month,
        "quarter": quarter,
        "weekday_num": weekday_num,
        "week_of_year": week_of_year,
        "holiday": ui["holiday"],
        "is_weekend": is_weekend,
        "ad_spend_log": ad_spend_log,
        "month_sin": month_sin,
        "month_cos": month_cos,
        "weekday_sin": weekday_sin,
        "weekday_cos": weekday_cos,
        "week_sin": week_sin,
        "week_cos": week_cos,
        "is_q4": is_q4,
        "spend_vs_industry": spend_vs_industry
    }

# ─── 3. Run Cascaded Inference ────────────────────────────────────────────────
def run_predictions():
    # Load feature configurations
    feat_path = os.path.join(PROCESSED_DIR, "feature_lists.json")
    with open(feat_path, "r") as f:
        config = json.load(f)
        
    models = load_models()
        
    while True:
        ui = get_user_input()
        base_features = preprocess_input(ui)
        budget = ui["ad_spend"]
        
        print("\\n" + "-"*46)
        print(">>> PREDICTING ONE BY ONE (CASCADE) <<<".center(46))
        
        # We must build the input row (DataFrame) sequentially as requested
        
        # 1. Impressions
        cols1 = config["model1_impressions"]["features"]
        row1 = pd.DataFrame([{c: base_features[c] for c in cols1}])
        pred_imp = max(0, models["model1_impressions"].predict(row1)[0])
        print(f"  [Model 1] Computed Impressions: {int(pred_imp):,}")
        
        # 2. Clicks (needs base + impressions)
        base_features["impressions"] = pred_imp
        cols2 = config["model2_clicks"]["features"]
        row2 = pd.DataFrame([{c: base_features[c] for c in cols2}])
        pred_cli = max(0, models["model2_clicks"].predict(row2)[0])
        print(f"  [Model 2] Computed Clicks:      {int(pred_cli):,}")
        
        # 3. Conversions (needs base + imp + clicks)
        base_features["clicks"] = pred_cli
        cols3 = config["model3_conversions"]["features"]
        row3 = pd.DataFrame([{c: base_features[c] for c in cols3}])
        pred_cv = max(0, models["model3_conversions"].predict(row3)[0])
        print(f"  [Model 3] Computed Conversions: {int(pred_cv):,}")
        
        # 4. Revenue (needs base + imp + clicks + cv)
        base_features["conversions"] = pred_cv
        cols4 = config["model4_revenue"]["features"]
        row4 = pd.DataFrame([{c: base_features[c] for c in cols4}])
        pred_rev = max(0, models["model4_revenue"].predict(row4)[0])
        print(f"  [Model 4] Computed Revenue:     ${pred_rev:,.2f}")
        
        # derived KPIs
        ctr = (pred_cli / pred_imp) if pred_imp > 0 else 0
        cpc = (budget / pred_cli) if pred_cli > 0 else 0
        cpa = (budget / pred_cv) if pred_cv > 0 else 0
        roas = (pred_rev / budget) if budget > 0 else 0
        
        print("\\n" + "==== PREDICTED PERFORMANCE KPIs ====".center(46))
        print(f"  CTR:  {ctr*100:.2f}%")
        print(f"  CPC:  ${cpc:.2f}")
        print(f"  CPA:  ${cpa:.2f}")
        print(f"  ROAS: {roas:.2f}x")
        print("="*46)
        
        again = input("\\nRun another prediction? (y/n) [n]: ").strip().lower()
        if again != 'y':
            print("Exiting. Goodbye!")
            break

if __name__ == "__main__":
    run_predictions()
