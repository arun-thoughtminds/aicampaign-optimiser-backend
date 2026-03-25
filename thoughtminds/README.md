# ThoughtMinds — AI Campaign Optimisation Platform

Real-time AI co-pilot for paid ad campaigns. Monitors Google Ads and Meta Ads every 30 minutes, detects underperformance using ML, reasons about signals with Claude (Anthropic), and executes approved budget changes via ad platform APIs.

## Quick Start

```bash
# 1. Clone and enter the project
cd thoughtminds

# 2. Create virtual environment
python -m venv venv
venv\Scripts\activate   # Windows
# source venv/bin/activate  # macOS/Linux

# 3. Install dependencies
pip install -e ".[dev]"

# 4. Set up environment
copy .env.example .env
# Edit .env with your API keys (optional — runs in mock mode by default)

# 5. Start the API server
uvicorn api.app:app --reload --port 8000
```

Open **http://localhost:8000/docs** for the Swagger UI.

## Architecture

```
Data Ingestion → ML Pipeline → Claude Agent → Slack/Email → Action Layer
     ↓               ↓              ↓              ↓             ↓
Google/Meta      Anomaly +       Reasoning +    Approve/      Budget shift
  APIs         Prediction       Composition   Reject/Snooze   / Pause
     ↓               ↓              ↓              ↓             ↓
  campaign_metrics  ModelOutput   Alert Message  AlertHistory  actions_log
```

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/clients/` | Onboard a new client |
| `POST` | `/api/clients/{id}/backfill` | Trigger 90-day data backfill |
| `POST` | `/api/clients/{id}/poll` | Manual ingestion poll |
| `POST` | `/api/clients/{id}/run-pipeline` | Run ML pipeline + Claude |
| `GET`  | `/api/alerts/{client_id}` | Get alert history |
| `GET`  | `/api/actions/{client_id}` | Get action log |
| `GET`  | `/api/billing/{client_id}/invoice` | Generate monthly invoice |
| `GET`  | `/api/billing/{client_id}/baseline-report` | Get baseline report |
| `POST` | `/api/billing/{client_id}/sign-baseline` | Sign baseline for go-live |
| `GET`  | `/api/health` | Health check |

## Demo Walkthrough

```bash
# 1. Start the server
uvicorn api.app:app --reload --port 8000

# 2. Create a demo client
curl -X POST http://localhost:8000/api/clients/ \
  -H "Content-Type: application/json" \
  -d '{"name": "Demo Corp", "industry": "SaaS", "monthly_budget_usd": 50000}'

# 3. Backfill sample data (uses synthetic data in mock mode)
curl -X POST http://localhost:8000/api/clients/{client_id}/backfill?days=30

# 4. Run the ML pipeline
curl -X POST http://localhost:8000/api/clients/{client_id}/run-pipeline

# 5. Check alerts
curl http://localhost:8000/api/alerts/{client_id}
```

## Running Tests

```bash
pytest tests/ -v
```

## Project Structure

```
thoughtminds/
├── config/          Settings (Pydantic, env-based)
├── database/        SQLAlchemy models, connection
├── ingestion/       Google/Meta connectors, scheduler, stubs
├── ml/              Anomaly detection, prediction, pacing, scoring
├── claude_agent/    Prompt builder, decision engine, alert formatter
├── slack_bot/       Slack Bolt bot, Block Kit messages, handlers
├── actions/         Google/Meta API executors, action routing
├── billing/         Fee calculation, baseline reports
├── api/             FastAPI app, route handlers
└── tests/           Comprehensive test suite
```

## Configuration

All config is via environment variables (`.env` file). Key settings:

- `DATABASE_URL` — SQLite for dev, PostgreSQL for production
- `GOOGLE_ADS_MOCK_MODE` / `META_ADS_MOCK_MODE` — `true` uses synthetic data
- `ANTHROPIC_API_KEY` — Claude API key (optional; uses fallback formatting without it)
- `SLACK_BOT_TOKEN` — Slack integration (optional; logs to console without it)

## Mock Mode

All external services run in mock mode by default:
- **Google/Meta connectors** generate realistic synthetic data with degradation patterns
- **Claude agent** uses a built-in alert formatter when no API key is set
- **Slack bot** logs messages to console when no token is configured
- **Action executors** simulate successful API responses

To activate live APIs, set the corresponding credentials in `.env` and set mock mode to `false`.
