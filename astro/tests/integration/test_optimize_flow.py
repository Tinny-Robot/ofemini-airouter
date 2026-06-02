import time
from pathlib import Path

from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

SAMPLE_PAYLOAD = {
    "origin": {"lat": 8.9296802, "lon": 7.3192551},
    "destination": {"lat": 5.6148, "lon": -0.2059},
    "critical_temp": 25,
    "departure_time": 1780470000,
}


def test_health_check():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_openapi_schema():
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "ASTRO API"
    assert "/api/v1/optimize" in schema["paths"]
    assert "OptimizeRequest" in schema["components"]["schemas"]


def test_optimize_job_submission():
    response = client.post("/api/v1/optimize", json=SAMPLE_PAYLOAD)
    assert response.status_code == 202, response.text

    data = response.json()
    assert len(data["job_id"]) == 8
    assert data["status"] == "queued"
    assert data["poll_url"] == f"/api/v1/optimize/{data['job_id']}"


def test_optimize_job_poll_and_persist():
    response = client.post("/api/v1/optimize", json=SAMPLE_PAYLOAD)
    assert response.status_code == 202
    job_id = response.json()["job_id"]

    final = None
    for _ in range(120):
        poll = client.get(f"/api/v1/optimize/{job_id}")
        assert poll.status_code == 200, poll.text
        final = poll.json()
        if final["status"] in ("completed", "failed"):
            break
        time.sleep(0.5)

    assert final is not None
    assert final["status"] == "completed", final.get("error")
    assert final["result"] is not None
    assert final["result"]["alternatives_considered"] >= 0

    explanation = final["result"]["explanation"]
    assert len(explanation) > 200
    assert explanation.rstrip()[-1] in ".!?"

    jobs_dir = Path(".__jobs")
    assert (jobs_dir / "jobs.json").exists()
    assert job_id in (jobs_dir / "jobs.json").read_text()
    assert (jobs_dir / f"{job_id}.json").exists()


def test_unknown_job_returns_404():
    response = client.get("/api/v1/optimize/00000000")
    assert response.status_code == 404
