# WingOpt V1.1

Multi-fidelity, ML-assisted shape optimizer for a motorsport inverted wing in ground effect.
Scope: [`PROBLEM_STATEMENT.md`](PROBLEM_STATEMENT.md) · Plan: [`ROADMAP.md`](ROADMAP.md)

## Layout

| Path | Contents |
|---|---|
| `backend/` | FastAPI app (`api.py`) and solver/optimizer modules |
| `frontend/` | React + Vite UI |
| `data/`, `benchmarks/` | Reference and validation data |
| `reference/` | Legacy code and papers (read-only) |

## Run

Requires Python 3.12 and Node 20+.

```bash
# Backend: http://localhost:8000/docs
cd backend
py -3 -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn api:app --reload --port 8000

# Frontend: http://localhost:5173 (proxies /api to :8000)
cd frontend
npm install
npm run dev
```

## Test

```bash
cd backend && python -m pytest tests/test_api.py
cd frontend && npm test
```

## Configuration and secrets

Copy `backend/.env.example` to `backend/.env` and `frontend/.env.example` to `frontend/.env.local`.
Both real files are git-ignored. Never commit secrets: add new variables to the `.env.example` file with dummy values only.
