"""Build a weekly plan from the recipe list: optional M3 glucose peaks, then the PuLP optimizer.

Run from the repo root:
    PYTHONPATH=src python -m glucoplan.optimizer.run_plan \
        --recipes data/processed/recipes_for_optimizer_2026-12-23.json \
        --days 7 --budget 40000 --kcal 2000 --tolerance 150 --max-uses 1 \
        --time-limit 300 --out data/processed/plan_2026-12-23.json

With --m3 models/m3_iauc_libre.joblib the glucose peaks come from M3 for --profile,
for example '{"age": 55, "female": 1, "bmi": 31, "a1c": 6.8}'. Without --m3 the
objective falls back to carbs, a placeholder, and the output says so.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from glucoplan.optimizer.plan import Plan, Recipe, Targets, build_plan

RECIPE_FIELDS = ("recipe_id", "name", "kcal", "protein_g", "fat_g", "carbs_g", "cost_kzt", "accepted")
OK_STATUSES = ("Optimal", "Feasible")


def load_recipes(path: Path) -> list[Recipe]:
    """Read recipes_for_optimizer JSON. Extra fields (source_url, shares) are ignored."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [Recipe(**{k: row[k] for k in RECIPE_FIELDS}) for row in rows]


def run(recipes: list[Recipe], targets: Targets, m3_path: Path | None = None,
        profile: dict | None = None, time_limit_s: float | None = None) -> tuple[Plan, str]:
    """Return (plan, objective name). The objective is "M3" or the carbs placeholder."""
    objective = "carbs placeholder"
    if m3_path is not None:
        from glucoplan.body_response.model import load_model
        from glucoplan.body_response.recipes import fill_glucose_peaks

        recipes = fill_glucose_peaks(load_model(m3_path), recipes, profile)
        objective = "M3"
    plan = build_plan(recipes, targets, time_limit_s=time_limit_s)
    return plan, objective


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a weekly meal plan.")
    parser.add_argument("--recipes", type=Path, required=True)
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--budget", type=float, required=True, help="total budget for all days, KZT")
    parser.add_argument("--kcal", type=float, required=True, help="kcal per day")
    parser.add_argument("--tolerance", type=float, default=50.0, help="allowed kcal deviation per day")
    parser.add_argument("--max-uses", type=int, default=1, help="how often one recipe may appear in the plan (1 = no repeats in the week)")
    parser.add_argument("--max-per-day", type=int, default=1, help="how often one recipe may appear in one day")
    parser.add_argument("--time-limit", type=float, default=None, help="solver limit, seconds")
    parser.add_argument("--m3", type=Path, default=None, help="trained M3 model (joblib)")
    parser.add_argument("--profile", type=str, default=None, help="person profile as JSON, needed with --m3")
    parser.add_argument("--out", type=Path, default=None, help="write the plan as JSON here")
    args = parser.parse_args(argv)

    if args.m3 is not None and args.profile is None:
        parser.error("--m3 needs --profile")
    profile = json.loads(args.profile) if args.profile else None
    targets = Targets(days=args.days, budget_kzt=args.budget, kcal_per_day=args.kcal,
                      kcal_tolerance=args.tolerance, max_uses=args.max_uses,
                      max_per_day=args.max_per_day)

    plan, objective = run(load_recipes(args.recipes), targets, args.m3, profile, args.time_limit)
    summary = {
        "status": plan.status,
        "objective": objective,
        "total_cost_kzt": plan.total_cost_kzt,
        "peak_score": plan.peak_score,
        "days": plan.days,
    }
    if args.out is not None:
        args.out.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "days"}, ensure_ascii=False))
    return 0 if plan.status in OK_STATUSES else 1


if __name__ == "__main__":
    raise SystemExit(main())
