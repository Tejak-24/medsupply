"""Expiry-aware redistribution optimizer: a mixed-integer program solved with SciPy's HiGHS (milp).

Solved independently per medicine.

Variables
  x[i,j,b]  integer  units of batch b moved from donor i to recipient j
  y[i,j]    binary   1 if a trip i -> j is used (pays the fixed trip cost)
  s[j]      cont.    unmet need at recipient j (always feasible)

Constraints
  batch limit        sum_j x[i,j,b] <= qty[b]
  donor reserve      sum_{j,b} x[i,j,b] <= usable[i] - reserve[i]   (reserve = 14-day p90 demand)
  recipients         only facilities with P(stockout within 14 days) >= 0.4 and a real cover gap
  coverage           sum_{i,b} x[i,j,b] + s[j] >= need[j]
  no overstock       sum_{i,b} x[i,j,b] <= need[j]
  use before expiry  x[i,j,b] <= recipient daily demand x (days from arrival to expiry of b)
  cold chain         cold-chain medicines only travel on cold-chain routes
  trip linking       min_qty[j] * y[i,j] <= sum_b x[i,j,b] <= need[j] * y[i,j]

Objective (minimise)
  sum_j penalty[VEN] * unit_value * s[j]               (shortage dominates every other term)
  + sum (cost_per_unit + 0.02 * travel_hours) * x
  + sum fixed_trip_cost * y
  - sum 0.8 * unit_cost * x   on batches projected to expire unused   (rescue wasting stock)
"""

from __future__ import annotations

import math

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

Z90 = 1.2816
COVER_DAYS = 14
RESERVE_DAYS = 14
VEN_WEIGHT = {"V": 40.0, "E": 15.0, "N": 5.0}


def cover_need(mu: float, sd: float, days: int) -> float:
    return mu * days + Z90 * math.sqrt(days) * sd


def solve_medicine(med: dict, facs: list, routes: dict) -> dict:
    """med: {id, ven, unit_cost, cold_chain}
    facs: [{id, code, is_warehouse, mu, sd, usable, arrivals_soon, batches:[{id, batch_no, qty, expiry_day,
            projected_waste}], has_cold_chain}]
    routes: {(i, j): {distance_km, travel_hours, cost_per_unit, fixed_cost, cold_chain}}"""
    need, reserve = {}, {}
    for f in facs:
        if f["is_warehouse"]:
            reserve[f["id"]] = 0.25 * f["usable"]
            need[f["id"]] = 0
            continue
        reserve[f["id"]] = cover_need(f["mu"], f["sd"], RESERVE_DAYS)
        n = cover_need(f["mu"], f["sd"], COVER_DAYS) - f["usable"] - f["arrivals_soon"]
        at_risk = f.get("p_stockout_14", 1.0) >= 0.4
        need[f["id"]] = int(math.ceil(n)) if at_risk and n >= max(3.0, 2 * f["mu"]) else 0

    recipients = [f for f in facs if need[f["id"]] > 0]
    donors = [f for f in facs if need[f["id"]] == 0 and f["usable"] - reserve[f["id"]] >= 1]
    result = dict(
        medicine_id=med["id"],
        need=need,
        reserve=reserve,
        trips=[],
        shortfall={},
        binding=[],
        status="no_need" if not recipients else "no_donor",
    )
    if not recipients:
        return result
    if not donors:
        result["shortfall"] = {f["id"]: need[f["id"]] for f in recipients}
        return result

    xs, ub, cost = [], [], []
    for d in donors:
        for r in recipients:
            rt = routes.get((d["id"], r["id"]))
            if rt is None or (med["cold_chain"] and not rt["cold_chain"]):
                continue
            travel_days = math.ceil(rt["travel_hours"] / 24.0)
            for b in d["batches"]:
                days_left = b["expiry_day"] - travel_days
                if days_left <= 1 or b["qty"] <= 0:
                    continue
                consumable = math.floor(r["mu"] * days_left)
                cap = min(b["qty"], consumable, need[r["id"]])
                if cap <= 0:
                    continue
                c = rt["cost_per_unit"] + 0.02 * rt["travel_hours"]
                if b["projected_waste"] > 0:
                    c -= 0.8 * med["unit_cost"]
                xs.append(dict(i=d["id"], j=r["id"], b=b, cap=cap, consumable=consumable, route=rt))
                ub.append(cap)
                cost.append(c)
    if not xs:
        result["status"] = "infeasible_routes"
        result["shortfall"] = {f["id"]: need[f["id"]] for f in recipients}
        return result

    pairs = sorted({(v["i"], v["j"]) for v in xs})
    nx, ny, ns = len(xs), len(pairs), len(recipients)
    n = nx + ny + ns
    pidx = {p: nx + k for k, p in enumerate(pairs)}
    ridx = {r["id"]: nx + ny + k for k, r in enumerate(recipients)}
    c = np.zeros(n)
    c[:nx] = cost
    for p, k in pidx.items():
        c[k] = routes[p]["fixed_cost"]
    pen = VEN_WEIGHT.get(med["ven"], 10.0) * max(5.0, med["unit_cost"])
    for r in recipients:
        c[ridx[r["id"]]] = pen

    rows, lo, hi = [], [], []

    def add(row, low, high):
        rows.append(row)
        lo.append(low)
        hi.append(high)

    # batch limits
    for bid in {v["b"]["id"] for v in xs}:
        row = np.zeros(n)
        for k, v in enumerate(xs):
            if v["b"]["id"] == bid:
                row[k] = 1
        qty = next(v["b"]["qty"] for v in xs if v["b"]["id"] == bid)
        add(row, -np.inf, qty)
    # donor reserve
    avail = {}
    for d in donors:
        row = np.zeros(n)
        for k, v in enumerate(xs):
            if v["i"] == d["id"]:
                row[k] = 1
        if row.any():
            avail[d["id"]] = math.floor(d["usable"] - reserve[d["id"]])
            add(row, -np.inf, avail[d["id"]])
    # coverage and no overstock
    for r in recipients:
        row = np.zeros(n)
        for k, v in enumerate(xs):
            if v["j"] == r["id"]:
                row[k] = 1
        cov = row.copy()
        cov[ridx[r["id"]]] = 1
        add(cov, need[r["id"]], np.inf)
        add(row, -np.inf, need[r["id"]])
    # trip linking
    for p, yk in pidx.items():
        row = np.zeros(n)
        for k, v in enumerate(xs):
            if (v["i"], v["j"]) == p:
                row[k] = 1
        nj = need[p[1]]
        up = row.copy()
        up[yk] = -nj
        add(up, -np.inf, 0)
        dn = row.copy()
        dn[yk] = -min(20, nj)
        add(dn, 0, np.inf)

    integrality = np.concatenate([np.ones(nx + ny), np.zeros(ns)])
    upper = np.concatenate([np.array(ub, float), np.ones(ny), [need[r["id"]] for r in recipients]])
    res = milp(
        c,
        constraints=LinearConstraint(np.array(rows), lo, hi),
        integrality=integrality,
        bounds=Bounds(np.zeros(n), upper),
        options=dict(time_limit=10),
    )
    if res.x is None:
        result["status"] = "solver_failed"
        result["shortfall"] = {f["id"]: need[f["id"]] for f in recipients}
        return result
    sol = np.rint(res.x[:nx]).astype(int)
    result["status"] = "optimal" if res.status == 0 else "feasible"

    trips = {}
    out_by_donor = {}
    for k, v in enumerate(xs):
        q = int(sol[k])
        if q <= 0:
            continue
        key = (v["i"], v["j"])
        t = trips.setdefault(
            key,
            dict(
                from_id=v["i"],
                to_id=v["j"],
                batches=[],
                quantity=0,
                distance_km=v["route"]["distance_km"],
                travel_hours=v["route"]["travel_hours"],
                cost=float(v["route"]["fixed_cost"]),
                rescued_units=0,
            ),
        )
        t["batches"].append(
            dict(batch_id=v["b"]["id"], batch_no=v["b"]["batch_no"], quantity=q, expiry_day=v["b"]["expiry_day"])
        )
        t["quantity"] += q
        t["cost"] += q * v["route"]["cost_per_unit"]
        t["rescued_units"] += min(q, v["b"]["projected_waste"])
        out_by_donor[v["i"]] = out_by_donor.get(v["i"], 0) + q
        if q >= v["cap"] and v["cap"] == v["consumable"] and v["consumable"] < v["b"]["qty"]:
            result["binding"].append(
                dict(
                    kind="use_before_expiry",
                    facility_id=v["j"],
                    batch_no=v["b"]["batch_no"],
                    detail=f"recipient can only use {v['consumable']} units of batch "
                    f"{v['b']['batch_no']} before it expires",
                )
            )
    for d_id, out in out_by_donor.items():
        if d_id in avail and avail[d_id] - out < 1:
            result["binding"].append(
                dict(
                    kind="donor_reserve",
                    facility_id=d_id,
                    detail=f"donor keeps its {RESERVE_DAYS}-day reserve of "
                    f"{math.ceil(reserve[d_id])} units; no more can be released",
                )
            )
    for r in recipients:
        s = float(res.x[ridx[r["id"]]])
        if s > 0.5:
            result["shortfall"][r["id"]] = int(math.ceil(s))
    result["trips"] = [dict(t, cost=round(t["cost"], 2)) for t in trips.values()]
    result["available"] = avail
    return result
