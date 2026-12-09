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
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

Z90 = 1.2816  # one-sided 90% normal quantile
COVER_DAYS = 14  # transfers aim to give recipients this many days of p90 cover
RESERVE_DAYS = 14  # donors always keep this many days of p90 cover
RECIPIENT_MIN_P14 = 0.4  # only facilities at least this likely to run out within 14 days receive stock
WAREHOUSE_RESERVE_SHARE = 0.25  # the warehouse keeps a quarter of its stock as district buffer
VEN_WEIGHT = {"V": 40.0, "E": 15.0, "N": 5.0}  # shortage penalty multiplier by criticality
HOURLY_TRANSPORT_COST = 0.02  # per unit-hour, favours shorter trips between equal options
RESCUE_SHARE = 0.8  # share of unit cost credited for moving stock that would otherwise expire
MIN_TRIP_UNITS = 20  # smallest worthwhile trip (or the whole need, if smaller)
SOLVER_TIME_LIMIT_S = 10


def cover_need(mu: float, sd: float, days: int) -> float:
    """Units needed to cover `days` of demand at the 90th percentile (normal approximation)."""
    return mu * days + Z90 * math.sqrt(days) * sd


@dataclass
class _Candidate:
    """One decision variable x[i,j,b]: units of one donor batch that could go to one recipient."""

    donor: int
    recipient: int
    batch: dict
    cap: int
    consumable: int
    route: dict
    cost: float


@dataclass
class _Rows:
    """Linear constraint rows lo <= A x <= hi, built up one row at a time."""

    width: int
    rows: list = field(default_factory=list)
    lo: list = field(default_factory=list)
    hi: list = field(default_factory=list)

    def add(self, row: np.ndarray, low: float, high: float) -> None:
        """Append one row with its bounds."""
        self.rows.append(row)
        self.lo.append(low)
        self.hi.append(high)

    def indicator(self, cands: list[_Candidate], keep: Callable[[_Candidate], bool]) -> np.ndarray:
        """A row with 1 for every candidate where keep(candidate) is true."""
        row = np.zeros(self.width)
        for k, v in enumerate(cands):
            if keep(v):
                row[k] = 1
        return row


def _needs_and_reserves(facs: list[dict]) -> tuple[dict[int, int], dict[int, float]]:
    """Units each facility needs (0 if not at risk) and the reserve each must keep."""
    need: dict[int, int] = {}
    reserve: dict[int, float] = {}
    for f in facs:
        if f["is_warehouse"]:
            reserve[f["id"]] = WAREHOUSE_RESERVE_SHARE * f["usable"]
            need[f["id"]] = 0
            continue
        reserve[f["id"]] = cover_need(f["mu"], f["sd"], RESERVE_DAYS)
        gap = cover_need(f["mu"], f["sd"], COVER_DAYS) - f["usable"] - f["arrivals_soon"]
        at_risk = f.get("p_stockout_14", 1.0) >= RECIPIENT_MIN_P14
        need[f["id"]] = math.ceil(gap) if at_risk and gap >= max(3.0, 2 * f["mu"]) else 0
    return need, reserve


def _candidates(med: dict, donors: list[dict], recipients: list[dict], need: dict, routes: dict) -> list[_Candidate]:
    """Every feasible (donor, recipient, batch) move, with its upper bound and per-unit cost."""
    out = []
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
                cost = rt["cost_per_unit"] + HOURLY_TRANSPORT_COST * rt["travel_hours"]
                if b["projected_waste"] > 0:
                    cost -= RESCUE_SHARE * med["unit_cost"]
                out.append(_Candidate(d["id"], r["id"], b, cap, consumable, rt, cost))
    return out


def _constraints(
    cands: list[_Candidate],
    donors: list[dict],
    recipients: list[dict],
    need: dict[int, int],
    reserve: dict[int, float],
    width: int,
    trip_index: dict[tuple[int, int], int],
    slack_index: dict[int, int],
) -> tuple[_Rows, dict[int, int]]:
    """Build every constraint row; also return how much each donor may release."""
    rows = _Rows(width)
    for bid in {v.batch["id"] for v in cands}:  # batch limits
        qty = next(v.batch["qty"] for v in cands if v.batch["id"] == bid)
        rows.add(rows.indicator(cands, lambda v, bid=bid: v.batch["id"] == bid), -np.inf, qty)
    available: dict[int, int] = {}
    for d in donors:  # donor reserve
        row = rows.indicator(cands, lambda v, d=d: v.donor == d["id"])
        if row.any():
            available[d["id"]] = math.floor(d["usable"] - reserve[d["id"]])
            rows.add(row, -np.inf, available[d["id"]])
    for r in recipients:  # coverage (with slack) and no overstock
        row = rows.indicator(cands, lambda v, r=r: v.recipient == r["id"])
        cover = row.copy()
        cover[slack_index[r["id"]]] = 1
        rows.add(cover, need[r["id"]], np.inf)
        rows.add(row, -np.inf, need[r["id"]])
    for pair, yk in trip_index.items():  # trip linking: a trip is either unused or carries a worthwhile load
        row = rows.indicator(cands, lambda v, pair=pair: (v.donor, v.recipient) == pair)
        upper, lower = row.copy(), row.copy()
        upper[yk] = -need[pair[1]]
        lower[yk] = -min(MIN_TRIP_UNITS, need[pair[1]])
        rows.add(upper, -np.inf, 0)
        rows.add(lower, 0, np.inf)
    return rows, available


def _decode(
    x: np.ndarray, cands: list[_Candidate], available: dict[int, int], reserve: dict[int, float]
) -> tuple[list[dict], list[dict]]:
    """Group the solved quantities into trips and report which constraints were binding."""
    trips: dict[tuple[int, int], dict] = {}
    out_by_donor: dict[int, int] = {}
    binding: list[dict] = []
    for q, v in zip(np.rint(x[: len(cands)]).astype(int), cands, strict=True):
        if q <= 0:
            continue
        trip = trips.setdefault(
            (v.donor, v.recipient),
            dict(
                from_id=v.donor,
                to_id=v.recipient,
                batches=[],
                quantity=0,
                distance_km=v.route["distance_km"],
                travel_hours=v.route["travel_hours"],
                cost=float(v.route["fixed_cost"]),
                rescued_units=0,
            ),
        )
        trip["batches"].append(
            dict(
                batch_id=v.batch["id"], batch_no=v.batch["batch_no"], quantity=int(q), expiry_day=v.batch["expiry_day"]
            )
        )
        trip["quantity"] += int(q)
        trip["cost"] += q * v.route["cost_per_unit"]
        trip["rescued_units"] += min(int(q), v.batch["projected_waste"])
        out_by_donor[v.donor] = out_by_donor.get(v.donor, 0) + int(q)
        if q >= v.cap and v.cap == v.consumable and v.consumable < v.batch["qty"]:
            detail = f"recipient can only use {v.consumable} units of batch {v.batch['batch_no']} before it expires"
            binding.append(
                dict(kind="use_before_expiry", facility_id=v.recipient, batch_no=v.batch["batch_no"], detail=detail)
            )
    for donor, out in out_by_donor.items():
        if donor in available and available[donor] - out < 1:
            detail = (
                f"donor keeps its {RESERVE_DAYS}-day reserve of {math.ceil(reserve[donor])} units; "
                "no more can be released"
            )
            binding.append(dict(kind="donor_reserve", facility_id=donor, detail=detail))
    return [dict(t, cost=round(t["cost"], 2)) for t in trips.values()], binding


def solve_medicine(med: dict, facs: list[dict], routes: dict) -> dict:
    """Find the cheapest safe set of transfers for one medicine.

    Args:
        med: ``{id, ven, unit_cost, cold_chain}``.
        facs: one dict per facility with ``id, code, is_warehouse, mu, sd, usable, arrivals_soon,
            p_stockout_14, has_cold_chain`` and ``batches`` (``id, batch_no, qty, expiry_day, projected_waste``).
        routes: ``{(from_id, to_id): {distance_km, travel_hours, cost_per_unit, fixed_cost, cold_chain}}``.

    Returns:
        ``status``, ``trips``, per-facility ``need`` / ``reserve`` / ``shortfall``, and ``binding`` constraints.
    """
    need, reserve = _needs_and_reserves(facs)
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
    unmet = {f["id"]: need[f["id"]] for f in recipients}
    if not recipients:
        return result
    if not donors:
        return result | dict(shortfall=unmet)
    cands = _candidates(med, donors, recipients, need, routes)
    if not cands:
        return result | dict(status="infeasible_routes", shortfall=unmet)

    pairs = sorted({(v.donor, v.recipient) for v in cands})
    nx, ny = len(cands), len(pairs)
    width = nx + ny + len(recipients)
    trip_index = {p: nx + k for k, p in enumerate(pairs)}
    slack_index = {r["id"]: nx + ny + k for k, r in enumerate(recipients)}

    objective = np.zeros(width)
    objective[:nx] = [v.cost for v in cands]
    for pair, k in trip_index.items():
        objective[k] = routes[pair]["fixed_cost"]
    shortage_penalty = VEN_WEIGHT.get(med["ven"], 10.0) * max(5.0, med["unit_cost"])
    for r in recipients:
        objective[slack_index[r["id"]]] = shortage_penalty

    rows, available = _constraints(cands, donors, recipients, need, reserve, width, trip_index, slack_index)
    upper = np.concatenate([[v.cap for v in cands], np.ones(ny), [need[r["id"]] for r in recipients]])
    solved = milp(
        objective,
        constraints=LinearConstraint(np.array(rows.rows), rows.lo, rows.hi),
        integrality=np.concatenate([np.ones(nx + ny), np.zeros(len(recipients))]),
        bounds=Bounds(np.zeros(width), upper.astype(float)),
        options=dict(time_limit=SOLVER_TIME_LIMIT_S),
    )
    if solved.x is None:
        return result | dict(status="solver_failed", shortfall=unmet)

    trips, binding = _decode(solved.x, cands, available, reserve)
    shortfall = {
        r["id"]: math.ceil(solved.x[slack_index[r["id"]]]) for r in recipients if solved.x[slack_index[r["id"]]] > 0.5
    }
    return result | dict(
        status="optimal" if solved.status == 0 else "feasible",
        trips=trips,
        binding=binding,
        shortfall=shortfall,
        available=available,
    )
