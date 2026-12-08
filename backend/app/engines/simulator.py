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

EMERGENCY_LEAD, EMERGENCY_SD, EMERGENCY_MULT = 2, 0.5, 1.5


def simulate(ds, champion, backtest_per_series, transforms, name="Custom scenario"):
    run = pipeline.run(ds, champion, backtest_per_series, transforms, scenario_name=name)
    risk = run["risk"]
    med = ds.medicines.set_index("id")
    keys = [(int(r.facility_id), int(r.medicine_id)) for _, r in risk.iterrows()]
    mc_input = run["mc_input"]
    base = run["results"]

    # transfers as arrivals/removals
    add, rem, transfer_cost, rescued_units, rescued_value = {}, {}, 0.0, 0, 0.0
    for t in run["transfers"]:
        m = t["medicine_id"]
        day = math.ceil(t["eta_hours"] / 24.0)
        for b in t["batches"]:
            add.setdefault((t["to_id"], m), []).append((b["quantity"], day, 0.0, b["expiry_day"]))
            rem.setdefault((t["from_id"], m), {})[b["batch_id"]] = (
                rem.get((t["from_id"], m), {}).get(b["batch_id"], 0) + b["quantity"]
            )
        transfer_cost += t["cost"]
        rescued_units += t["rescued_units"]
        rescued_value += t["rescued_value"]

    redistributed = {}
    for key in keys:
        if key in add or key in rem:
            redistributed[key] = mc.run(mc_input(key, extra_arrivals=add.get(key, ()), remove=rem.get(key)))
        else:
            redistributed[key] = base[key]

    def emergency_orders(results_by_key, extra_stock):
        orders, cost = {}, 0.0
        for _, r in risk.iterrows():
            key = (int(r.facility_id), int(r.medicine_id))
            if results_by_key[key].p_stockout(14) <= 0.3:
                continue
            mrow = med.loc[key[1]]
            need = opt.cover_need(r.mean_daily_demand, r.demand_sd, 14) - r.usable_stock - extra_stock.get(key, 0)
            soon = sum(a["qty"] for a in run["arrivals"].get(key, []) if a["day"] <= 7)
            need -= soon
            if need <= 0:
                continue
            pack = int(mrow.pack_size) or 1
            q = int(math.ceil(need / pack) * pack)
            orders[key] = q
            cost += q * float(mrow.unit_cost) * EMERGENCY_MULT
        return orders, cost

    em_orders, em_cost = emergency_orders(base, {})
    emergency = {}
    for key in keys:
        if key in em_orders:
            arr = [(em_orders[key], EMERGENCY_LEAD, EMERGENCY_SD, int(med.loc[key[1]].shelf_life_days))]
            emergency[key] = mc.run(mc_input(key, extra_arrivals=arr))
        else:
            emergency[key] = base[key]

    inbound = {k: sum(a[0] for a in v) for k, v in add.items()}
    co_orders, co_cost = emergency_orders(redistributed, inbound)
    combined = {}
    for key in keys:
        if key in co_orders:
            arr = list(add.get(key, ())) + [
                (co_orders[key], EMERGENCY_LEAD, EMERGENCY_SD, int(med.loc[key[1]].shelf_life_days))
            ]
            combined[key] = mc.run(mc_input(key, extra_arrivals=arr, remove=rem.get(key)))
        else:
            combined[key] = redistributed[key]

    base_waste_units = int(risk.projected_waste_units.sum())
    base_waste_value = float(risk.projected_waste_value.sum())

    def score(name, res, cost, orders, transfers, rescued_u, rescued_v):
        so = sum(float(res[k].stockout_days_14.mean()) for k in keys)
        unmet = sum(float(res[k].unmet_14.mean()) for k in keys)
        at_risk = sum(1 for k in keys if res[k].p_stockout(14) >= 0.5)
        facs = len({k[0] for k in keys if res[k].p_stockout(14) >= 0.5})
        return dict(
            policy=name,
            expected_stockout_days=round(so, 1),
            expected_unmet_units=round(unmet, 0),
            series_at_risk=at_risk,
            facilities_at_risk=facs,
            projected_waste_units=base_waste_units - rescued_u,
            projected_waste_value=round(base_waste_value - rescued_v, 2),
            cost=round(cost, 2),
            emergency_orders=orders,
            transfers=transfers,
        )

    policies = [
        score("Do nothing", base, 0.0, 0, 0, 0, 0.0),
        score("Redistribute", redistributed, transfer_cost, 0, len(run["transfers"]), rescued_units, rescued_value),
        score("Emergency procurement", emergency, em_cost, len(em_orders), 0, 0, 0.0),
        score(
            "Combined (recommended)",
            combined,
            transfer_cost + co_cost,
            len(co_orders),
            len(run["transfers"]),
            rescued_units,
            rescued_value,
        ),
    ]
    dn = policies[0]
    for p in policies:
        p["stockout_days_prevented"] = round(dn["expected_stockout_days"] - p["expected_stockout_days"], 1)
        p["unmet_units_prevented"] = round(dn["expected_unmet_units"] - p["expected_unmet_units"], 0)

    worst = risk.sort_values("p_stockout_14", ascending=False).head(8)
    return dict(
        run_id=run["run_id"],
        generated_at=run["generated_at"],
        scenario=name,
        transforms=transforms,
        policies=policies,
        top_risks=worst,
        transfers=run["transfers"],
        note="Simulated estimates over the 14-day crisis window on 1,000 shared demand paths per series. "
        "Waste is projected over the remaining shelf life (FEFO). Not measured real-world impact.",
    )
