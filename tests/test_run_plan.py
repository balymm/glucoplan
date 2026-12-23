import json

import pytest

from glucoplan.optimizer.run_plan import main


def _rows():
    # eight dishes with growing carbs, kcal and cost, in the same shape as recipes_for_optimizer
    return [{
        "recipe_id": f"r{i}", "name": f"dish {i}", "kcal": 500.0 + 100 * i, "protein_g": 20.0,
        "fat_g": 10.0, "carbs_g": 30.0 + 5 * i, "cost_kzt": 800.0 + 50 * i, "accepted": True,
        "source_url": "https://example.test/dish", "price_share": 1.0, "nutrition_share": 1.0,
    } for i in range(8)]


def test_cli_writes_a_plan_that_meets_the_targets(tmp_path):
    rows = _rows()
    recipes = tmp_path / "recipes.json"
    recipes.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "plan.json"

    code = main(["--recipes", str(recipes), "--days", "1", "--budget", "100000", "--kcal", "1500",
                 "--tolerance", "300", "--max-uses", "1", "--out", str(out)])

    assert code == 0
    plan = json.loads(out.read_text(encoding="utf-8"))
    assert plan["status"] in ("Optimal", "Feasible")
    assert plan["objective"] == "carbs placeholder"
    assert len(plan["days"]) == 1
    day = plan["days"][0]
    assert len(day) == 3  # breakfast, lunch, dinner
    kcal_by_id = {r["recipe_id"]: r["kcal"] for r in rows}
    assert 1200 <= sum(kcal_by_id[rid] for rid in day.values()) <= 1800


def test_m3_needs_a_profile(tmp_path):
    recipes = tmp_path / "recipes.json"
    recipes.write_text(json.dumps(_rows()), encoding="utf-8")
    with pytest.raises(SystemExit):
        main(["--recipes", str(recipes), "--budget", "1000", "--kcal", "1500", "--m3", str(tmp_path / "m3.joblib")])
