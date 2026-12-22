# GridSense AI — Energy Demand Forecasting & Grid Monitoring

AI-powered energy demand forecasting and grid monitoring platform built for the **Odisha Energy Innovation Hackathon 2027**.

## Architecture

- **Frontend**: React + TypeScript + Vite + Tailwind CSS v4 + Recharts (`frontend/`)
- **Backend**: Python + FastAPI + SQLAlchemy + Alembic + PyArrow + LightGBM (`backend/`)
- **Database**: PostgreSQL (optional at runtime; backend reports connection status cleanly when unconfigured)

## Setup & Running Locally

### 1. Backend
```powershell
cd backend
cp .env.example .env
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
- Swagger API Docs: `http://localhost:8000/docs`
- Health Check: `http://localhost:8000/api/v1/health`

### 2. Database Migrations (Optional)
Once PostgreSQL credentials are configured in `backend/.env`:
```powershell
cd backend
alembic upgrade head
```

### 3. Frontend
```powershell
cd frontend
npm install
npm run dev
```
- Dashboard: `http://localhost:5173`

## Key Artifacts (`backend/artifacts/`)
- `october_2026_predictions.parquet` — Full 3,771,493-row October 2026 forecast output
- `phase8_final_report.json` — Final validation & fallback coverage report
- `october_2026_summary.json` — Compact summary for dashboard display
- `lgbm_direct_v3_1m.txt` / `lgbm_direct_v4_oct25_aug26.txt` — Saved LightGBM model artifacts
