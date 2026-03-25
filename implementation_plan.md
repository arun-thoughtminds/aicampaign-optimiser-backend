# XGBoost Model-Chain Preprocessing Pipeline

Preprocess the Excel data ([data.xlsx](file:///c:/Users/adhee/Desktop/thought%20minds/thoughtminds/thoughtminds/sample/data.xlsx), 720 rows × 19 columns) for a **chained XGBoost model pipeline** that predicts impressions → clicks → conversions → revenue, then computes derived KPIs.

## Data Summary

| Column | Type | Unique | Notes |
|---|---|---|---|
| `date` | object (DD-MM-YYYY) | 307 | Will be parsed for features |
| `platform` | object | **1** (Google Ads only) | ⚠️ Zero variance — will **drop** |
| `campaign_type` | object | 4 | Search, Shopping, Video, Display |
| `industry` | object | 5 | Fintech, SaaS, Healthcare, EdTech, E-commerce |
| `country` | object | 7 | UAE, USA, Canada, Australia, India, UK, Germany |
| `impressions` | int64 | 719 | **Target for Model 1** |
| `clicks` | int64 | 695 | **Target for Model 2** |
| `CTR` | float64 | 372 | Derived metric (postprocess) |
| `CPC` | float64 | 269 | Derived metric (postprocess) |
| `ad_spend` | float64 | 720 | Input feature (= budget) |
| `conversions` | int64 | 353 | **Target for Model 3** |
| `CPA` | float64 | 690 | Derived metric (postprocess) |
| `revenue` | float64 | 719 | **Target for Model 4** |
| `ROAS` | float64 | 486 | Derived metric (postprocess) |
| `month` | int64 | 12 | Already extracted |
| `quarter` | int64 | 4 | Already extracted |
| `weekday` | object | 7 | Needs encoding |
| `week_of_year` | int64 | 52 | Already extracted |
| `holiday` | bool | 2 | Already available |

**No null values** in any column.

---

## Proposed Changes

### Preprocessing Script

#### [NEW] [preprocess.py](file:///c:/Users/adhee/Desktop/thought%20minds/thoughtminds/thoughtminds/sample/preprocess.py)

A single Python script that reads [data.xlsx](file:///c:/Users/adhee/Desktop/thought%20minds/thoughtminds/thoughtminds/sample/data.xlsx), preprocesses it, and outputs 4 train-ready CSV files (one per model in the chain). The script will:

**Step 1 — Parse date & extract date features**
- Parse `date` column (DD-MM-YYYY) to datetime
- The columns `month`, `quarter`, `week_of_year` already exist — validate they match the parsed date
- Encode `weekday` as an integer (Monday=0 … Sunday=6)
- Add cyclical sin/cos encoding for `month`, `weekday`, `week_of_year` (helps tree models generalize across year boundaries)

**Step 2 — Drop zero-variance & derived columns**
- Drop `platform` (only "Google Ads" — no information)
- Drop pre-computed `CTR`, `CPC`, `CPA`, `ROAS` (these are post-prediction derived metrics, **not** model inputs)
- Drop raw `date` column after feature extraction

**Step 3 — Encode categorical features**
- **Label Encode**: `campaign_type`, `industry`, `country` (XGBoost handles ordinal-encoded categoricals well)
- Save the label encoder mappings to a JSON file for inference-time decoding

**Step 4 — Engineer new features from existing inputs**

> [!IMPORTANT]
> These are the **additional features** you asked about. All are derivable from the input set.

| New Feature | Formula | Rationale |
|---|---|---|
| `is_weekend` | 1 if weekday ∈ {5,6} | Weekend campaigns perform differently |
| `ad_spend_log` | log1p(ad_spend) | Reduce skew in budget distribution |
| `month_sin` / `month_cos` | sin/cos(2π × month/12) | Cyclical time encoding |
| `weekday_sin` / `weekday_cos` | sin/cos(2π × weekday/7) | Cyclical day encoding |
| `week_sin` / `week_cos` | sin/cos(2π × week_of_year/52) | Cyclical week encoding |
| `is_q4` | 1 if quarter == 4 | Q4 (holiday season) spending surge |
| `spend_per_industry_mean` | ad_spend / industry group mean | Relative spending within industry |

**Step 5 — Prepare model-specific datasets**

Each model in the chain receives the previous model's prediction as an additional input:

| Model | Target | Input features |
|---|---|---|
| Model 1: Impressions | `impressions` | base features (ad_spend, industry, country, campaign_type, date features, engineered features) |
| Model 2: Clicks | `clicks` | base features + `impressions` (predicted by Model 1) |
| Model 3: Conversions | `conversions` | base features + `impressions` + `clicks` (predicted by Models 1-2) |
| Model 4: Revenue | `revenue` | base features + `impressions` + `clicks` + `conversions` (predicted by Models 1-3) |

**Step 6 — Output**
- Save 4 CSVs: `model1_impressions.csv`, `model2_clicks.csv`, `model3_conversions.csv`, `model4_revenue.csv`
- Save `label_encoders.json` with category mappings
- Save `feature_lists.json` documenting which columns are inputs for each model
- Print a summary of shapes, feature names, and target statistics

---

## Verification Plan

### Automated Tests
Run the preprocessing script and validate output:
```
python c:\Users\adhee\Desktop\thought minds\thoughtminds\thoughtminds\sample\preprocess.py
```

Then run a validation script that checks:
1. All 4 output CSVs exist and have 720 rows
2. No null/NaN values in any output
3. Correct number of features per model
4. Label encoder JSON is valid and maps back correctly
5. Cyclical features are in [-1, 1] range
6. Target columns are present in each dataset

### Manual Verification
- Open any output CSV in Excel and visually confirm features look correct
