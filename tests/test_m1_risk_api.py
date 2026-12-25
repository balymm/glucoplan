import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pytest
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from pydantic import ValidationError
from src.glucoplan.api.main import create_app
from src.glucoplan.screening.risk import MODEL_DIR, RiskRequest, RiskService


def payload(**changes):
    return {"age_years": 45, "sex_nhanes": 1, "height_cm": 175., "weight_kg": 85., "waist_cm": 100.,
            "known_diabetes": False, "taking_insulin": False, "taking_diabetic_pills": False,
            "pregnancy_status": "not_applicable", **changes}


@pytest.fixture
def client():
    if not (MODEL_DIR / "freeze.json").exists():
        pytest.skip("Prepare final development artifacts before integration tests")
    return TestClient(create_app())


def test_auto_fallback_matches_direct_compact_pipeline(client):
    request = RiskRequest.model_validate(payload())
    response = client.post("/risk", json=payload())
    assert response.status_code == 200
    result = response.json()
    service = RiskService()
    expected = service.models["compact"].predict_proba(request.feature_row()[service.freeze["models"]["compact"]["features"]])[0, 1]
    assert result["model_variant"] == "compact"
    assert result["probability_elevated_hba1c"] == pytest.approx(expected)
    assert result["screen_positive"] == (expected >= result["threshold"])


def test_extended_missing_diet_is_supported(client):
    result = client.post("/risk", json=payload(hypertension_history=True, cigarette_status="former")).json()
    assert result["model_variant"] == "extended"
    assert "daily_kcal" in result["missing_inputs"]
    assert 0 <= result["probability_elevated_hba1c"] <= 1


@pytest.mark.parametrize("change", [
    {"known_diabetes": True}, {"taking_insulin": True}, {"taking_diabetic_pills": True},
    {"pregnancy_status": "unknown"}, {"age_years": 19}, {"age_years": True},
    {"sex_nhanes": True}, {"height_cm": 0}, {"weight_kg": -1}, {"waist_cm": "100"},
    {"sitting_minutes_day": 1440}, {"cigarette_status": "never"}, {"LBXGH": 6.5},
    {"daily_kcal": 2000}, {"sex_nhanes": 2, "pregnancy_status": "pregnant"},
])
def test_invalid_or_ineligible_request_never_returns_score(client, change):
    result = client.post("/risk", json=payload(**change))
    assert result.status_code == 422
    assert "probability_elevated_hba1c" not in result.json()


def test_complete_reliable_zero_diet_is_preserved(client):
    from src.glucoplan.screening.risk import DIET_FIELDS
    data = payload(**dict.fromkeys(DIET_FIELDS, 0.), diet_recall_reliable=True)
    response = client.post("/risk", json=data)
    assert response.status_code == 200
    assert not set(DIET_FIELDS).intersection(response.json()["missing_inputs"])


def test_nonfinite_values_are_rejected_without_json_error(client):
    data = json.dumps(payload()).replace('"height_cm": 175.0', '"height_cm": NaN')
    response = client.post("/risk", content=data, headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert "input" not in response.json()["detail"][0]


def test_age_topcoding_and_range_warnings(client):
    request = RiskRequest.model_validate(payload(age_years=90))
    assert request.feature_row().age_topcoded.iloc[0] == 80
    result = client.post("/risk", json=payload(weight_kg=500.)).json()
    assert "bmi" in result["outside_training_range"]


def test_missing_model_returns_503(tmp_path):
    response = TestClient(create_app(tmp_path)).post("/risk", json=payload())
    assert response.status_code == 503


def test_corrupt_model_is_rejected(tmp_path):
    if not (MODEL_DIR / "freeze.json").exists():
        pytest.skip("No model artifacts")
    shutil.copy(MODEL_DIR / "freeze.json", tmp_path / "freeze.json")
    info = json.loads((tmp_path / "freeze.json").read_text())["models"]["extended"]
    (tmp_path / info["file"]).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        RiskService(tmp_path)


def test_api_starts_without_screening_package(tmp_path):
    """Dockerfile.weight copies only api, optimizer and weight_forecast."""
    source = Path(__file__).resolve().parents[1] / "src/glucoplan"
    for name in ["api", "optimizer", "weight_forecast"]:
        shutil.copytree(source / name, tmp_path / "glucoplan" / name)
    code = ("from glucoplan.api.main import app; paths = app.openapi()['paths']; "
            "assert '/plan' in paths and '/risk' not in paths")
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True,
                            env={**os.environ, "PYTHONPATH": str(tmp_path)})
    assert result.returncode == 0, result.stderr
