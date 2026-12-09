"""One pipeline run: forecast -> stockout risk -> expiry -> redistribution -> procurement -> recommendations.

Every number the API returns comes from one run, identified by its run_id.
Scenarios are overlays: transforms are applied to an in-memory copy, never to the base data.
The run is split into small steps that each take a `RunContext` and return plain data structures.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from ..data.generator import Dataset
from . import expiry as expiry_engine
from . import forecast as fc
from . import montecarlo as mc
from . import optimizer as opt
from . import procurement as proc
from .explain import explain_expiry, explain_procurement, explain_transfer

_run_counter = itertools.count(1)
H = mc.HORIZON
SPIKE_RATIO = 1.3  # a detected spike this large moves the forecast to the post-spike level
WAREHOUSE_ISSUE_SHARE = 0.5  # assumption: the warehouse issues ~50% of district consumption per day
EXPIRY_ACTION_WINDOW_DAYS = 120  # expiring batches flagged for action within this window

Key = tuple[int, int]  # (facility_id, medicine_id)


def _seed(f: int, m: int) -> int:
    """Fixed random seed per facility x medicine, so every policy sees the same demand paths."""
    return 1_000_003 * int(f) + 7_919 * int(m) + 17


# ---------------------------------------------------------------- scenarios
def apply_scenario(ds: Dataset, transforms: list[dict]) -> tuple[Dataset, dict[Key, float], dict[int, int]]:
    """Return (dataset copy, demand multipliers {(f, m): x}, closures {closed_id: receiving_id})."""
    ds = ds.copy()
    mult: dict[Key, float] = {}
    closures: dict[int, int] = {}
    fac = ds.facilities
    code2id = dict(zip(fac.code, fac.id, strict=True))
    med = ds.medicines
    for t in transforms or []:
        kind = t.get("type")
        if kind == "demand":
            fids = [code2id[c] for c in t.get("facility_codes") or []] or list(fac[fac.demand_mult > 0].id)
            mids = list(med.id)
            if t.get("medicine_codes"):
                mids = list(med[med.code.isin(t["medicine_codes"])].id)
            if t.get("categories"):
                mids = list(med[med.category.isin(t["categories"])].id)
            for f in fids:
                for m in mids:
                    mult[(f, m)] = mult.get((f, m), 1.0) * float(t.get("multiplier", 1.0))
        elif kind == "supplier_delay":
            sel = ds.orders.supplier_id.isin(t.get("supplier_ids") or list(ds.suppliers.id))
            ds.orders.loc[sel, "delay_days"] = ds.orders.loc[sel, "delay_days"] + int(t.get("days", 0))
        elif kind == "stock_loss":
            fids = [code2id[c] for c in t.get("facility_codes") or []] or list(fac.id)
            sel = ds.batches.facility_id.isin(fids)
            ds.batches.loc[sel, "quantity"] = (
                (ds.batches.loc[sel, "quantity"] * (1 - float(t.get("fraction", 0)))).round().astype(int)
            )
        elif kind == "closure":
            closed = code2id[t["facility_code"]]
            open_ids = fac[(fac.demand_mult > 0) & (fac.id != closed)].id
            others = ds.routes[(ds.routes.from_id == closed) & ds.routes.to_id.isin(open_ids)]
            closures[closed] = int(others.sort_values("distance_km").iloc[0].to_id)
    return ds, mult, closures


# ---------------------------------------------------------------- run context
@dataclass
class RunContext:
    """Everything one run needs, computed once and shared by the steps below."""

    ds: object
    as_of: date
    fac: pd.DataFrame
    med: pd.DataFrame
    sup: pd.DataFrame
    batches_by_key: dict[Key, pd.DataFrame]
    info: dict[Key, dict] = field(default_factory=dict)
    arrivals: dict[Key, list[dict]] = field(default_factory=dict)
    results: dict[Key, mc.SeriesResult] = field(default_factory=dict)
    daily_mean: dict[Key, float] = field(default_factory=dict)
    closures: dict[int, int] = field(default_factory=dict)

    def batches(self, key: Key) -> pd.DataFrame:
        """Usable (unexpired, non-empty) batches of one facility x medicine."""
        return self.batches_by_key.get(key, _EMPTY_BATCHES)

    def usable(self, key: Key) -> int:
        """Units of usable stock of one facility x medicine."""
        return int(self.batches(key).quantity.sum())

    def demand_sd(self, key: Key) -> float:
        """Standard deviation of daily demand under the fitted negative binomial."""
        mu = self.daily_mean[key]
        return math.sqrt(mu + mu * mu / self.info[key]["k"]) if mu > 0 else 0.0

    def mc_input(
        self,
        key: Key,
        extra_batches: Iterable[tuple[float, float]] = (),
        remove: dict[int, int] | None = None,
        extra_arrivals: Iterable[tuple[float, float, float, float]] = (),
    ) -> mc.SeriesInput:
        """Build the Monte Carlo input for one series, optionally with planned transfers applied."""
        remove = remove or {}
        batches = [
            (int(b.quantity) - remove.get(int(b.id), 0), int(b.expiry_day)) for b in self.batches(key).itertuples()
        ]
        batches += list(extra_batches)
        arr = [(a["qty"], a["day"], a["sd"], a["expiry_day"]) for a in self.arrivals.get(key, [])]
        arr += list(extra_arrivals)
        x = self.info[key]
        return mc.SeriesInput(key=key, mu=x["mu"], k=x["k"], batches=batches, arrivals=arr, seed=_seed(*key))


_EMPTY_BATCHES = pd.DataFrame(columns=["id", "batch_no", "quantity", "expiry_day"])


def _build_context(sds: Dataset, closures: dict[int, int]) -> RunContext:
    """Index the scenario dataset for the steps below (usable batches by series, lookups by id)."""
    as_of = sds.as_of
    usable_b = sds.batches[sds.batches.quantity > 0].copy()
    usable_b["expiry_day"] = usable_b.expiry_date.map(lambda d: (d - as_of).days)
    usable_b = usable_b[usable_b.expiry_day > 0]
    by_key = {(int(f), int(m)): g for (f, m), g in usable_b.groupby(["facility_id", "medicine_id"])}
    return RunContext(
        ds=sds,
        as_of=as_of,
        fac=sds.facilities.set_index("id"),
        med=sds.medicines.set_index("id"),
        sup=sds.suppliers.set_index("id"),
        batches_by_key=by_key,
        closures=closures,
    )


# ---------------------------------------------------------------- steps
def _series_forecast(s: pd.Series, champion: str, horizon_dates: list) -> dict:
    """Champion forecast for one series, shifted up to the last week's level when a demand spike is detected."""
    mu = fc.predict(s, champion, horizon_dates)
    an = fc.anomaly(s)
    shifted = False
    recent = float(s.dropna().iloc[-7:].mean())
    if an["flag"] and an["ratio"] > SPIKE_RATIO and recent > mu.mean():
        mu = mu * (recent / max(mu.mean(), 1e-9))
        shifted = True
    k = fc.dispersion(s, float(mu.mean()))
    return dict(mu=mu, k=k, anomaly=an, shifted=shifted, censored=int(s.isna().sum()), history=len(s))


def _apply_closures(ctx: RunContext) -> None:
    """Patients of a closed facility go to its nearest open neighbour."""
    for closed, recv in ctx.closures.items():
        for m in ctx.med.index:
            if (closed, m) in ctx.info and (recv, m) in ctx.info:
                ctx.info[(recv, m)]["mu"] = ctx.info[(recv, m)]["mu"] + ctx.info[(closed, m)]["mu"]
                ctx.info[(closed, m)]["mu"] = ctx.info[(closed, m)]["mu"] * 0


def _forecast(ctx: RunContext, champion: str, mult: dict[Key, float]) -> None:
    """Forecast every series, apply spike detection, closures and scenario multipliers."""
    horizon_dates = [ctx.as_of + timedelta(days=i) for i in range(H)]
    for key, s in fc.series_matrix(ctx.ds.consumption).items():
        ctx.info[key] = _series_forecast(s, champion, horizon_dates)
    _apply_closures(ctx)
    for key, x in ctx.info.items():
        if key in mult:
            x["mu"] = x["mu"] * mult[key]
    no_demand = dict(mu=np.zeros(H), k=10.0, anomaly=dict(flag=False, max_z=0, ratio=1), shifted=False, censored=0)
    for f in ctx.fac[ctx.fac.demand_mult == 0].index:  # the warehouse stores but does not dispense
        for m in ctx.med.index:
            ctx.info[(f, m)] = dict(no_demand, history=0)


def _open_order_arrivals(ctx: RunContext) -> None:
    """Open purchase orders become scheduled arrivals (with supplier delay and lead-time noise)."""
    for o in ctx.ds.orders.itertuples():
        if o.status in ("RECEIVED", "CANCELLED"):
            continue
        s_ = ctx.sup.loc[o.supplier_id]
        ctx.arrivals.setdefault((o.facility_id, o.medicine_id), []).append(
            dict(
                qty=int(o.quantity),
                day=int(o.expected_day + o.delay_days),
                sd=float(s_.lead_sd) * 0.5,
                delay=int(o.delay_days),
                supplier=s_["name"],
                expiry_day=int(ctx.med.loc[o.medicine_id].shelf_life_days),
            )
        )


def _simulate_risk(ctx: RunContext) -> None:
    """Run the Monte Carlo for every series and derive mean daily demand."""
    ctx.results = {key: mc.run(ctx.mc_input(key)) for key in ctx.info}
    ctx.daily_mean = {k: float(v["mu"].mean()) for k, v in ctx.info.items()}
    wh_ids = list(ctx.fac[ctx.fac.demand_mult == 0].index)
    for f in wh_ids:
        for m in ctx.med.index:
            district = sum(v for (ff, mm), v in ctx.daily_mean.items() if mm == m and ff not in wh_ids)
            ctx.daily_mean[(f, m)] = WAREHOUSE_ISSUE_SHARE * district


def _risk_table(ctx: RunContext, exp_df: pd.DataFrame, champion: str, backtest_per_series: dict) -> pd.DataFrame:
    """One row per facility x medicine with probabilities, drivers and confidence."""
    receiving = set(ctx.closures.values())
    rows = []
    for (f, m), r in ctx.results.items():
        if ctx.fac.loc[f].demand_mult == 0 or f in ctx.closures:
            continue
        x = ctx.info[(f, m)]
        mu = ctx.daily_mean[(f, m)]
        usable = ctx.usable((f, m))
        on_hand = int(
            ctx.ds.batches[(ctx.ds.batches.facility_id == f) & (ctx.ds.batches.medicine_id == m)].quantity.sum()
        )
        dos = usable / mu if mu > 0 else None
        p7, p14, p30 = r.p_stockout(7), r.p_stockout(14), r.p_stockout(30)
        exp_date = ctx.as_of + timedelta(days=int(np.median(r.first_stockout))) if p30 >= 0.5 else None
        ex = exp_df[(exp_df.facility_id == f) & (exp_df.medicine_id == m)] if not exp_df.empty else exp_df
        waste_units = int(ex.projected_waste.sum()) if not ex.empty else 0
        waste_value = float(ex.waste_value.sum()) if not ex.empty else 0.0
        bt_wape = backtest_per_series.get((f, m), {}).get(champion, np.nan)
        rows.append(
            dict(
                facility_id=int(f),
                medicine_id=int(m),
                stock_on_hand=on_hand,
                usable_stock=usable,
                mean_daily_demand=round(mu, 2),
                demand_sd=round(ctx.demand_sd((f, m)), 2),
                days_of_stock=round(dos, 1) if dos is not None else None,
                p_stockout_7=round(p7, 3),
                p_stockout_14=round(p14, 3),
                p_stockout_30=round(p30, 3),
                expected_stockout_date=exp_date.isoformat() if exp_date else None,
                expected_stockout_days=round(float(r.stockout_days.mean()), 2),
                expected_unmet=round(float(r.unmet.mean()), 1),
                projected_waste_units=waste_units,
                projected_waste_value=round(waste_value, 2),
                anomaly=x["anomaly"]["flag"],
                spike_ratio=x["anomaly"]["ratio"],
                forecast_shifted=x["shifted"],
                confidence=_confidence(bt_wape, x["history"] - x["censored"], x["shifted"]),
                backtest_wape=None if np.isnan(bt_wape) else round(float(bt_wape), 3),
                drivers=_drivers(x, mu, dos, ctx.arrivals.get((f, m), []), waste_units, f in receiving),
                stock_p10=[round(v, 1) for v in r.stock_p10],
                stock_p50=[round(v, 1) for v in r.stock_p50],
                stock_p90=[round(v, 1) for v in r.stock_p90],
                forecast=[round(v, 2) for v in x["mu"]],
            )
        )
    return pd.DataFrame(rows)


def _optimize(ctx: RunContext, exp_df: pd.DataFrame) -> list[dict]:
    """Solve the redistribution MILP for every medicine."""
    route_map = {(int(r["from_id"]), int(r["to_id"])): r for r in ctx.ds.routes.to_dict("records")}
    waste_by_batch = dict(zip(exp_df.batch_id, exp_df.projected_waste, strict=True)) if not exp_df.empty else {}
    out = []
    for m, mrow in ctx.med.iterrows():
        facs = []
        for f, frow in ctx.fac.iterrows():
            key = (f, m)
            mu = ctx.daily_mean[key]
            facs.append(
                dict(
                    id=int(f),
                    code=frow.code,
                    is_warehouse=bool(frow.demand_mult == 0),
                    mu=mu,
                    sd=ctx.demand_sd(key),
                    usable=ctx.usable(key),
                    arrivals_soon=sum(a["qty"] for a in ctx.arrivals.get(key, []) if a["day"] <= 7),
                    p_stockout_14=ctx.results[key].p_stockout(14) if mu > 0 else 0.0,
                    has_cold_chain=int(frow.has_cold_chain),
                    batches=[
                        dict(
                            id=int(b.id),
                            batch_no=b.batch_no,
                            qty=int(b.quantity),
                            expiry_day=int(b.expiry_day),
                            projected_waste=int(waste_by_batch.get(b.id, 0)),
                        )
                        for b in ctx.batches(key).itertuples()
                    ],
                )
            )
        med_info = dict(id=int(m), ven=mrow.ven, unit_cost=float(mrow.unit_cost), cold_chain=int(mrow.cold_chain))
        out.append(opt.solve_medicine(med_info, facs, route_map))
    return out


def _transfers(ctx: RunContext, opt_results: list[dict]) -> list[dict]:
    """Turn optimizer trips into transfers with before/after risk for recipient and donor."""
    all_in: dict[Key, list] = {}
    for res in opt_results:
        for t in res["trips"]:
            day = math.ceil(t["travel_hours"] / 24.0)
            all_in.setdefault((t["to_id"], res["medicine_id"]), []).extend(
                (b["quantity"], day, 0.0, b["expiry_day"]) for b in t["batches"]
            )
    transfers = []
    for res in opt_results:
        m = res["medicine_id"]
        for t in res["trips"]:
            i, j = t["from_id"], t["to_id"]
            before_r, before_d = ctx.results[(j, m)], ctx.results[(i, m)]
            after_r = mc.run(ctx.mc_input((j, m), extra_arrivals=all_in[(j, m)]))  # all planned inbound trips
            after_d = mc.run(ctx.mc_input((i, m), remove={b["batch_id"]: b["quantity"] for b in t["batches"]}))
            usable_i, usable_j = ctx.usable((i, m)), ctx.usable((j, m))
            transfers.append(
                dict(
                    id=f"T-{ctx.med.loc[m].code}-{ctx.fac.loc[i].code}-{ctx.fac.loc[j].code}",
                    medicine_id=int(m),
                    from_id=int(i),
                    to_id=int(j),
                    quantity=int(t["quantity"]),
                    batches=[
                        dict(b, expiry_date=(ctx.as_of + timedelta(days=b["expiry_day"])).isoformat())
                        for b in t["batches"]
                    ],
                    distance_km=t["distance_km"],
                    eta_hours=t["travel_hours"],
                    cost=t["cost"],
                    rescued_units=int(t["rescued_units"]),
                    rescued_value=round(t["rescued_units"] * float(ctx.med.loc[m].unit_cost), 2),
                    donor_stock_before=usable_i,
                    donor_stock_after=usable_i - int(t["quantity"]),
                    donor_reserve=math.ceil(res["reserve"].get(i, 0)),
                    recipient_stock_before=usable_j,
                    recipient_stock_after=usable_j + int(t["quantity"]),
                    recipient_need=int(res["need"].get(j, 0)),
                    recipient_p7_before=round(before_r.p_stockout(7), 3),
                    recipient_p7_after=round(after_r.p_stockout(7), 3),
                    recipient_p14_before=round(before_r.p_stockout(14), 3),
                    recipient_p14_after=round(after_r.p_stockout(14), 3),
                    recipient_p30_before=round(before_r.p_stockout(30), 3),
                    recipient_p30_after=round(after_r.p_stockout(30), 3),
                    donor_p14_before=round(before_d.p_stockout(14), 3),
                    donor_p14_after=round(after_d.p_stockout(14), 3),
                    donor_p30_before=round(before_d.p_stockout(30), 3),
                    donor_p30_after=round(after_d.p_stockout(30), 3),
                    binding=[b for b in res["binding"] if b["facility_id"] in (i, j)],
                    shortfall_after=int(res["shortfall"].get(j, 0)),
                )
            )
    transfers.sort(key=lambda t: (-t["recipient_p7_before"], -t["quantity"]))
    return transfers


def _transfer_blocks(ctx: RunContext, opt_results: list[dict]) -> dict[Key, str]:
    """Plain-language reason why redistribution could not cover a facility's need."""
    block = {}
    for res in opt_results:
        cold = bool(ctx.med.loc[res["medicine_id"]].cold_chain)
        reasons = {
            "infeasible_routes": "Transfer not possible: no cold-chain capable route reaches this facility"
            if cold
            else "Transfer not possible: no route delivers usable stock before it expires",
            "no_donor": "No facility has surplus that can be released without breaking its own 14-day reserve",
        }
        default = "Redistribution covers only part of the need; donors are at their reserve limit"
        for f_id in res["shortfall"]:
            block[(f_id, res["medicine_id"])] = reasons.get(res["status"], default)
    return block


def _procurement(ctx: RunContext, risk: pd.DataFrame, transfers: list[dict], block: dict[Key, str]) -> list[dict]:
    """Plan purchases on the need that remains after the planned transfers."""
    inbound: dict[Key, int] = {}
    outbound: dict[Key, int] = {}
    for t in transfers:
        inbound[(t["to_id"], t["medicine_id"])] = inbound.get((t["to_id"], t["medicine_id"]), 0) + t["quantity"]
        outbound[(t["from_id"], t["medicine_id"])] = outbound.get((t["from_id"], t["medicine_id"]), 0) + t["quantity"]
    emergency_row = ctx.sup[ctx.sup.is_emergency == 1].reset_index().iloc[0].to_dict()
    emergency = emergency_row | {"id": int(emergency_row["id"])}
    plan = []
    for rr in risk.itertuples():
        key = (rr.facility_id, rr.medicine_id)
        mrow = ctx.med.loc[rr.medicine_id].to_dict() | {"id": int(rr.medicine_id)}
        supplier_id = 1 if rr.medicine_id % 2 == 1 else 2
        supplier = ctx.sup.loc[supplier_id].to_dict() | {"id": supplier_id}
        on_order = sum(a["qty"] for a in ctx.arrivals.get(key, []))
        inb, outb = inbound.get(key, 0), outbound.get(key, 0)
        position = rr.usable_stock + on_order + inb - outb
        # stockout probability before a regular order could arrive, after planned transfers
        within_week = int(supplier["lead_mean"]) <= 7
        if inb:
            tr = next(t for t in transfers if (t["to_id"], t["medicine_id"]) == key)
            p_before = tr["recipient_p7_after"] if within_week else tr["recipient_p14_after"]
        else:
            p_before = rr.p_stockout_7 if within_week else rr.p_stockout_14
        item = proc.plan_item(rr.mean_daily_demand, rr.demand_sd, position, mrow, supplier, emergency, p_before)
        if item:
            plan.append(
                dict(
                    facility_id=int(rr.facility_id),
                    medicine_id=int(rr.medicine_id),
                    usable_stock=int(rr.usable_stock),
                    on_order=int(on_order),
                    inbound_transfers=int(inb),
                    outbound_transfers=int(outb),
                    transfer_block=block.get(key),
                    mean_daily_demand=rr.mean_daily_demand,
                    p_stockout_before_delivery=round(float(p_before), 3),
                    expected_arrival=(ctx.as_of + timedelta(days=int(item["lead_days"]))).isoformat(),
                    **item,
                )
            )
    plan.sort(key=lambda p: (p["urgency"] != "URGENT", -p["p_stockout_before_delivery"], -p["cost"]))
    return plan


def _recommendations(
    ctx: RunContext,
    risk: pd.DataFrame,
    exp_df: pd.DataFrame,
    transfers: list[dict],
    procurement: list[dict],
    decisions: dict,
) -> list[dict]:
    """Explain transfers, urgent orders and unrescued expiring batches, most important first."""
    names = dict(fac=ctx.fac, med=ctx.med)
    recs = [explain_transfer(t, risk, names, ctx.as_of) for t in transfers]
    recs += [explain_procurement(p, risk, names, ctx.as_of) for p in procurement if p["urgency"] == "URGENT"]
    moved = {b["batch_id"] for t in transfers for b in t["batches"]}
    if not exp_df.empty:
        expiring = exp_df[(exp_df.projected_waste > 0) & (exp_df.days_to_expiry <= EXPIRY_ACTION_WINDOW_DAYS)]
        recs += [explain_expiry(b, names, ctx.as_of) for b in expiring.itertuples() if b.batch_id not in moved]
    for r in recs:
        r["status"] = decisions.get(r["id"], {}).get("status", "PENDING")
    recs.sort(key=lambda r: (r["status"] != "PENDING", r["priority"]))
    return recs


# ---------------------------------------------------------------- core run
def run(
    ds: Dataset,
    champion: str,
    backtest_per_series: dict,
    transforms: list | None = None,
    scenario_name: str = "Baseline",
    decisions: dict | None = None,
) -> dict:
    """Execute the full pipeline once and return every result the API serves."""
    sds, mult, closures = apply_scenario(ds, transforms or [])
    ctx = _build_context(sds, closures)
    _forecast(ctx, champion, mult)
    _open_order_arrivals(ctx)
    _simulate_risk(ctx)
    exp_df = expiry_engine.project(pd.concat(ctx.batches_by_key.values()), ctx.daily_mean, ctx.as_of)
    risk = _risk_table(ctx, exp_df, champion, backtest_per_series)
    opt_results = _optimize(ctx, exp_df)
    transfers = _transfers(ctx, opt_results)
    procurement = _procurement(ctx, risk, transfers, _transfer_blocks(ctx, opt_results))
    recs = _recommendations(ctx, risk, exp_df, transfers, procurement, decisions or {})
    return dict(
        run_id=next(_run_counter),
        generated_at=datetime.now().isoformat(timespec="seconds"),
        as_of=ctx.as_of.isoformat(),
        scenario=scenario_name,
        transforms=transforms or [],
        champion=champion,
        risk=risk,
        expiry=exp_df,
        transfers=transfers,
        optimizer=opt_results,
        procurement=procurement,
        recommendations=recs,
        results=ctx.results,
        info=ctx.info,
        arrivals=ctx.arrivals,
        closures=ctx.closures,
        mc_input=ctx.mc_input,
        daily_mean=ctx.daily_mean,
    )


# ---------------------------------------------------------------- explanations of risk
def _drivers(
    x: dict, mu: float, dos: float | None, arr: list[dict], waste_units: int, receives_closure: bool
) -> list[dict]:
    """Ranked, numeric reasons behind a stockout risk."""
    d = []
    an = x["anomaly"]
    if an["ratio"] >= 1.2:
        suffix = " (forecast switched to the post-spike level)" if x["shifted"] else ""
        text = f"Demand over the last 7 days is {an['ratio']:.1f}x the previous 4-week average{suffix}"
        d.append(dict(factor="demand_spike", weight=an["ratio"], text=text))
    if dos is not None and dos < 14:
        text = f"Usable stock covers {dos:.1f} days at forecast demand ({mu:.1f}/day)"
        d.append(dict(factor="low_cover", weight=14 / max(dos, 0.1), text=text))
    for a in (a for a in arr if a["delay"] > 0):
        text = (
            f"Next delivery of {a['qty']} units from {a['supplier']} delayed {a['delay']} days "
            f"(now expected in ~{a['day']} days)"
        )
        d.append(dict(factor="supplier_delay", weight=2 + a["delay"] / 5, text=text))
    if not arr and mu > 0:
        d.append(dict(factor="no_delivery", weight=1.0, text="No replenishment order is scheduled"))
    if waste_units > 0:
        text = f"{waste_units} units are projected to expire before they can be used"
        d.append(dict(factor="expiry", weight=1.0, text=text))
    if x["censored"]:
        text = f"{x['censored']} stocked-out days excluded from the demand estimate"
        d.append(dict(factor="censored", weight=0.3, text=text))
    if receives_closure:
        d.append(dict(factor="closure", weight=2.0, text="Absorbing patients from a temporarily closed facility"))
    return sorted(d, key=lambda r: -r["weight"])


def _confidence(wape: float, clean_days: int, shifted: bool) -> str:
    """HIGH / MEDIUM / LOW from backtest error, uncensored history and level shifts."""
    if np.isnan(wape) or clean_days < 60:
        return "LOW"
    if shifted:
        return "MEDIUM"
    if wape < 0.25:
        return "HIGH"
    if wape < 0.45:
        return "MEDIUM"
    return "LOW"
