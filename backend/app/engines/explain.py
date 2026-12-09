"""Rule-based decision explanations.

This is NOT a language model. Each answer is a template filled only with values computed by the
forecast, risk, expiry, optimizer and procurement engines. Every recommendation answers:
what is happening, why, who is affected, what to do, what happens if nothing is done, and the impact.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd

Names = dict[str, pd.DataFrame]  # {"fac": facilities by id, "med": medicines by id}
ENGINE_LABEL = "Rule-based explanation generated from computed values (no LLM)"


def _pct(p: float) -> str:
    return f"{p * 100:.0f}%"


def _risk_row(risk: pd.DataFrame, f: int, m: int) -> pd.Series | None:
    r = risk[(risk.facility_id == f) & (risk.medicine_id == m)]
    return r.iloc[0] if not r.empty else None


def explain_transfer(t: dict, risk: pd.DataFrame, names: Names, as_of: date) -> dict[str, Any]:
    """Six-question explanation of an optimizer transfer, as a TRANSFER recommendation."""
    fac, med = names["fac"], names["med"]
    m = med.loc[t["medicine_id"]]
    src, dst = fac.loc[t["from_id"]], fac.loc[t["to_id"]]
    rr = _risk_row(risk, t["to_id"], t["medicine_id"])
    why = [d["text"] for d in (rr.drivers if rr is not None else [])][:3]
    if t["rescued_units"]:
        why.append(f"{src['name']} holds {t['rescued_units']} units it is projected not to use before expiry")
    bind = "; ".join(b["detail"] for b in t["binding"]) or "no constraint is binding; the full need is covered"
    stockout = rr.expected_stockout_date if rr is not None and rr.expected_stockout_date else "beyond 30 days"
    batches = ", ".join(f"{b['batch_no']} ({b['quantity']} units, expires {b['expiry_date']})" for b in t["batches"])
    return dict(
        id=t["id"],
        type="TRANSFER",
        priority=1 if t["recipient_p7_before"] >= 0.5 else 2,
        title=f"Transfer {t['quantity']} units of {m['name']} from {src['name']} to {dst['name']}",
        medicine_id=t["medicine_id"],
        facility_ids=[t["from_id"], t["to_id"]],
        what=f"{m['name']} at {dst['name']} has a {_pct(t['recipient_p7_before'])} chance of stocking out "
        f"within 7 days "
        f"({rr.days_of_stock if rr is not None else '?'} days of usable stock).",
        why=why,
        affected=[dst["name"] + " (shortage risk)", src["name"] + " (donor)"],
        action=f"Transfer {t['quantity']} units [{batches}] from {src['name']} to {dst['name']}: "
        f"{t['distance_km']} km, ETA {t['eta_hours']:.1f} h, cost INR {t['cost']:,.0f}.",
        if_no_action=f"Expected stockout at {dst['name']} on {stockout}; P(stockout in 30 days) = "
        f"{_pct(t['recipient_p30_before'])}."
        + (
            f" {t['rescued_units']} units at {src['name']} expire unused (INR {t['rescued_value']:,.0f})."
            if t["rescued_units"]
            else ""
        ),
        impact=dict(
            recipient_p7=[t["recipient_p7_before"], t["recipient_p7_after"]],
            recipient_p30=[t["recipient_p30_before"], t["recipient_p30_after"]],
            donor_p14=[t["donor_p14_before"], t["donor_p14_after"]],
            donor_p30=[t["donor_p30_before"], t["donor_p30_after"]],
            waste_avoided_units=t["rescued_units"],
            waste_avoided_value=t["rescued_value"],
            transfer_cost=t["cost"],
        ),
        constraints=bind
        + ". The donor's 14-day reserve is protected; its routine reorder is raised in the procurement plan.",
        engine=ENGINE_LABEL,
        payload=t,
    )


def explain_procurement(p: dict, risk: pd.DataFrame, names: Names, as_of: date) -> dict[str, Any]:
    """Six-question explanation of an urgent purchase order, as an ORDER recommendation."""
    fac, med = names["fac"], names["med"]
    m = med.loc[p["medicine_id"]]
    f = fac.loc[p["facility_id"]]
    rr = _risk_row(risk, p["facility_id"], p["medicine_id"])
    why = [d["text"] for d in (rr.drivers if rr is not None else [])][:3]
    if p.get("transfer_block"):
        why.append(p["transfer_block"])
    elif p["inbound_transfers"]:
        why.append(f"Redistribution covers only {p['inbound_transfers']} units; no donor can release more")
    else:
        why.append("No facility has surplus that can be transferred without breaking its own reserve")
    return dict(
        id=f"P-{m['code']}-{f['code']}",
        type="EMERGENCY_PROCURE",
        priority=1,
        title=f"Emergency order: {p['quantity']} units of {m['name']} for {f['name']}",
        medicine_id=p["medicine_id"],
        facility_ids=[p["facility_id"]],
        what=f"{m['name']} at {f['name']} has a {_pct(p['p_stockout_before_delivery'])} chance of stocking out "
        f"before a regular order could arrive.",
        why=why,
        affected=[f["name"]],
        action=f"Order {p['quantity']} units from {p['supplier']} (lead time {p['lead_days']:.0f} days), "
        f"INR {p['cost']:,.0f} incl. INR {p['premium']:,.0f} emergency premium.",
        if_no_action=f"Expected stockout on {rr.expected_stockout_date or 'within the horizon'}; "
        f"expected unmet demand {rr.expected_unmet:.0f} units over 30 days."
        if rr is not None
        else "",
        impact=dict(order_cost=p["cost"], premium=p["premium"], quantity=p["quantity"]),
        constraints=f"Reorder point {p['reorder_point']}, order-up-to {p['order_up_to']}, "
        f"service level {p['service_level']:.0%} ({m['ven']} class)",
        engine=ENGINE_LABEL,
        payload=p,
    )


def explain_expiry(b: Any, names: Names, as_of: date) -> dict[str, Any]:
    """Six-question explanation for a batch projected to expire unused (`b` is an expiry-table row tuple)."""
    fac, med = names["fac"], names["med"]
    m = med.loc[b.medicine_id]
    f = fac.loc[b.facility_id]
    return dict(
        id=f"E-{b.batch_no}",
        type="EXPIRY_ACTION",
        priority=3,
        title=f"{int(b.projected_waste)} units of {m['name']} at {f['name']} will expire unused",
        medicine_id=int(b.medicine_id),
        facility_ids=[int(b.facility_id)],
        what=f"Batch {b.batch_no} ({int(b.quantity)} units) expires on {b.expiry_date.isoformat()} "
        f"({int(b.days_to_expiry)} days).",
        why=[
            f"At forecast demand only {int(b.projected_use)} units will be used first-expiry-first-out "
            "before that date",
            "No facility currently has a shortage this batch could cover before expiry",
        ],
        affected=[f["name"]],
        action="Dispense this batch first (FEFO), offer it to facilities in the network, or arrange supplier return.",
        if_no_action=f"{int(b.projected_waste)} units wasted, value INR {float(b.waste_value):,.0f}.",
        impact=dict(waste_units=int(b.projected_waste), waste_value=float(b.waste_value)),
        constraints="No transfer is feasible: recipients could not consume it before expiry or have no need.",
        engine=ENGINE_LABEL,
        payload=dict(batch_id=int(b.batch_id)),
    )
