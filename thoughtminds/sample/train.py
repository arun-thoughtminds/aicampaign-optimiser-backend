"""
XGBoost Model-Chain Training & Evaluation Pipeline
==================================================
Trains an XGBoost chained model predicting impressions -> clicks -> conversions -> revenue.
Evaluates using 5-Fold Cross-Validation on the train set, then trains final models,
and tests the 'cascade' performance on the held-out test set.
"""

import os
import json
import numpy as np
import pandas as pd
import xgboost as xgb
import pickle
from sklearn.model_selection import KFold
from sklearn.metrics import mean_squared_error, mean_absolute_error, mean_absolute_percentage_error
from sklearn.base import clone

def tolerance_accuracy(y_true, y_pred, tol=0.05):
    """Calculates the percentage of predictions within ±tol (%) of the true value."""
    # Avoid div-by-zero for 0 targets by adding a tiny epsilon
    lower_bound = y_true * (1 - tol)
    upper_bound = y_true * (1 + tol)
    correct = (y_pred >= lower_bound) & (y_pred <= upper_bound)
    return np.mean(correct) * 100


# ─── Config ──────────────────────────────────────────────────────────────────
DATA_DIR   = os.path.dirname(os.path.abspath(__file__))
PROCESSED_DIR = os.path.join(DATA_DIR, "processed")
MODELS_DIR = os.path.join(DATA_DIR, "models")
N_SPLITS = 5
RANDOM_STATE = 42

os.makedirs(MODELS_DIR, exist_ok=True)

# Define models in the exact chain order
CHAIN_CONFIG = [
    {"name": "model1_impressions", "target": "impressions", "inputs_to_replace": []},
    {"name": "model2_clicks",      "target": "clicks",      "inputs_to_replace": ["impressions"]},
    {"name": "model3_conversions", "target": "conversions", "inputs_to_replace": ["impressions", "clicks"]},
    {"name": "model4_revenue",     "target": "revenue",     "inputs_to_replace": ["impressions", "clicks", "conversions"]},
]

# Shared Base Model Params 
# (You could hyperparameter-tune these individually later)
xgb_params = {
    "n_estimators": 200,
    "learning_rate": 0.05,
    "max_depth": 5,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "random_state": RANDOM_STATE,
    "n_jobs": -1
}

# ─── 1. K-Fold Cross Validation on Train Set ────────────────────────────────
print("=" * 70)
print(f"STEP 1: {N_SPLITS}-Fold Cross Validation on Training Data (Teacher Forcing)")
print("=" * 70)

kf = KFold(n_splits=N_SPLITS, shuffle=True, random_state=RANDOM_STATE)

cv_results_summary = {}

for cfg in CHAIN_CONFIG:
    model_name = cfg["name"]
    target_col = cfg["target"]
    
    # Load training data
    train_path = os.path.join(PROCESSED_DIR, f"{model_name}_train.csv")
    df_train = pd.read_csv(train_path)
    
    X = df_train.drop(columns=[target_col]).values
    y = df_train[target_col].values
    
    print(f"\\n[{model_name}] Training CV (Target={target_col}, Features={X.shape[1]})")
    
    fold_rmses = []
    fold_maes = []
    fold_mapes = []
    fold_accs = []
    
    for fold, (train_idx, val_idx) in enumerate(kf.split(X)):
        X_tr, X_val = X[train_idx], X[val_idx]
        y_tr, y_val = y[train_idx], y[val_idx]
        
        # Fit model
        model = xgb.XGBRegressor(**xgb_params, early_stopping_rounds=20)
        model.fit(X_tr, y_tr, eval_set=[(X_val, y_val)], verbose=False)
        
        # Predict
        preds = model.predict(X_val)
        
        # We must clip negative predictions to 0 for these metrics, since they cannot be negative
        preds = np.clip(preds, 0, None)
        
        rmse = np.sqrt(mean_squared_error(y_val, preds))
        mae = mean_absolute_error(y_val, preds)
        mape = mean_absolute_percentage_error(y_val, preds) * 100
        acc5 = tolerance_accuracy(y_val, preds, tol=0.05)
        
        fold_rmses.append(rmse)
        fold_maes.append(mae)
        fold_mapes.append(mape)
        fold_accs.append(acc5)
        
    print(f"  CV Results -> RMSE: {np.mean(fold_rmses):.2f} (±{np.std(fold_rmses):.2f}) | MAE: {np.mean(fold_maes):.2f} | MAPE: {np.mean(fold_mapes):.2f}% | Acc(±5%): {np.mean(fold_accs):.2f}%")
    cv_results_summary[model_name] = {
        "rmse": float(np.mean(fold_rmses)), 
        "mae": float(np.mean(fold_maes)),
        "mape_pct": float(np.mean(fold_mapes)),
        "accuracy_5pct": float(np.mean(fold_accs))
    }

# ─── 2. Final Training on 100% of Train Set ─────────────────────────────────
print("\\n" + "=" * 70)
print("STEP 2: Training Final Models on Full Train Set")
print("=" * 70)

final_models = {}

for cfg in CHAIN_CONFIG:
    model_name = cfg["name"]
    target_col = cfg["target"]
    
    # Load training data
    train_path = os.path.join(PROCESSED_DIR, f"{model_name}_train.csv")
    df_train = pd.read_csv(train_path)
    
    X = df_train.drop(columns=[target_col])
    y = df_train[target_col]
    feature_names = list(X.columns)
    
    # Fit model on ALL train data
    model = xgb.XGBRegressor(**xgb_params)
    model.fit(X, y, verbose=False)
    
    final_models[model_name] = {
        "model": model,
        "features": feature_names,
        "target": target_col
    }
    
    # Save model as pickle
    model_path = os.path.join(MODELS_DIR, f"{model_name}.pkl")
    with open(model_path, "wb") as f:
        pickle.dump(model, f)
    print(f"  [OK] Saved -> {model_path}")

# ─── 3. Cascade Evaluation on Test Set ──────────────────────────────────────
print("\\n" + "=" * 70)
print("STEP 3: Cascade Evaluation on Held-Out Test Set")
print("=" * 70)

cascade_preds = {}
test_metrics = {}

for cfg in CHAIN_CONFIG:
    model_name = cfg["name"]
    target_col = cfg["target"]
    inputs_to_replace = cfg["inputs_to_replace"]
    
    # Load test data
    test_path = os.path.join(PROCESSED_DIR, f"{model_name}_test.csv")
    df_test = pd.read_csv(test_path)
    
    # The true target
    y_true = df_test[target_col].values
    
    # The features
    X_test = df_test.drop(columns=[target_col]).copy()
    
    # CRITICAL: Overwrite the 'true' previous targets with our 'predicted' previous targets (Cascade)
    for prev_target in inputs_to_replace:
        if prev_target in cascade_preds:
            X_test[prev_target] = cascade_preds[prev_target]
            
    # Predict
    model = final_models[model_name]["model"]
    preds = model.predict(X_test)
    preds = np.clip(preds, 0, None)  # Prevent negative predictions
    
    # Store predictions to feed into the NEXT model
    cascade_preds[target_col] = preds
    
    # Evaluate
    rmse = np.sqrt(mean_squared_error(y_true, preds))
    mae = mean_absolute_error(y_true, preds)
    mape = mean_absolute_percentage_error(y_true, preds) * 100
    acc5 = tolerance_accuracy(y_true, preds, tol=0.05)
    
    print(f"\\n[{model_name}] Test Set Cascade Metrics")
    print(f"  RMSE: {rmse:.2f} | MAE: {mae:.2f} | MAPE: {mape:.2f}% | Acc(±5%): {acc5:.2f}%")
    
    test_metrics[model_name] = {
        "rmse": float(rmse), 
        "mae": float(mae), 
        "mape_pct": float(mape),
        "accuracy_5pct": float(acc5)
    }

# Save test metrics
with open(os.path.join(MODELS_DIR, "test_metrics.json"), "w") as f:
    json.dump({
        "cv_results": cv_results_summary,
        "test_cascade_results": test_metrics
    }, f, indent=2)

# ─── 4. Post-Prediction KPIs (Test Set) ─────────────────────────────────────
print("\\n" + "=" * 70)
print("STEP 4: Post-Prediction KPIs (Test Set vs Truth)")
print("=" * 70)

# We need ad_spend for CPC, CPA, ROAS. We can grab it from any test file.
df_test = pd.read_csv(os.path.join(PROCESSED_DIR, "model1_impressions_test.csv"))
ad_spend = df_test["ad_spend"].values

# True values from the loaded predictions (last model loaded is revenue)
true_impressions = pd.read_csv(os.path.join(PROCESSED_DIR, "model1_impressions_test.csv"))["impressions"].values
true_clicks      = pd.read_csv(os.path.join(PROCESSED_DIR, "model2_clicks_test.csv"))["clicks"].values
true_conversions = pd.read_csv(os.path.join(PROCESSED_DIR, "model3_conversions_test.csv"))["conversions"].values
true_revenue     = pd.read_csv(os.path.join(PROCESSED_DIR, "model4_revenue_test.csv"))["revenue"].values

pred_impressions = cascade_preds["impressions"]
pred_clicks      = cascade_preds["clicks"]
pred_conversions = cascade_preds["conversions"]
pred_revenue     = cascade_preds["revenue"]

# Helper to safely divide
def safe_div(num, den):
    return np.where(den == 0, 0, num / den)

# KPI Formulas
true_ctr  = safe_div(true_clicks, true_impressions)
pred_ctr  = safe_div(pred_clicks, pred_impressions)

true_cpc  = safe_div(ad_spend, true_clicks)
pred_cpc  = safe_div(ad_spend, pred_clicks)

# Need to avoid divide by zero if a conversion is 0
true_cpa  = safe_div(ad_spend, np.maximum(true_conversions, 1))
pred_cpa  = safe_div(ad_spend, np.maximum(pred_conversions, 1))

true_roas = safe_div(true_revenue, ad_spend)
pred_roas = safe_div(pred_revenue, ad_spend)

print(f"{'KPI':<10} | {'True Mean':<12} | {'Pred Mean':<12} | {'Mean Abs Diff':<15} | {'Acc(±5%)':<10}")
print("-" * 70)

metrics_kpi = [
    ("CTR", true_ctr, pred_ctr),
    ("CPC", true_cpc, pred_cpc),
    ("CPA", true_cpa, pred_cpa),
    ("ROAS", true_roas, pred_roas)
]

for name, tr, pr in metrics_kpi:
    diff = np.mean(np.abs(tr - pr))
    acc = tolerance_accuracy(tr, pr, tol=0.05)
    print(f"{name:<10} | {np.mean(tr):<12.4f} | {np.mean(pr):<12.4f} | {diff:<15.4f} | {acc:<10.2f}%")

print("\\n[OK] Training completed successfully!")
