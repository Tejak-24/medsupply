"""User context: who is looking (district supply officer or a facility in-charge) and what they may act on.

The context personalises what the API returns. It is not authentication; write access is protected separately
by the optional API token (see `app.api.auth`). In production the facility would come from the signed-in identity.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import HTTPException, Query

from ..state import get_state
from .serialize import lookups

FacilityCode = Annotated[
    str | None,
    Query(pattern=r"^[A-Z0-9-]{2,12}$", description="Facility code of the user context, e.g. PHC-3"),
]
DISTRICT = dict(role="district", label="District supply officer", facility_id=None)


def resolve_context(facility: str | None) -> dict:
    """Turn an optional facility code into a user context. Unknown codes are a 404, not a silent fallback."""
    if not facility:
        return dict(DISTRICT)
    fac, _ = lookups()
    match = fac[fac.code == facility]
    if match.empty:
        raise HTTPException(404, f"Unknown facility code {facility}")
    name = match.iloc[0]["name"]
    return dict(
        role="facility",
        label=f"In-charge, {name}",
        facility_id=int(match.index[0]),
        facility_code=facility,
        facility_name=name,
    )


def _short(name: str) -> str:
    """'Amoxicillin 500 mg capsule' -> 'Amoxicillin'."""
    return name.split(" ", maxsplit=1)[0]


def your_action(rec: dict, ctx: dict) -> str:
    """Phrase a recommendation as a specific next step for the person viewing it."""
    fac, med = lookups()
    f = ctx.get("facility_id")
    p = rec.get("payload", {})
    medicine = _short(med.loc[rec["medicine_id"]]["name"])
    if rec["type"] == "TRANSFER":
        src, dst, qty = fac.loc[p["from_id"]]["name"], fac.loc[p["to_id"]]["name"], p["quantity"]
        if f == p["from_id"]:
            return (
                f"Pack and dispatch {qty} units of {medicine} to {dst}; "
                f"you keep at least {p['donor_reserve']} units in reserve."
            )
        if f == p["to_id"]:
            return (
                f"Expect {qty} units of {medicine} from {src} in about {p['eta_hours']:.1f} h; "
                "dispense the earliest-expiring batch first."
            )
        return f"Approve moving {qty} units of {medicine} from {src} to {dst}, then notify both facilities."
    if rec["type"] == "EMERGENCY_PROCURE":
        where = fac.loc[p["facility_id"]]["name"]
        if f is None:
            return f"Raise the emergency order for {p['quantity']} units of {medicine} for {where} today."
        return f"Confirm the emergency order of {p['quantity']} units of {medicine} and prepare storage."
    if rec["type"] == "EXPIRY_ACTION":
        where = fac.loc[rec["facility_ids"][0]]["name"]
        return f"Use the expiring {medicine} batch at {where} first, or offer it to nearby facilities."
    return rec.get("action", "")


def may_decide(rec: dict, ctx: dict) -> bool:
    """A facility in-charge may only decide on recommendations that involve their own facility."""
    return ctx.get("facility_id") is None or ctx["facility_id"] in rec["facility_ids"]


def scoped_recommendations(ctx: dict) -> list[dict]:
    """Recommendations visible in this context, each with a personalised next step."""
    recs = get_state().run["recommendations"]
    if ctx.get("facility_id") is not None:
        recs = [r for r in recs if ctx["facility_id"] in r["facility_ids"]]
    return [r | dict(your_action=your_action(r, ctx)) for r in recs]
