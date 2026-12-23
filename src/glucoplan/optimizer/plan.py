"""Integer linear program (PuLP) that picks breakfast, lunch and dinner for each day.

Objective: minimise the sum of glucose peaks of the chosen meals.
Constraints: one recipe per meal slot, daily calories within a tolerance of the
target, daily macro limits, total cost within budget, and variety (max uses
of one recipe over the whole plan, and max per day).

Solver limit: build_plan(..., time_limit_s=...) stops CBC after that many seconds.
If the limit is hit with a plan in hand, status is "Feasible" (not proven best).

Placeholders until M3 and M5 exist:
- glucose_peak falls back to carbs_g when M3 has not given a value;
- only recipes with accepted=True enter the plan (M5 will set this flag).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pulp

MEALS = ("breakfast", "lunch", "dinner")
MACROS = ("protein_g", "fat_g", "carbs_g")


@dataclass(frozen=True)
class Recipe:
    recipe_id: str
    name: str
    kcal: float  # per portion
    protein_g: float  # per portion
    fat_g: float  # per portion
    carbs_g: float  # per portion
    cost_kzt: float  # per portion, from M6 prices
    accepted: bool = True  # M5 gate
    glucose_peak: float | None = None  # M3 output; None means placeholder


@dataclass(frozen=True)
class Targets:
    days: int
    budget_kzt: float
    kcal_per_day: float
    kcal_tolerance: float = 50.0
    macro_limits: dict[str, tuple[float, float]] = field(default_factory=dict)
    max_uses: int = 2
    max_per_day: int = 3  # 3 = one per meal, i.e. no limit; use 1 for the variety rule

    def __post_init__(self) -> None:
        if self.days < 1:
            raise ValueError("days must be at least 1")
        if self.max_uses < 1:
            raise ValueError("max_uses must be at least 1")
        if self.max_per_day < 1:
            raise ValueError("max_per_day must be at least 1")
        unknown = set(self.macro_limits) - set(MACROS)
        if unknown:
            raise ValueError(f"unknown macro limits: {sorted(unknown)}")


@dataclass(frozen=True)
class Plan:
    status: str  # "Optimal" (proven), "Feasible" (time limit, not proven), or a PuLP status such as "Infeasible"
    days: list[dict[str, str]] | None  # one dict per day: meal -> recipe_id
    total_cost_kzt: float | None
    peak_score: float | None  # value of the objective (sum of glucose peaks)


def peak_of(recipe: Recipe) -> float:
    """Glucose peak used in the objective: the M3 value, or carbs_g until M3 exists."""
    return recipe.glucose_peak if recipe.glucose_peak is not None else recipe.carbs_g


def build_plan(recipes: list[Recipe], targets: Targets, time_limit_s: float | None = None) -> Plan:
    usable = [r for r in recipes if r.accepted]
    if not usable:
        raise ValueError("no accepted recipes to plan with")

    n = len(usable)
    slots = [(d, m) for d in range(targets.days) for m in range(len(MEALS))]
    x = {(d, m, i): pulp.LpVariable(f"x_{d}_{m}_{i}", cat=pulp.LpBinary)
         for d, m in slots for i in range(n)}

    prob = pulp.LpProblem("glucoplan_plan", pulp.LpMinimize)
    prob += pulp.lpSum(peak_of(usable[i]) * x[(d, m, i)] for d, m in slots for i in range(n))

    for d, m in slots:
        prob += pulp.lpSum(x[(d, m, i)] for i in range(n)) == 1

    prob += pulp.lpSum(usable[i].cost_kzt * x[(d, m, i)] for d, m in slots for i in range(n)) \
        <= targets.budget_kzt

    for d in range(targets.days):
        kcal = pulp.lpSum(usable[i].kcal * x[(d, m, i)] for m in range(len(MEALS)) for i in range(n))
        prob += kcal >= targets.kcal_per_day - targets.kcal_tolerance
        prob += kcal <= targets.kcal_per_day + targets.kcal_tolerance
        for macro, (low, high) in targets.macro_limits.items():
            amount = pulp.lpSum(getattr(usable[i], macro) * x[(d, m, i)]
                                for m in range(len(MEALS)) for i in range(n))
            if not math.isinf(low):
                prob += amount >= low
            if not math.isinf(high):
                prob += amount <= high

    for i in range(n):
        prob += pulp.lpSum(x[(d, m, i)] for d, m in slots) <= targets.max_uses
    for d in range(targets.days):
        for i in range(n):
            prob += pulp.lpSum(x[(d, m, i)] for m in range(len(MEALS))) <= targets.max_per_day

    prob.solve(pulp.PULP_CBC_CMD(msg=False, timeLimit=time_limit_s))
    # prob.status is 1 even when the time limit stopped CBC early, so read sol_status.
    if prob.sol_status == pulp.LpSolutionOptimal:
        status = "Optimal"
    elif prob.sol_status == pulp.LpSolutionIntegerFeasible:
        status = "Feasible"
    else:
        status = pulp.LpStatus[prob.status]
    if status not in ("Optimal", "Feasible"):
        return Plan(status=status, days=None, total_cost_kzt=None, peak_score=None)

    chosen = [(d, m, i) for (d, m, i), var in x.items() if (var.value() or 0) > 0.5]
    days: list[dict[str, str]] = [{} for _ in range(targets.days)]
    for d, m, i in chosen:
        days[d][MEALS[m]] = usable[i].recipe_id
    total_cost = sum(usable[i].cost_kzt for _, _, i in chosen)
    return Plan(status=status, days=days, total_cost_kzt=total_cost,
                peak_score=pulp.value(prob.objective))
