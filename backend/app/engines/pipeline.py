"""One pipeline run: forecast -> stockout risk -> expiry -> redistribution -> procurement -> recommendations.

Every number the API returns comes from one RunResult identified by run_id.
Scenarios are overlays: transforms applied to an in-memory copy, never to the base data.
"""
from __future__ import annotations

import itertools
import math
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from . import expiry as expiry_engine
from . import forecast as fc
from . import montecarlo as mc
from . import optimizer as opt
from . import procurement as proc
from .explain import explain_expiry, explain_procurement, explain_transfer

_run_counter = itertools.count(1)
H = mc.HORIZON


def _seed(f: int, m: int) -> int:
    return 1_000_003 * int(f) + 7_919 * int(m) + 17


# ---------------------------------------------------------------- scenarios
def apply_scenario(ds, transforms: list):
    """Returns (dataset copy, demand multiplier dict {(f,m): float}, closure map {closed_id: receiving_id})."""
    ds = ds.copy()
    mult = {}
    closures = {}
    fac = ds.facilities
    code2id = dict(zip(fac.code, fac.id))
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
            ds.batches.loc[sel, "quantity"] = (ds.batches.loc[sel, "quantity"]
                                               * (1 - float(t.get("fraction", 0)))).round().astype(int)
        elif kind == "closure":
            closed = code2id[t["facility_code"]]
            others = ds.routes[(ds.routes.from_id == closed)
                               & ds.routes.to_id.isin(fac[(fac.demand_mult > 0) & (fac.id != closed)].id)]
            closures[closed] = int(others.sort_values("distance_km").iloc[0].to_id)
    return ds, mult, closures


# ---------------------------------------------------------------- core run
def run(ds, champion: str, backtest_per_series: dict, transforms=None, scenario_name="Baseline",
        decisions: dict | None = None) -> dict:
    decisions = decisions or {}
    sds, mult, closures = apply_scenario(ds, transforms or [])
    as_of = sds.as_of
    horizon_dates = [as_of + timedelta(days=i) for i in range(H)]
    fac = sds.facilities.set_index("id")
    med = sds.medicines.set_index("id")
    sup = sds.suppliers.set_index("id")
    series = fc.series_matrix(sds.consumption)

    usable_b = sds.batches[(sds.batches.quantity > 0)].copy()
    usable_b["expiry_day"] = usable_b.expiry_date.map(lambda d: (d - as_of).days)
    usable_b = usable_b[usable_b.expiry_day > 0]

    # ---- forecast per series
    info = {}
    for (f, m), s in series.items():
        mu = fc.predict(s, champion, horizon_dates)
        an = fc.anomaly(s)
        shifted = False
        if an["flag"] and an["ratio"] > 1.3:
            recent = float(s.dropna().iloc[-7:].mean())
            if recent > mu.mean():
                mu = mu * (recent / max(mu.mean(), 1e-9))
                shifted = True
        k = fc.dispersion(s, float(mu.mean()))
        info[(f, m)] = dict(mu=mu, k=k, anomaly=an, shifted=shifted,
                            censored=int(s.isna().sum()), history=len(s))
    # closures: move demand to receiving facility
    for closed, recv in closures.items():
        for m in med.index:
            if (closed, m) in info and (recv, m) in info:
                info[(recv, m)]["mu"] = info[(recv, m)]["mu"] + info[(closed, m)]["mu"]
                info[(closed, m)]["mu"] = info[(closed, m)]["mu"] * 0
    for key, x in info.items():
        if key in mult:
            x["mu"] = x["mu"] * mult[key]
    # warehouse rows (no demand)
    for f in fac[fac.demand_mult == 0].index:
        for m in med.index:
            info[(f, m)] = dict(mu=np.zeros(H), k=10.0, anomaly=dict(flag=False, max_z=0, ratio=1),
                                shifted=False, censored=0, history=0)

    # ---- open orders as arrivals
    arrivals = {}
    for _, o in sds.orders.iterrows():
        if o.status in ("RECEIVED", "CANCELLED"):
            continue
        s_ = sup.loc[o.supplier_id]
        day = int(o.expected_day + o.delay_days)
        arrivals.setdefault((o.facility_id, o.medicine_id), []).append(
            dict(qty=int(o.quantity), day=day, sd=float(s_.lead_sd) * 0.5, delay=int(o.delay_days),
                 supplier=s_["name"], expiry_day=int(med.loc[o.medicine_id].shelf_life_days)))

    def mc_input(key, extra_batches=(), remove=None, extra_arrivals=()):
        f, m = key
        bt = usable_b[(usable_b.facility_id == f) & (usable_b.medicine_id == m)]
        batches = []
        for _, b in bt.iterrows():
            q = int(b.quantity) - (remove or {}).get(int(b.id), 0)
            batches.append((q, int(b.expiry_day)))
        batches += list(extra_batches)
        arr = [(a["qty"], a["day"], a["sd"], a["expiry_day"]) for a in arrivals.get(key, [])]
        arr += list(extra_arrivals)
        x = info[key]
        return mc.SeriesInput(key=key, mu=x["mu"], k=x["k"], batches=batches, arrivals=arr, seed=_seed(f, m))

    # ---- risk
    results = {}
    for key in info:
        results[key] = mc.run(mc_input(key))
    daily_mean = {k: float(v["mu"].mean()) for k, v in info.items()}
    # Assumption: the warehouse issues stock equal to ~50% of district consumption per day
    # (the rest arrives at facilities directly from suppliers). Used only for its expiry projection.
    wh_ids = list(fac[fac.demand_mult == 0].index)
    for f in wh_ids:
        for m in med.index:
            daily_mean[(f, m)] = 0.5 * sum(v for (ff, mm), v in daily_mean.items() if mm == m and ff not in wh_ids)
    exp_df = expiry_engine.project(usable_b, daily_mean, as_of)

    risk_rows = []
    for (f, m), r in results.items():
        if fac.loc[f].demand_mult == 0 or f in closures:
            continue
        x = info[(f, m)]
        mu = daily_mean[(f, m)]
        sd = math.sqrt(mu + mu * mu / x["k"]) if mu > 0 else 0.0
        bt = usable_b[(usable_b.facility_id == f) & (usable_b.medicine_id == m)]
        usable = int(bt.quantity.sum())
        on_hand = int(sds.batches[(sds.batches.facility_id == f) & (sds.batches.medicine_id == m)].quantity.sum())
        dos = usable / mu if mu > 0 else None
        p7, p14, p30 = r.p_stockout(7), r.p_stockout(14), r.p_stockout(30)
        exp_date = None
        if p30 >= 0.5:
            exp_date = as_of + timedelta(days=int(np.median(r.first_stockout)))
        ex = exp_df[(exp_df.facility_id == f) & (exp_df.medicine_id == m)] if not exp_df.empty else exp_df
        waste_units = int(ex.projected_waste.sum()) if not ex.empty else 0
        waste_value = float(ex.waste_value.sum()) if not ex.empty else 0.0
        drivers = _drivers(x, mu, dos, arrivals.get((f, m), []), waste_units, f in [c for c in closures.values()])
        bt_wape = backtest_per_series.get((f, m), {}).get(champion, np.nan)
        conf = _confidence(bt_wape, x["history"] - x["censored"], x["shifted"])
        risk_rows.append(dict(
            facility_id=int(f), medicine_id=int(m), stock_on_hand=on_hand, usable_stock=usable,
            mean_daily_demand=round(mu, 2), demand_sd=round(sd, 2), days_of_stock=round(dos, 1) if dos is not None else None,
            p_stockout_7=round(p7, 3), p_stockout_14=round(p14, 3), p_stockout_30=round(p30, 3),
            expected_stockout_date=exp_date.isoformat() if exp_date else None,
            expected_stockout_days=round(float(r.stockout_days.mean()), 2), expected_unmet=round(float(r.unmet.mean()), 1),
            projected_waste_units=waste_units, projected_waste_value=round(waste_value, 2),
            anomaly=x["anomaly"]["flag"], spike_ratio=x["anomaly"]["ratio"], forecast_shifted=x["shifted"],
            confidence=conf, backtest_wape=None if np.isnan(bt_wape) else round(float(bt_wape), 3),
            drivers=drivers,
            stock_p10=[round(v, 1) for v in r.stock_p10], stock_p50=[round(v, 1) for v in r.stock_p50],
            stock_p90=[round(v, 1) for v in r.stock_p90],
            forecast=[round(v, 2) for v in x["mu"]],
        ))
    risk = pd.DataFrame(risk_rows)

    # ---- redistribution
    route_map = {(int(r["from_id"]), int(r["to_id"])): r for r in sds.routes.to_dict("records")}
    waste_by_batch = dict(zip(exp_df.batch_id, exp_df.projected_waste)) if not exp_df.empty else {}
    opt_results = []
    for m in med.index:
        mrow = med.loc[m]
        facs = []
        for f in fac.index:
            if f in closures:  # closed facility: stock available, no demand
                pass
            x = info[(f, m)]
            mu = daily_mean[(f, m)]
            sd = math.sqrt(mu + mu * mu / x["k"]) if mu > 0 else 0.0
            bt = usable_b[(usable_b.facility_id == f) & (usable_b.medicine_id == m)]
            soon = sum(a["qty"] for a in arrivals.get((f, m), []) if a["day"] <= 7)
            facs.append(dict(id=int(f), code=fac.loc[f].code, is_warehouse=bool(fac.loc[f].demand_mult == 0),
                             mu=mu, sd=sd, usable=int(bt.quantity.sum()), arrivals_soon=soon,
                             p_stockout_14=results[(f, m)].p_stockout(14) if mu > 0 else 0.0,
                             has_cold_chain=int(fac.loc[f].has_cold_chain),
                             batches=[dict(id=int(b.id), batch_no=b.batch_no, qty=int(b.quantity),
                                           expiry_day=int(b.expiry_day),
                                           projected_waste=int(waste_by_batch.get(b.id, 0)))
                                      for _, b in bt.iterrows()]))
        res = opt.solve_medicine(dict(id=int(m), ven=mrow.ven, unit_cost=float(mrow.unit_cost),
                                      cold_chain=int(mrow.cold_chain)), facs, route_map)
        opt_results.append(res)

    transfers = []
    inbound = {}
    outbound = {}
    all_in = {}
    for res in opt_results:
        for t in res["trips"]:
            day = math.ceil(t["travel_hours"] / 24.0)
            all_in.setdefault((t["to_id"], res["medicine_id"]), []).extend(
                (b["quantity"], day, 0.0, b["expiry_day"]) for b in t["batches"])
    for res in opt_results:
        m = res["medicine_id"]
        for t in res["trips"]:
            i, j = t["from_id"], t["to_id"]
            travel_day = math.ceil(t["travel_hours"] / 24.0)
            add = [(b["quantity"], travel_day, 0.0, b["expiry_day"]) for b in t["batches"]]
            rem = {b["batch_id"]: b["quantity"] for b in t["batches"]}
            before_r = results[(j, m)]
            after_r = mc.run(mc_input((j, m), extra_arrivals=all_in[(j, m)]))  # all planned inbound trips
            before_d = results[(i, m)]
            after_d = mc.run(mc_input((i, m), remove=rem))
            usable_i = sum(fb for fb in [int(usable_b[(usable_b.facility_id == i) & (usable_b.medicine_id == m)].quantity.sum())])
            usable_j = int(usable_b[(usable_b.facility_id == j) & (usable_b.medicine_id == m)].quantity.sum())
            binding = [b for b in res["binding"] if b["facility_id"] in (i, j)]
            tr = dict(
                id=f"T-{med.loc[m].code}-{fac.loc[i].code}-{fac.loc[j].code}",
                medicine_id=int(m), from_id=int(i), to_id=int(j), quantity=int(t["quantity"]),
                batches=[dict(b, expiry_date=(as_of + timedelta(days=b["expiry_day"])).isoformat()) for b in t["batches"]],
                distance_km=t["distance_km"], eta_hours=t["travel_hours"], cost=t["cost"],
                rescued_units=int(t["rescued_units"]),
                rescued_value=round(t["rescued_units"] * float(med.loc[m].unit_cost), 2),
                donor_stock_before=usable_i, donor_stock_after=usable_i - int(t["quantity"]),
                donor_reserve=math.ceil(res["reserve"].get(i, 0)),
                recipient_stock_before=usable_j, recipient_stock_after=usable_j + int(t["quantity"]),
                recipient_need=int(res["need"].get(j, 0)),
                recipient_p7_before=round(before_r.p_stockout(7), 3), recipient_p7_after=round(after_r.p_stockout(7), 3),
                recipient_p14_before=round(before_r.p_stockout(14), 3), recipient_p14_after=round(after_r.p_stockout(14), 3),
                recipient_p30_before=round(before_r.p_stockout(30), 3), recipient_p30_after=round(after_r.p_stockout(30), 3),
                donor_p14_before=round(before_d.p_stockout(14), 3), donor_p14_after=round(after_d.p_stockout(14), 3),
                donor_p30_before=round(before_d.p_stockout(30), 3), donor_p30_after=round(after_d.p_stockout(30), 3),
                binding=binding, shortfall_after=int(res["shortfall"].get(j, 0)),
            )
            transfers.append(tr)
            inbound[(j, m)] = inbound.get((j, m), 0) + int(t["quantity"])
            outbound[(i, m)] = outbound.get((i, m), 0) + int(t["quantity"])
    transfers.sort(key=lambda t: (-t["recipient_p7_before"], -t["quantity"]))

    # ---- why redistribution could not cover a facility (used by explanations)
    block = {}
    for res in opt_results:
        cold = bool(med.loc[res["medicine_id"]].cold_chain)
        for f_id in res["shortfall"]:
            block[(f_id, res["medicine_id"])] = {
                "infeasible_routes": "Transfer not possible: no cold-chain capable route reaches this facility" if cold
                else "Transfer not possible: no route delivers usable stock before it expires",
                "no_donor": "No facility has surplus that can be released without breaking its own 14-day reserve",
            }.get(res["status"], "Redistribution covers only part of the need; donors are at their reserve limit")

    # ---- procurement on residual need
    emergency = sup[sup.is_emergency == 1].reset_index().iloc[0].to_dict()
    procurement = []
    for _, rr in risk.iterrows():
        key = (rr.facility_id, rr.medicine_id)
        mrow = med.loc[rr.medicine_id].to_dict() | {"id": int(rr.medicine_id)}
        supplier = sup.loc[1 if rr.medicine_id % 2 == 1 else 2].to_dict() | {"id": 1 if rr.medicine_id % 2 == 1 else 2}
        lead = int(supplier["lead_mean"])
        on_order = sum(a["qty"] for a in arrivals.get(key, []))
        inb = inbound.get(key, 0)
        outb = outbound.get(key, 0)  # donors: stock released by planned transfers
        position = rr.usable_stock + on_order + inb - outb
        # stockout probability before a regular order could arrive, after planned transfers
        if inb:
            tr = next((t for t in transfers if (t["to_id"], t["medicine_id"]) == key), None)
            p_before = tr["recipient_p7_after"] if lead <= 7 else tr["recipient_p14_after"]
        else:
            p_before = rr.p_stockout_7 if lead <= 7 else rr.p_stockout_14
        item = proc.plan_item(rr.mean_daily_demand, rr.demand_sd, position, mrow, supplier,
                              emergency | {"id": int(emergency["id"])}, p_before)
        if item:
            procurement.append(dict(facility_id=int(rr.facility_id), medicine_id=int(rr.medicine_id),
                                    usable_stock=int(rr.usable_stock), on_order=int(on_order), inbound_transfers=int(inb),
                                    outbound_transfers=int(outb), transfer_block=block.get(key),
                                    mean_daily_demand=rr.mean_daily_demand, p_stockout_before_delivery=round(float(p_before), 3),
                                    expected_arrival=(as_of + timedelta(days=int(item["lead_days"]))).isoformat(), **item))
    procurement.sort(key=lambda p: (p["urgency"] != "URGENT", -p["p_stockout_before_delivery"], -p["cost"]))

    # ---- recommendations
    names = dict(fac=fac, med=med)
    recs = []
    for t in transfers:
        recs.append(explain_transfer(t, risk, names, as_of))
    for p in procurement:
        if p["urgency"] == "URGENT":
            recs.append(explain_procurement(p, risk, names, as_of))
    transferred_batches = {b["batch_id"] for t in transfers for b in t["batches"]}
    if not exp_df.empty:
        for _, b in exp_df[(exp_df.projected_waste > 0) & (exp_df.days_to_expiry <= 120)].iterrows():
            if b.batch_id in transferred_batches:
                continue
            recs.append(explain_expiry(b, names, as_of))
    for r in recs:
        r["status"] = decisions.get(r["id"], {}).get("status", "PENDING")
    recs.sort(key=lambda r: (r["status"] != "PENDING", r["priority"]))

    return dict(
        run_id=next(_run_counter), generated_at=datetime.now().isoformat(timespec="seconds"),
        as_of=as_of.isoformat(), scenario=scenario_name, transforms=transforms or [], champion=champion,
        risk=risk, expiry=exp_df, transfers=transfers, optimizer=opt_results, procurement=procurement,
        recommendations=recs, results=results, info=info, arrivals=arrivals, closures=closures,
        mc_input=mc_input, daily_mean=daily_mean,
    )


def _drivers(x, mu, dos, arr, waste_units, receives_closure):
    d = []
    an = x["anomaly"]
    if an["ratio"] >= 1.2:
        d.append(dict(factor="demand_spike", weight=an["ratio"],
                      text=f"Demand over the last 7 days is {an['ratio']:.1f}x the previous 4-week average"
                           + (" (forecast switched to the post-spike level)" if x["shifted"] else "")))
    if dos is not None and dos < 14:
        d.append(dict(factor="low_cover", weight=14 / max(dos, 0.1),
                      text=f"Usable stock covers {dos:.1f} days at forecast demand ({mu:.1f}/day)"))
    delayed = [a for a in arr if a["delay"] > 0]
    for a in delayed:
        d.append(dict(factor="supplier_delay", weight=2 + a["delay"] / 5,
                      text=f"Next delivery of {a['qty']} units from {a['supplier']} delayed {a['delay']} days "
                           f"(now expected in ~{a['day']} days)"))
    if not arr and mu > 0:
        d.append(dict(factor="no_delivery", weight=1.0, text="No replenishment order is scheduled"))
    if waste_units > 0:
        d.append(dict(factor="expiry", weight=1.0,
                      text=f"{waste_units} units are projected to expire before they can be used"))
    if x["censored"]:
        d.append(dict(factor="censored", weight=0.3,
                      text=f"{x['censored']} stocked-out days excluded from the demand estimate"))
    if receives_closure:
        d.append(dict(factor="closure", weight=2.0, text="Absorbing patients from a temporarily closed facility"))
    return sorted(d, key=lambda r: -r["weight"])


def _confidence(wape, clean_days, shifted):
    if np.isnan(wape) or clean_days < 60:
        return "LOW"
    if shifted:
        return "MEDIUM"
    if wape < 0.25:
        return "HIGH"
    if wape < 0.45:
        return "MEDIUM"
    return "LOW"
