"""Download and audit the NHANES cohort for contract m1-profile-v1.

Run from any directory: python path/to/prepare_data.py --download
An offline rerun reads validated, cached XPT files without network access.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests


CONTRACT = "m1-profile-v1"
ROOT = Path(__file__).resolve().parents[3]
SOURCE_LOCK = Path(__file__).with_name("nhanes_sources.json")
PREDICTORS = ["age_topcoded", "sex_nhanes", "bmi", "waist_cm"]
RELEASES = {
    "2017_march_2020": {"year": "2017", "prefix": "P_", "suffix": "", "weight": "WTMECPRP"},
    "2021_2023": {"year": "2021", "prefix": "", "suffix": "_L", "weight": "WTPH2YR"},
}
COMPONENTS = {
    "DEMO": ["SEQN", "RIDSTATR", "RIDAGEYR", "RIAGENDR", "RIDEXPRG", "SDMVSTRA", "SDMVPSU"],
    "BMX": ["SEQN", "BMXHT", "BMXWT", "BMXWAIST", "BMXBMI"],
    "GHB": ["SEQN", "LBXGH"],
    "DIQ": ["SEQN", "DIQ010", "DIQ160", "DIQ050", "DIQ070"],
}
STEPS = [
    "exam_age_sex", "pregnancy", "reported_diabetes", "prediabetes_routing",
    "insulin", "diabetic_pills", "label", "measurements",
]


def source_specs():
    """Explicit release/component map; never mix constituent pre-pandemic cycles."""
    locked = json.loads(SOURCE_LOCK.read_text(encoding="utf-8"))
    hashes = {(s["release"], s["filename"]): s["sha256"] for s in locked["sources"]}
    for release, config in RELEASES.items():
        for component, columns in COMPONENTS.items():
            stem = config["prefix"] + component + config["suffix"]
            base = f"https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/{config['year']}/DataFiles/{stem}"
            required = list(columns)
            weight_component = "DEMO" if release == "2017_march_2020" else "GHB"
            if component == weight_component:
                required.append(config["weight"])
            yield {
                "release": release, "component": component, "filename": stem + ".xpt",
                "url": base + ".xpt", "codebook_url": base + ".htm",
                "codebook_checked": "2026-12-07", "required_columns": required,
                "expected_sha256": hashes[(release, stem + ".xpt")],
            }


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def read_xpt(content: bytes, required: list[str], name: str) -> pd.DataFrame:
    """Reject HTML error pages, schema changes, invalid keys, and duplicate joins."""
    if not content.startswith(b"HEADER RECORD*******LIBRARY HEADER RECORD!!!!!!!"):
        raise ValueError(f"{name}: response is not a SAS transport file")
    frame = pd.read_sas(io.BytesIO(content), format="xport")
    missing = sorted(set(required) - set(frame.columns))
    if missing:
        raise ValueError(f"{name}: missing required columns {missing}")
    ids = frame["SEQN"]
    if ids.isna().any() or not np.isfinite(ids).all() or (ids <= 0).any() or (ids % 1 != 0).any():
        raise ValueError(f"{name}: invalid participant IDs")
    if ids.duplicated().any():
        raise ValueError(f"{name}: duplicate participant IDs")
    return frame


def load_sources(raw_dir: Path, download: bool):
    manifest_path = raw_dir / "download_manifest.json"
    previous = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    sources, frames = [], {}
    raw_dir.mkdir(parents=True, exist_ok=True)
    for spec in source_specs():
        key = f"{spec['release']}/{spec['filename']}"
        path = raw_dir / key
        provenance = previous.get(key, {})
        if not path.exists():
            if not download:
                raise FileNotFoundError(f"Missing {path}. Run with --download first.")
            print(f"Downloading {spec['filename']}", flush=True)
            response = requests.get(spec["url"], timeout=(15, 90))
            response.raise_for_status()
            content = response.content
            if sha256(content) != spec["expected_sha256"]:
                raise ValueError(f"{key}: official file differs from pinned source; review the revision")
            frame = read_xpt(content, spec["required_columns"], key)
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".xpt.part")
            temporary.write_bytes(content)
            temporary.replace(path)
            provenance = {
                "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
                "resolved_url": response.url,
                "last_modified": response.headers.get("Last-Modified"),
                "etag": response.headers.get("ETag"),
                "sha256": sha256(content),
            }
            previous[key] = provenance
            manifest_path.write_text(json.dumps(previous, indent=2) + "\n", encoding="utf-8")
        else:
            content = path.read_bytes()
            if sha256(content) != spec["expected_sha256"]:
                raise ValueError(f"{key}: cached file differs from pinned source")
            frame = read_xpt(content, spec["required_columns"], key)
            if provenance.get("sha256") and provenance["sha256"] != sha256(content):
                raise ValueError(f"{key}: cached file differs from download manifest")
        sources.append({
            **spec, **provenance, "sha256": sha256(content), "bytes": len(content),
            "rows": len(frame), "columns": list(frame.columns),
            "local_path": str(path.resolve()),
            "provenance_status": "download_recorded" if provenance else "local_file_only",
        })
        frames[(spec["release"], spec["component"])] = frame[spec["required_columns"]].copy()
    return frames, sources


def merge_components(frames, release: str):
    base = frames[(release, "DEMO")].copy()
    if base["SEQN"].duplicated().any():
        raise ValueError("Duplicate DEMO IDs")
    joins = []
    for component in ("BMX", "GHB", "DIQ"):
        other = frames[(release, component)]
        orphan_ids = int((~other["SEQN"].isin(base["SEQN"])).sum())
        if orphan_ids:
            raise ValueError(f"{release}/{component}: {orphan_ids} IDs absent from DEMO")
        before = len(base)
        base = base.merge(other, on="SEQN", how="left", validate="one_to_one", indicator=True)
        joins.append({"release": release, "component": component, "demographics_rows": before,
                      "matched_rows": int(base["_merge"].eq("both").sum()),
                      "unmatched_rows": int(base["_merge"].eq("left_only").sum())})
        base = base.drop(columns="_merge")
        if len(base) != before:
            raise ValueError("Join changed demographics row count")
    base.insert(0, "release", release)
    base["SEQN"] = base["SEQN"].astype("int64")
    base["analysis_weight"] = base[RELEASES[release]["weight"]]
    base["weight_source"] = RELEASES[release]["weight"]
    return base, joins


def positive_finite(values):
    return values.notna() & np.isfinite(values) & values.gt(0)


def build_cohort(frame: pd.DataFrame):
    """Apply frozen contract, retaining independent flags and first exclusion."""
    audit = frame.copy()
    age, sex = audit["RIDAGEYR"], audit["RIAGENDR"]
    diagnosis, prediabetes = audit["DIQ010"], audit["DIQ160"]
    insulin, pills = audit["DIQ050"], audit["DIQ070"]
    reported_group = sex.eq(2) & age.between(20, 44)
    eligible_diagnosis = diagnosis.isin([2, 3])
    pills_expected = diagnosis.isin([1, 3]) | prediabetes.eq(1)
    skip_pills = diagnosis.eq(2) & prediabetes.eq(2)
    audit["age_topcoded"] = age.clip(upper=80)
    audit["sex_nhanes"] = sex
    audit["bmi"] = audit["BMXWT"] / (audit["BMXHT"] / 100) ** 2
    audit["waist_cm"] = audit["BMXWAIST"]
    checks = {
        "exam_age_sex": audit["RIDSTATR"].eq(2) & sex.isin([1, 2]) & age.ge(20)
            & np.isfinite(age) & age.mod(1).eq(0),
        "pregnancy": ~audit["RIDEXPRG"].eq(1)
            & (~reported_group | audit["RIDEXPRG"].eq(2)),
        "reported_diabetes": eligible_diagnosis,
        "prediabetes_routing": (diagnosis.eq(2) & prediabetes.isin([1, 2]))
            | (diagnosis.eq(3) & (prediabetes.isin([1, 2]) | prediabetes.isna())),
        "insulin": insulin.eq(2) | (eligible_diagnosis & insulin.isna()),
        "diabetic_pills": pills.eq(2) | (skip_pills & pills.isna()),
        "label": positive_finite(audit["LBXGH"]),
        "measurements": positive_finite(audit["BMXHT"]) & positive_finite(audit["BMXWT"])
            & positive_finite(audit["BMXWAIST"]) & positive_finite(audit["bmi"]),
    }
    audit["insulin_not_asked"] = eligible_diagnosis & insulin.isna()
    audit["pills_not_asked"] = skip_pills & pills.isna()
    audit["pregnancy_not_publicly_reported"] = ~reported_group & audit["RIDEXPRG"].isna()
    audit["routing_insulin_unexpected_populated"] = eligible_diagnosis & insulin.notna()
    audit["routing_pills_unexpected_populated"] = skip_pills & pills.notna()
    audit["routing_prediabetes_unexpected_populated"] = diagnosis.eq(3) & prediabetes.notna()
    audit["routing_pills_expected_missing"] = pills_expected & pills.isna()
    audit["pregnancy_unexpected_populated"] = ~reported_group & audit["RIDEXPRG"].notna()
    audit["bmi_published_difference"] = audit["bmi"] - audit["BMXBMI"]
    audit["bmi_rounding_mismatch"] = (positive_finite(audit["BMXBMI"])
        & positive_finite(audit["bmi"]) & audit["bmi_published_difference"].abs().gt(0.051))
    audit["elevated_hba1c"] = audit["LBXGH"].ge(5.7).astype("Int64").where(checks["label"])
    audit["first_exclusion"] = "included"
    remaining = pd.Series(True, index=audit.index)
    flow = []
    for step in STEPS:
        passed = checks[step].fillna(False)
        audit["exclude_" + step] = ~passed
        failed_now = remaining & ~passed
        audit.loc[failed_now, "first_exclusion"] = step
        entered = int(remaining.sum())
        remaining &= passed
        flow.append({"step": step, "entered": entered,
                     "excluded": int(failed_now.sum()), "remaining": int(remaining.sum())})
    audit["included"] = remaining
    cohort = audit.loc[remaining].copy()
    if audit.duplicated(["release", "SEQN"]).any():
        raise ValueError("Duplicate participant audit keys")
    if not np.isfinite(cohort[PREDICTORS].to_numpy(dtype=float)).all():
        raise ValueError("Non-finite included predictors")
    if not positive_finite(cohort["analysis_weight"]).all():
        raise ValueError("Included participants have invalid analysis weights; investigate")
    return audit, cohort, flow


def missingness_table(audit):
    columns = [c for c in audit if c.isupper() or c in PREDICTORS]
    rows = []
    populations = {
        "all_merged": pd.Series(True, index=audit.index),
        "examined_adults": ~audit["exclude_exam_age_sex"],
        "before_measurements": ~audit[["exclude_" + s for s in STEPS[:-1]]].any(axis=1),
        "included": audit["included"],
    }
    for population, selected in populations.items():
        subset = audit.loc[selected]
        for column in columns:
            missing = int(subset[column].isna().sum())
            rows.append({"population": population, "variable": column, "rows": len(subset),
                         "missing": missing, "missing_fraction": missing / len(subset) if len(subset) else None})
    return rows


def prepare(raw_dir: Path, output_dir: Path, download: bool = False):
    frames, sources = load_sources(raw_dir, download)
    audits, cohorts, flows, joins, missingness, summaries = [], [], [], [], [], []
    for release in RELEASES:
        merged, join_rows = merge_components(frames, release)
        audit, cohort, flow = build_cohort(merged)
        if cohort.empty:
            raise ValueError(f"{release}: empty cohort; investigate before writing outputs")
        audits.append(audit)
        cohorts.append(cohort)
        joins.extend(join_rows)
        flows.extend({"release": release, **row} for row in flow)
        missingness.extend({"release": release, **row} for row in missingness_table(audit))
        counts = cohort["elevated_hba1c"].value_counts()
        anomaly_columns = [c for c in audit if c.startswith("routing_") or c in
                           ["bmi_rounding_mismatch", "pregnancy_unexpected_populated"]]
        summaries.append({
            "release": release, "merged_rows": len(audit), "included_rows": len(cohort),
            "negative": int(counts.get(0, 0)), "positive": int(counts.get(1, 0)),
            "positive_fraction_unweighted": float(cohort["elevated_hba1c"].mean()),
            "flags_all_rows": {c: int(audit[c].sum()) for c in anomaly_columns},
            "flags_included": {c: int(cohort[c].sum()) for c in anomaly_columns},
        })
    combined = pd.concat(cohorts, ignore_index=True).sort_values(["release", "SEQN"]).reset_index(drop=True)
    all_audit = pd.concat(audits, ignore_index=True).sort_values(["release", "SEQN"]).reset_index(drop=True)
    features = combined[PREDICTORS].copy()
    targets = combined[["release", "SEQN", "elevated_hba1c"]].copy()
    assert list(features.columns) == PREDICTORS
    if targets.duplicated(["release", "SEQN"]).any():
        raise ValueError("Duplicate pooled participant audit keys")
    output_dir.mkdir(parents=True, exist_ok=True)
    tables = {
        "features.csv": features, "targets.csv": targets, "cohort_audit.csv": all_audit,
        "cohort_flow.csv": pd.DataFrame(flows), "join_audit.csv": pd.DataFrame(joins),
        "missingness.csv": pd.DataFrame(missingness),
    }
    for name, table in tables.items():
        table.to_csv(output_dir / name, index=False, lineterminator="\n")
    manifest = {
        "contract_version": CONTRACT, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "pipeline_sha256": sha256(Path(__file__).read_bytes()),
        "source_lock_sha256": sha256(SOURCE_LOCK.read_bytes()),
        "environment": {"python": platform.python_version(), "pandas": pd.__version__,
                        "numpy": np.__version__, "requests": requests.__version__},
        "predictors": PREDICTORS, "sources": sources, "cohorts": summaries,
        "alignment": "features.csv row N corresponds to targets.csv row N; never sort either alone",
        "weighting": "Release-specific weights preserved in cohort_audit.csv, not pooled or applied",
        "outputs": {name: {"rows": len(table), "sha256": sha256((output_dir / name).read_bytes())}
                    for name, table in tables.items()},
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output_dir": str(output_dir.resolve()), "cohorts": summaries}, indent=2))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Download missing official files; reuse verified cache")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "data/raw/nhanes_m1")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/processed/m1")
    args = parser.parse_args()
    prepare(args.raw_dir, args.output_dir, args.download)


if __name__ == "__main__":
    main()
