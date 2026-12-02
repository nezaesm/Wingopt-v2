from fastapi.testclient import TestClient

from api import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_case_matches_frontend_contract():
    body = client.get("/design/case").json()
    assert body["contract_version"] == "2"  # App.jsx rejects anything else
    assert body["baseline"]
