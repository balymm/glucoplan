import json
import pandas as pd
import pytest
pytest.importorskip("catboost")
from src.glucoplan.screening import finalize_m1 as final
from src.glucoplan.screening.stage3 import digest


def test_evaluation_reuses_cached_predictions_without_model_access(tmp_path, monkeypatch):
    freeze = {"models": {"extended": {"threshold": .4}, "compact": {"threshold": .5}}}
    (tmp_path / "freeze.json").write_text(json.dumps(freeze))
    cached = tmp_path / "test_predictions.csv"
    pd.DataFrame({"release": ["a", "b"], "SEQN": [1, 2], "elevated_hba1c": [0, 1],
                  "extended": [.2, .7], "compact": [.3, .6]}).to_csv(cached, index=False)
    (tmp_path / "test_opened.json").write_text(json.dumps({"freeze_sha256": digest(tmp_path / "freeze.json"),
                                                          "predictions_sha256": digest(cached)}))
    monkeypatch.setattr(final, "FINAL", tmp_path)
    monkeypatch.setattr(final, "verify_freeze", lambda: freeze)
    def forbidden():
        raise AssertionError("Cached evaluation must not access test features")
    monkeypatch.setattr(final, "test_features", forbidden)
    final.evaluate()
    assert (tmp_path / "test_metrics.csv").exists()
    # Changing frozen recipe after test access is rejected.
    (tmp_path / "freeze.json").write_text(json.dumps({**freeze, "changed": True}))
    with pytest.raises(ValueError, match="changed after test access"):
        final.evaluate()
