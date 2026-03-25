# XGBoost Preprocessing Pipeline -- Walkthrough

## What Was Done

Created [preprocess.py](file:///c:/Users/adhee/Desktop/thought%20minds/thoughtminds/thoughtminds/sample/preprocess.py) that transforms [data.xlsx](file:///c:/Users/adhee/Desktop/thought%20minds/thoughtminds/thoughtminds/sample/data.xlsx) (720 rows) into train/val datasets for a 4-model XGBoost chain.

## Pipeline Steps

| Step | Action |
|---|---|
| 1. Load | Read [data.xlsx](file:///c:/Users/adhee/Desktop/thought%20minds/thoughtminds/thoughtminds/sample/data.xlsx) (720 x 19) |
| 2. Date | Parse DD-MM-YYYY, validate existing month/quarter/week_of_year, encode weekday as int |
| 3. Drop | Removed `platform` (zero-variance), `CTR/CPC/CPA/ROAS` (derived), `date`, `weekday` |
| 4. Encode | Label-encoded `campaign_type` (4), `industry` (5), `country` (7) |
| 5. Engineer | Added 9 new features (see below) |
| 6. Split | 80/20 train/val (576/144 rows, random_state=42, consistent across all models) |
| 7. Save | 8 CSVs (train+val per model) + JSON metadata |

## Engineered Features (9 new)

| Feature | Formula |
|---|---|
| `is_weekend` | weekday >= 5 |
| `ad_spend_log` | log1p(ad_spend) |
| `month_sin/cos` | cyclical encoding |
| `weekday_sin/cos` | cyclical encoding |
| `week_sin/cos` | cyclical encoding |
| `is_q4` | quarter == 4 |
| `spend_vs_industry` | ad_spend / industry mean |

## Model Chain Datasets

| Model | Features | Target | Train File | Val File |
|---|---|---|---|---|
| Model 1 | 19 base | impressions | `model1_impressions_train.csv` (576x20) | `model1_impressions_val.csv` (144x20) |
| Model 2 | 19 base + impressions | clicks | `model2_clicks_train.csv` (576x21) | `model2_clicks_val.csv` (144x21) |
| Model 3 | 19 base + impressions + clicks | conversions | `model3_conversions_train.csv` (576x22) | `model3_conversions_val.csv` (144x22) |
| Model 4 | 19 base + impressions + clicks + conversions | revenue | `model4_revenue_train.csv` (576x23) | `model4_revenue_val.csv` (144x23) |

## Output Files

All saved to `thoughtminds/sample/processed/`:

| File | Size |
|---|---|
| `model1_impressions_train.csv` | 101.7 KB |
| `model1_impressions_val.csv` | 25.6 KB |
| `model2_clicks_train.csv` | 104.5 KB |
| `model2_clicks_val.csv` | 26.3 KB |
| `model3_conversions_train.csv` | 106.6 KB |
| `model3_conversions_val.csv` | 26.8 KB |
| `model4_revenue_train.csv` | 111.5 KB |
| `model4_revenue_val.csv` | 28.1 KB |
| `label_encoders.json` | 0.8 KB |
| `feature_lists.json` | 2.4 KB |

## Post-Prediction KPIs (computed after all 4 models predict)

```
CTR  = clicks / impressions
CPC  = ad_spend / clicks
CPA  = ad_spend / conversions
ROAS = revenue / ad_spend
```
