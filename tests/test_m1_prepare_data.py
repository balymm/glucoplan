"""Contract boundary, skip-routing, join, and export safeguards for M1."""

import json

import numpy as np
import pandas as pd
import pytest

from src.glucoplan.screening import prepare_data as pipeline


def participant(**changes):
    row = {
        "release": "2021_2023", "SEQN": 1, "RIDSTATR": 2, "RIDAGEYR": 45,
        "RIAGENDR": 1, "RIDEXPRG": np.nan, "DIQ010": 2, "DIQ160": 2,
        "DIQ050": np.nan, "DIQ070": np.nan, "LBXGH": 5.7,
        "BMXHT": 175.0, "BMXWT": 85.0, "BMXWAIST": 100.0, "BMXBMI": 27.8,
        "analysis_weight": 100.0, "weight_source": "WTPH2YR",
        "SDMVSTRA": 1, "SDMVPSU": 1,
    }
    return {**row, **changes}


@pytest.mark.parametrize("hba1c,label", [(5.69, 0), (5.7, 1), (6.4, 1), (6.5, 1)])
def test_label_boundaries_use_unrounded_laboratory_result(hba1c, label):
    _, cohort, _ = pipeline.build_cohort(pd.DataFrame([participant(LBXGH=hba1c)]))
    assert cohort["elevated_hba1c"].tolist() == [label]


@pytest.mark.parametrize("changes,excluded", [
    ({"RIDAGEYR": 19}, "exam_age_sex"),
    ({"RIDAGEYR": 20.5}, "exam_age_sex"),
    ({"RIAGENDR": 7}, "exam_age_sex"),
    ({"RIDEXPRG": 1}, "pregnancy"),
    ({"RIAGENDR": 2, "RIDAGEYR": 30, "RIDEXPRG": np.nan}, "pregnancy"),
    ({"RIAGENDR": 2, "RIDAGEYR": 30, "RIDEXPRG": 3}, "pregnancy"),
    ({"DIQ010": 1}, "reported_diabetes"),
    ({"DIQ010": 9}, "reported_diabetes"),
    ({"DIQ160": np.nan}, "prediabetes_routing"),
    ({"DIQ160": 9}, "prediabetes_routing"),
    ({"DIQ050": 1}, "insulin"),
    ({"DIQ050": 9}, "insulin"),
    ({"DIQ070": 1}, "diabetic_pills"),
    ({"DIQ160": 1, "DIQ070": np.nan}, "diabetic_pills"),
    ({"DIQ010": 3, "DIQ160": np.nan, "DIQ070": np.nan}, "diabetic_pills"),
    ({"LBXGH": np.nan}, "label"),
    ({"LBXGH": np.inf}, "label"),
    ({"BMXWAIST": np.nan}, "measurements"),
    ({"BMXHT": 0}, "measurements"),
    ({"BMXWT": -10}, "measurements"),
])
def test_exclusions_and_cohort_flow(changes, excluded):
    audit, cohort, flow = pipeline.build_cohort(pd.DataFrame([participant(**changes)]))
    assert cohort.empty
    assert audit.loc[0, "first_exclusion"] == excluded
    assert sum(row["excluded"] for row in flow) == 1
    assert flow[-1]["remaining"] == 0


@pytest.mark.parametrize("changes", [
    {"RIAGENDR": 2, "RIDAGEYR": 30, "RIDEXPRG": 2},
    {"RIAGENDR": 2, "RIDAGEYR": 45, "RIDEXPRG": np.nan},
    {"DIQ010": 3, "DIQ160": np.nan, "DIQ070": 2},
    {"DIQ160": 1, "DIQ070": 2},
])
def test_eligible_pregnancy_and_prediabetes_cases(changes):
    _, cohort, _ = pipeline.build_cohort(pd.DataFrame([participant(**changes)]))
    assert len(cohort) == 1


def test_structural_skips_are_not_rewritten_to_no():
    audit, cohort, _ = pipeline.build_cohort(pd.DataFrame([participant()]))
    assert audit.loc[0, "insulin_not_asked"]
    assert audit.loc[0, "pills_not_asked"]
    assert pd.isna(cohort.loc[0, "DIQ050"])
    assert pd.isna(cohort.loc[0, "DIQ070"])


def test_age_topcoding_bmi_and_independent_flags():
    audit, cohort, _ = pipeline.build_cohort(pd.DataFrame([
        participant(RIDAGEYR=85),
        participant(SEQN=2, DIQ010=1, LBXGH=np.nan),
    ]))
    assert cohort["age_topcoded"].tolist() == [80]
    assert cohort.iloc[0]["bmi"] == pytest.approx(85 / 1.75 ** 2)
    assert audit.loc[1, "exclude_reported_diabetes"]
    assert audit.loc[1, "exclude_label"]
    assert audit.loc[1, "first_exclusion"] == "reported_diabetes"
    assert pd.isna(audit.loc[1, "elevated_hba1c"])


def test_duplicate_audit_keys_fail():
    with pytest.raises(ValueError, match="Duplicate participant"):
        pipeline.build_cohort(pd.DataFrame([participant(), participant()]))


def test_html_download_is_rejected():
    with pytest.raises(ValueError, match="not a SAS transport"):
        pipeline.read_xpt(b"<html>File unavailable</html>", ["SEQN"], "demo")


def test_corrupted_cache_fails_against_pinned_source(tmp_path):
    spec = next(pipeline.source_specs())
    path = tmp_path / spec["release"] / spec["filename"]
    path.parent.mkdir(parents=True)
    path.write_bytes(b"modified cached file")
    with pytest.raises(ValueError, match="differs from pinned source"):
        pipeline.load_sources(tmp_path, download=False)


def test_missing_cache_requires_explicit_download(tmp_path):
    with pytest.raises(FileNotFoundError, match="--download"):
        pipeline.load_sources(tmp_path, download=False)


def make_components():
    frames = {}
    for release, config in pipeline.RELEASES.items():
        full = pd.DataFrame([participant(**{config["weight"]: 100.0})])
        for spec in pipeline.source_specs():
            if spec["release"] == release:
                frames[(release, spec["component"])] = full[spec["required_columns"]].copy()
    return frames


def test_merge_prevents_duplicate_and_orphan_ids():
    frames = make_components()
    key = ("2021_2023", "BMX")
    frames[key] = pd.concat([frames[key], frames[key]], ignore_index=True)
    with pytest.raises(pd.errors.MergeError):
        pipeline.merge_components(frames, "2021_2023")
    frames = make_components()
    frames[key].loc[0, "SEQN"] = 999
    with pytest.raises(ValueError, match="IDs absent from DEMO"):
        pipeline.merge_components(frames, "2021_2023")


def test_exports_separate_predictors_labels_and_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "load_sources", lambda *_: (make_components(), []))
    manifest = pipeline.prepare(tmp_path / "raw", tmp_path / "output")
    output = tmp_path / "output"
    features = pd.read_csv(output / "features.csv")
    targets = pd.read_csv(output / "targets.csv")
    audit = pd.read_csv(output / "cohort_audit.csv")
    assert list(features.columns) == pipeline.PREDICTORS
    assert len(features) == len(targets) == 2
    assert set(targets["release"]) == set(pipeline.RELEASES)
    assert {"LBXGH", "DIQ010", "SDMVSTRA", "analysis_weight"} <= set(audit.columns)
    assert "LBXGH" not in features and "elevated_hba1c" not in features
    persisted = json.loads((output / "manifest.json").read_text())
    assert persisted == manifest
    for name, metadata in persisted["outputs"].items():
        assert pipeline.sha256((output / name).read_bytes()) == metadata["sha256"]
