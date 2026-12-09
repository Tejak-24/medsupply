"""Procurement planning on the need left after redistribution.

Reorder point (demand and lead-time uncertainty):
    ROP = mu * L + z * sqrt(L * sd^2 + mu^2 * sd_L^2)
Order-up-to level  S = mu * (L + review) + z * sd * sqrt(L + review)
Order quantity     Q = S - (usable stock + open orders + inbound transfers), rounded up to pack size,
                   capped at what can be consumed within 80% of shelf life (overstock guard).
Service level by VEN class: Vital 99%, Essential 95%, Non-essential 90%.
Order is placed when position < ROP + demand over the review period (periodic review).
URGENT when P(stockout before the regular supplier can deliver) > 0.5 -> emergency supplier.
"""

from __future__ import annotations

import math

Z = {"V": 2.326, "E": 1.645, "N": 1.2816}
REVIEW_DAYS = 14


def plan_item(
    mu: float, sd: float, position: float, med: dict, supplier: dict, emergency: dict, p_stockout_before_delivery: float
) -> dict | None:
    """Plan one purchase order for a facility x medicine, or return None if no order is needed.

    Args:
        mu: mean daily demand.
        sd: standard deviation of daily demand.
        position: usable stock + open orders + inbound transfers, in units.
        med: medicine row (ven, pack_size, unit_cost, shelf_life_days).
        supplier: the regular supplier (id, name, lead_mean, lead_sd, price_mult).
        emergency: the emergency supplier, used when the order is urgent.
        p_stockout_before_delivery: P(stockout before the regular supplier could deliver).
    """
    if mu <= 0:
        return None
    z = Z.get(med["ven"], 1.645)
    lead, lead_sd = supplier["lead_mean"], supplier["lead_sd"]
    rop = mu * lead + z * math.sqrt(lead * sd * sd + mu * mu * lead_sd * lead_sd)
    urgent = p_stockout_before_delivery > 0.5
    # periodic review: order now if the position will not last through the next review + lead time
    if position > rop + mu * REVIEW_DAYS and not urgent:
        return None
    chosen = emergency if urgent else supplier
    chosen_lead = chosen["lead_mean"]
    order_up_to = mu * (chosen_lead + REVIEW_DAYS) + z * sd * math.sqrt(chosen_lead + REVIEW_DAYS)
    q = order_up_to - position
    cap = mu * med["shelf_life_days"] * 0.8
    q = min(q, cap)
    if q <= 0:
        return None
    pack = int(med["pack_size"]) or 1
    q = int(math.ceil(q / pack) * pack)
    price = med["unit_cost"] * chosen["price_mult"]
    return dict(
        reorder_point=round(rop, 1),
        order_up_to=round(order_up_to, 1),
        position=round(position, 1),
        quantity=q,
        supplier_id=int(chosen["id"]),
        supplier=chosen["name"],
        lead_days=chosen_lead,
        unit_price=round(price, 2),
        cost=round(q * price, 2),
        urgency="URGENT" if urgent else "ROUTINE",
        service_level={"V": 0.99, "E": 0.95, "N": 0.90}[med["ven"]],
        premium=round(q * med["unit_cost"] * (chosen["price_mult"] - 1), 2) if urgent else 0.0,
    )
