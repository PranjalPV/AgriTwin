"""Smoke test the temporal FastAPI bundle without calling external services."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from fastapi.testclient import TestClient
from app.main import app


def check():
    with TestClient(app) as client:
        meta = client.get("/api/meta").json()["metrics"]["yield"]
        assert meta["test_years"] == [2011, 2013]
        for crop in ("Wheat", "Rice, paddy", "Maize"):
            response = client.post("/api/simulate?save=false", json={"crop": crop})
            response.raise_for_status()
            result = response.json()
            assert result["yield"]["model"] == meta["chosen"]
            assert result["yield"]["hg_per_ha"] > 0
            assert len(result["recommendation"]["top"]) == 5
            print(crop, result["yield"]["model"], result["yield"]["t_per_ha"])


if __name__ == "__main__":
    check()
