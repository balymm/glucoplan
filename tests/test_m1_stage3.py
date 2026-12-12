"""Participant isolation, locked partitions, and preprocessing leakage checks."""

import json

import numpy as np
import pandas as pd
import pytest

from src.glucoplan.screening import stage3


@pytest.fixture
def cohort(tmp_path):
    targets = pd.DataFrame([
        {"release": release, "SEQN": i, "elevated_hba1c": i % 2}
        for release in ["older", "newer"] for i in range(1, 41)
    ])
    features = pd.DataFrame({
        "age_topcoded": np.arange(80) % 60 + 20, "sex_nhanes": np.arange(80) % 2 + 1,
        "bmi": np.arange(80) / 10 + 20, "waist_cm": np.arange(80) + 65,
    })
    audit = targets.copy()
    audit["included"] = True
    audit["exclude_exam_age_sex"] = False
    audit["RIDAGEYR"] = features.age_topcoded
    audit["RIAGENDR"] = features.sex_nhanes
    audit["LBXGH"] = np.where(targets.elevated_hba1c, 5.8, 5.0)
    audit["BMXHT"], audit["BMXWT"], audit["BMXWAIST"] = 170.0, 70.0, features.waist_cm
    tables = {"targets.csv": targets, "features.csv": features, "cohort_audit.csv": audit}
    outputs = {}
    for name, frame in tables.items():
        frame.to_csv(tmp_path / name, index=False)
        outputs[name] = {"sha256": stage3.digest(tmp_path / name), "rows": len(frame)}
    (tmp_path / "manifest.json").write_text(json.dumps({
        "contract_version": "m1-profile-v1", "outputs": outputs,
    }))
    return tmp_path, targets


def config():
    return json.loads(stage3.CONFIG_PATH.read_text())


def test_split_is_order_independent_and_people_never_overlap(cohort):
    _, targets = cohort
    first = stage3.assign_partitions(targets, config())
    shuffled = stage3.assign_partitions(targets.sample(frac=1, random_state=7), config())
    pd.testing.assert_frame_equal(first, shuffled)
    stage3.validate_partitions(first, targets, config())
    assert first.partition.value_counts().to_dict() == {"development": 64, "test": 16}
    assert first.loc[first.partition.eq("test"), "validation_fold"].eq(-1).all()
    assert set(first.loc[first.partition.eq("development"), "validation_fold"]) == set(range(5))
    assert first.groupby(["release", "partition"]).size().tolist() == [32, 8, 32, 8]


def test_duplicate_person_fails_before_splitting(cohort):
    _, targets = cohort
    with pytest.raises(ValueError, match="unique"):
        stage3.assign_partitions(pd.concat([targets, targets.iloc[:1]]), config())


def test_holdout_cannot_be_a_validation_fold(cohort):
    _, targets = cohort
    assignments = stage3.assign_partitions(targets, config())
    assignments.loc[assignments.partition.eq("test"), "validation_fold"] = 0
    with pytest.raises(ValueError, match="never enter validation"):
        stage3.validate_partitions(assignments, targets, config())


def test_freeze_rerun_identical_and_tampering_rejected(cohort):
    path, _ = cohort
    stage3.freeze_split(path)
    locked = path / "stage3/split_assignments.csv"
    original = locked.read_bytes()
    stage3.freeze_split(path)
    assert locked.read_bytes() == original
    locked.write_bytes(original.replace(b"development", b"test", 1))
    with pytest.raises(ValueError, match="Frozen split"):
        stage3.freeze_split(path)


def test_changed_source_snapshot_rejected(cohort):
    path, _ = cohort
    stage3.freeze_split(path)
    with (path / "features.csv").open("a") as handle:
        handle.write("\n")
    with pytest.raises(ValueError, match="Stage 2 output changed"):
        stage3.freeze_split(path)


def test_eda_loader_excludes_test_from_features_and_audit(cohort):
    path, _ = cohort
    dev, audit, split = stage3.load_development(path)
    keys = lambda frame: set(map(tuple, frame[stage3.KEYS].to_numpy()))
    test = split[split.partition.eq("test")]
    assert keys(dev).isdisjoint(keys(test))
    assert keys(audit).isdisjoint(keys(test))
    assert len(dev) == len(audit) == 64
    assert keys(dev) == keys(split[split.partition.eq("development")])


def test_preprocessing_fits_only_supplied_training_rows():
    train = pd.DataFrame({"age_topcoded": [20, 40], "bmi": [20.0, 30.0],
                          "waist_cm": [70.0, 90.0], "sex_nhanes": [1, 2]})
    validation = pd.DataFrame({"age_topcoded": [80], "bmi": [70.0],
                               "waist_cm": [150.0], "sex_nhanes": [1]})
    transform = stage3.make_preprocessor()
    transform.fit(train)
    np.testing.assert_allclose(transform.named_transformers_["numeric"].mean_, [30, 25, 80])
    result = transform.transform(validation)
    np.testing.assert_allclose(result[0, :3], [5, 9, 7])
    np.testing.assert_allclose(transform.named_transformers_["numeric"].mean_, [30, 25, 80])


def test_unknown_sex_category_is_not_silently_mapped():
    frame = pd.DataFrame({"age_topcoded": [30, 40], "bmi": [25, 30],
                          "waist_cm": [80, 90], "sex_nhanes": [1, 2]})
    transform = stage3.make_preprocessor().fit(frame)
    frame.loc[0, "sex_nhanes"] = 9
    with pytest.raises(ValueError, match="unknown categories"):
        transform.transform(frame)
