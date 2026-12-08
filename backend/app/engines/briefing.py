"""Daily briefing: the assistant's summary for whoever is using MedSupply.

Built only from computed results. For the district supply officer it ranks the district's most urgent actions;
for a facility in-charge it lists what matters at that facility and phrases each item as their next step.
"""

from __future__ import annotations

import pandas as pd

MAX_ACTIONS = 5
WATCH_THRESHOLD = 0.2  # medium risk: worth watching even if no action is due yet


def build_briefing(risk: pd.DataFrame, recommendations: list[dict], procurement: list[dict], ctx: dict) -> dict:
    """Return a headline, prioritised actions and a watch list for the given user context."""
    f_id = ctx.get("facility_id")
    scope = risk if f_id is None else risk[risk.facility_id == f_id]
    pending = [r for r in recommendations if r["status"] == "PENDING"]
    critical = scope[scope.p_stockout_7 >= 0.5].sort_values("p_stockout_7", ascending=False)
    watch = scope[(scope.p_stockout_14 >= WATCH_THRESHOLD) & (scope.p_stockout_7 < 0.5)]
    orders = [p for p in procurement if f_id is None or p["facility_id"] == f_id]
    waste_value = float(scope.projected_waste_value.sum()) if not scope.empty else 0.0

    where = "the district" if f_id is None else ctx["facility_name"]
    if critical.empty:
        headline = f"No medicine at {where} is likely to run out this week."
    else:
        top = critical.iloc[0]
        headline = (
            f"{len(critical)} medicine(s) at {where} are likely to run out within 7 days; "
            f"most urgent: {top.medicine} at {top.facility} ({top.p_stockout_7:.0%} chance)."
        )

    actions = [
        dict(
            rec_id=r["id"],
            type=r["type"],
            priority=r["priority"],
            text=r.get("your_action") or r["action"],
            title=r["title"],
        )
        for r in sorted(pending, key=lambda r: r["priority"])[:MAX_ACTIONS]
    ]
    return dict(
        role=ctx.get("label", "District supply officer"),
        headline=headline,
        actions=actions,
        stats=dict(
            critical=int(len(critical)),
            watch=int(len(watch)),
            pending_decisions=len(pending),
            urgent_orders=sum(1 for p in orders if p["urgency"] == "URGENT"),
            routine_orders=sum(1 for p in orders if p["urgency"] != "URGENT"),
            projected_waste_value=round(waste_value, 2),
        ),
        watch_list=[
            dict(facility=w.facility, medicine=w.medicine, p_stockout_14=float(w.p_stockout_14))
            for w in watch.sort_values("p_stockout_14", ascending=False).head(MAX_ACTIONS).itertuples()
        ],
    )
