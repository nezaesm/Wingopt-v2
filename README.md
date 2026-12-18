# WingOpt V1.1

Shape optimizer for a motorsport inverted wing in ground effect: Bayesian optimization on 2D RANS
(OpenFOAM, k-ω SST), with a fast panel + boundary-layer model for screening.
Scope: [`PROBLEM_STATEMENT.md`](PROBLEM_STATEMENT.md) (v1, frozen), amended by
[`v2`](PROBLEM_STATEMENT_v2.md), [`v3`](PROBLEM_STATEMENT_v3.md) and [`v4`](PROBLEM_STATEMENT_v4.md)
· Plan: [`ROADMAP.md`](ROADMAP.md)

**Result (2026-12-11):** constrained BO on 2D RANS found a section with +6.2 % L/D at h/c 0.2 and +3.0 % at
h/c 0.4 over the baseline, verified on three meshes and checked with a second turbulence model
(+4.4 % / +2.5 % with S-A): [`docs/findings/r3_verification.md`](docs/findings/r3_verification.md).

The original plan was multi-fidelity BO. A pre-registered test showed the fast model cannot rank L/D near
the ground, so it was dropped: [`docs/findings/step4_L0_vs_RANS_ranking.md`](docs/findings/step4_L0_vs_RANS_ranking.md).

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

## What this can and can't predict

| | Can | Can't (or not yet) |
|---|---|---|
| **L1: 2D RANS, k-ω SST** | Sectional downforce vs ride height within 11 % of the Zerihan (2001) experiment at h/c 0.448–0.090, with the right trend and peak; mesh error 0.2–0.7 % on downforce | 3D effects (tip vortices, induced drag), transition (fully turbulent), absolute drag (no experimental sectional drag exists for this case) |
| **L1 at low ride height** | Differences between shapes: stable across 3 meshes and 2 turbulence models | Absolute downforce at h/c 0.1 and drag at h/c 0.2 are not mesh-converged (downforce −2.5 % per refinement; drag steps of +0.07 % then +0.4 %, growing). h/c 0.1 oscillates on the coarse and medium meshes and settles on the fine mesh; not URANS-checked, so h/c 0.1 results are provisional |
| **Optimization result** | One design verified: +6.2 % L/D at h/c 0.2 and +3.0 % at h/c 0.4 (SST, fine mesh, beyond mesh uncertainty); positive but smaller with S-A (+4.4 %, +2.5 %) | 2D section only; the size of the gain depends on the turbulence model (~20–30 %); 2 seeds; the second seed's best did not pass; no equal-budget comparison with random search |
| **L0: panel + boundary layer** | Ranks designs by downforce and by drag at every height (ρ ≥ 0.93); ranks L/D where the flow is attached (h/c 0.4, ρ 0.94) | Rank L/D near the ground (h/c 0.2: ρ −0.24; 0.1: 0.38), because it misses separation drag; converge above ~3.4° incidence at h/c 0.1; absolute values (L/D 7–45 % high) |

## Configuration and secrets

Copy `backend/.env.example` to `backend/.env` and `frontend/.env.example` to `frontend/.env.local`.
Both real files are git-ignored. Never commit secrets: add new variables to the `.env.example` file with dummy values only.
