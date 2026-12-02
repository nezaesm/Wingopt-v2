"""WingOpt V1.1 API. Routes are added here as each release lands (see ../ROADMAP.md)."""
from fastapi import FastAPI

from engineering_case import case_definition

app = FastAPI(title="WingOpt API", version="1.1.0")


@app.get("/health")
def health():
    return {"status": "ok", "models_loaded": False}


@app.get("/design/case")
def design_case():
    return case_definition()
