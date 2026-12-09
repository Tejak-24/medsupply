"""What-if crisis simulator.

A scenario is a list of transforms (demand surge, supplier delay, stock loss, facility closure).
The full pipeline reruns on the transformed copy, then four policies are scored over the 14-day crisis window
on the SAME demand paths (common random numbers), so differences come from the policy alone:

  1. Do nothing            existing orders only
  2. Redistribute          optimizer transfers, no new orders
  3. Emergency procurement emergency orders (2-day lead, 1.5x price) for every series at risk, no transfers
  4. Combined              transfers first, emergency orders only for the residual risk
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd

from ..data.generator import Dataset
from . import montecarlo as mc
from . import optimizer as opt
from . import pipeline

PRESETS = [
    dict(
        id="ors_outbreak",
        name="Diarrhoea outbreak: ORS and zinc +100% at 3 PHCs",
        transforms=[
            dict(
                type="demand",
                multiplier=2.0,
                facility_codes=["PHC-1", "PHC-4", "PHC-5"],
                medicine_codes=["ORS", "ZNC20"],
            )
        ],
    ),
    dict(
        id="demand_50",
        name="District-wide demand +50% (all medicines)",
        transforms=[dict(type="demand", multiplier=1.5)],
    ),
    dict(
        id="demand_100",
        name="District-wide demand +100% (all medicines)",
        transforms=[dict(type="demand", multiplier=2.0)],
    ),
    dict(id="supplier_delay", name="All suppliers delayed 10 days", transforms=[dict(type="supplier_delay", days=10)]),
    dict(
        id="stock_loss",
        name="Cold-chain failure: 40% stock lost at CHC-1",
        transforms=[dict(type="stock_loss", fraction=0.4, facility_codes=["CHC-1"])],
    ),
    dict(
        id="closure",
        name="PHC-4 closed temporarily (patients go to the nearest facility)",
        transforms=[dict(type="closure", facility_code="PHC-4")],
    ),
    dict(
        id="multi",
        name="Respiratory surge +60% antibiotics everywhere + 7-day supplier delay",
        transforms=[
            dict(type="demand", multiplier=1.6, categories=["Antibiotic", "Respiratory"]),
            dict(type="supplier_delay", days=7),
        ],
    ),
]

EMERGENCY_LEAD, EMERGENCY_SD, EMERGENCY_MULT = 2, 0.5, 1.5  # days, days, price multiple
EMERGENCY_TRIGGER_P14 = 0.3  # order in an emergency when P(stockout within 14 days) is above this
AT_RISK_P = 0.5
CRISIS_DAYS = 14
NOTE = (
    "Simulated estimates over the 14-day crisis window on 1,000 shared demand paths per series. "
    "Waste is projected over the remaining shelf life (FEFO). Not measured real-world impact."
)

Key = tuple[int, int]
Arrival = tuple[int, int, float, int]  # (quantity, mean arrival day, sd of arrival day, expiry day)


@dataclass
class _TransferEffect:
    """Planned transfers expressed as extra arrivals at recipients and removals from donor batches."""

    arrivals: dict[Key, list[Arrival]] = field(default_factory=dict)
    removals: dict[Key, dict[int, int]] = field(default_factory=dict)
    cost: float = 0.0
    rescued_units: int = 0
    rescued_value: float = 0.0
    count: int = 0

    @classmethod
    def from_transfers(cls, transfers: list[dict]) -> _TransferEffect:
        effect = cls(count=len(transfers))
        for t in transfers:
            m = t["medicine_id"]
            day = math.ceil(t["eta_hours"] / 24.0)
            for b in t["batches"]:
                effect.arrivals.setdefault((t["to_id"], m), []).append((b["quantity"], day, 0.0, b["expiry_day"]))
                donor = effect.removals.setdefault((t["from_id"], m), {})
                donor[b["batch_id"]] = donor.get(b["batch_id"], 0) + b["quantity"]
            effect.cost += t["cost"]
            effect.rescued_units += t["rescued_units"]
            effect.rescued_value += t["rescued_value"]
        return effect

    def inbound(self) -> dict[Key, int]:
        return {k: sum(a[0] for a in v) for k, v in self.arrivals.items()}


def _emergency_orders(run: dict, med: pd.DataFrame, results: dict, extra_stock: dict[Key, int]) -> tuple[dict, float]:
    """Emergency order quantity per at-risk series (rounded to pack size) and the total cost at the premium price."""
    orders: dict[Key, int] = {}
    cost = 0.0
    for r in run["risk"].itertuples():
        key = (int(r.facility_id), int(r.medicine_id))
        if results[key].p_stockout(CRISIS_DAYS) <= EMERGENCY_TRIGGER_P14:
            continue
        soon = sum(a["qty"] for a in run["arrivals"].get(key, []) if a["day"] <= 7)
        need = opt.cover_need(r.mean_daily_demand, r.demand_sd, CRISIS_DAYS) - r.usable_stock - extra_stock.get(key, 0)
        need -= soon
        if need <= 0:
            continue
        mrow = med.loc[key[1]]
        pack = int(mrow.pack_size) or 1
        orders[key] = int(math.ceil(need / pack) * pack)
        cost += orders[key] * float(mrow.unit_cost) * EMERGENCY_MULT
    return orders, cost


def _rerun(run: dict, keys: list[Key], fallback: dict, extra: dict[Key, list[Arrival]], removals: dict) -> dict:
    """Re-simulate only the series a policy changes; reuse `fallback` results for the rest."""
    out = {}
    for key in keys:
        if key in extra or key in removals:
            out[key] = mc.run(run["mc_input"](key, extra_arrivals=extra.get(key, ()), remove=removals.get(key)))
        else:
            out[key] = fallback[key]
    return out


def _emergency_arrivals(orders: dict[Key, int], med: pd.DataFrame) -> dict[Key, list[Arrival]]:
    return {key: [(q, EMERGENCY_LEAD, EMERGENCY_SD, int(med.loc[key[1]].shelf_life_days))] for key, q in orders.items()}


def _score(
    name: str,
    results: dict,
    keys: list[Key],
    cost: float,
    orders: int,
    effect: _TransferEffect | None,
    expiry: pd.DataFrame,
) -> dict:
    """Summarise one policy over the crisis window.

    Waste is the FEFO projection over every batch in the scenario, minus the units the policy's transfers rescue.
    """
    at_risk = [k for k in keys if results[k].p_stockout(CRISIS_DAYS) >= AT_RISK_P]
    rescued_u = effect.rescued_units if effect else 0
    rescued_v = effect.rescued_value if effect else 0.0
    return dict(
        policy=name,
        expected_stockout_days=round(sum(float(results[k].stockout_days_14.mean()) for k in keys), 1),
        expected_unmet_units=round(sum(float(results[k].unmet_14.mean()) for k in keys), 0),
        series_at_risk=len(at_risk),
        facilities_at_risk=len({k[0] for k in at_risk}),
        projected_waste_units=max(int(expiry.projected_waste.sum()) - rescued_u, 0),
        projected_waste_value=round(max(float(expiry.waste_value.sum()) - rescued_v, 0.0), 2),
        cost=round(cost, 2),
        emergency_orders=orders,
        transfers=effect.count if effect else 0,
    )


def simulate(
    ds: Dataset, champion: str, backtest_per_series: dict, transforms: list[dict], name: str = "Custom scenario"
) -> dict:
    """Run a scenario through the full pipeline and compare four response policies on shared demand paths."""
    run = pipeline.run(ds, champion, backtest_per_series, transforms, scenario_name=name)
    risk = run["risk"]
    med = ds.medicines.set_index("id")
    keys = [(int(r.facility_id), int(r.medicine_id)) for r in risk.itertuples()]
    base = run["results"]

    effect = _TransferEffect.from_transfers(run["transfers"])
    redistributed = _rerun(run, keys, base, effect.arrivals, effect.removals)

    em_orders, em_cost = _emergency_orders(run, med, base, {})
    emergency = _rerun(run, keys, base, _emergency_arrivals(em_orders, med), {})

    co_orders, co_cost = _emergency_orders(run, med, redistributed, effect.inbound())
    co_extra = {k: list(effect.arrivals.get(k, ())) + v for k, v in _emergency_arrivals(co_orders, med).items()}
    co_removals = {k: effect.removals[k] for k in co_orders if k in effect.removals}
    combined = {**redistributed, **_rerun(run, list(co_orders), redistributed, co_extra, co_removals)}

    policies = [
        _score("Do nothing", base, keys, 0.0, 0, None, run["expiry"]),
        _score("Redistribute", redistributed, keys, effect.cost, 0, effect, run["expiry"]),
        _score("Emergency procurement", emergency, keys, em_cost, len(em_orders), None, run["expiry"]),
        _score("Combined (recommended)", combined, keys, effect.cost + co_cost, len(co_orders), effect, run["expiry"]),
    ]
    for p in policies:
        p["stockout_days_prevented"] = round(policies[0]["expected_stockout_days"] - p["expected_stockout_days"], 1)
        p["unmet_units_prevented"] = round(policies[0]["expected_unmet_units"] - p["expected_unmet_units"], 0)

    return dict(
        run_id=run["run_id"],
        generated_at=run["generated_at"],
        scenario=name,
        transforms=transforms,
        policies=policies,
        top_risks=risk.sort_values("p_stockout_14", ascending=False).head(8),
        transfers=run["transfers"],
        note=NOTE,
    )
