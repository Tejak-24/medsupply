"""State-changing endpoints: decisions, simulations and the demo reset.

All are rate limited and, when API_TOKEN is configured, require a bearer token.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from ..config import settings
from ..engines import simulator
from ..schemas import REC_ID_PATTERN, DecisionRequest, ScenarioRequest
from ..security import RateLimiter
from ..state import get_state
from .auth import require_token
from .context import may_decide, resolve_context
from .serialize import clean, envelope, label, lookups

rate_limit = RateLimiter(settings.rate_limit_per_minute)
router = APIRouter(prefix="/api", tags=["actions"], dependencies=[Depends(rate_limit), Depends(require_token)])


@router.post("/recommendations/{rec_id}/decision")
def decide(rec_id: Annotated[str, Path(pattern=REC_ID_PATTERN)], body: DecisionRequest) -> dict[str, Any]:
    """Approve or reject a recommendation. A facility in-charge may only decide on their own facility's items."""
    ctx = resolve_context(body.facility)
    st = get_state()
    with st.lock:
        rec = next((r for r in st.run["recommendations"] if r["id"] == rec_id), None)
        if rec is None:
            raise HTTPException(404, "recommendation not found")
        if not may_decide(rec, ctx):
            raise HTTPException(403, "This recommendation does not involve your facility")
        try:
            res = st.decide(rec_id, body.decision, body.note, actor=ctx["label"])
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
    return envelope(res, context=ctx)


@router.post("/simulate")
def simulate(body: ScenarioRequest) -> dict[str, Any]:
    """Run a what-if scenario through the full pipeline and compare four response policies."""
    st = get_state()
    fac, med = lookups()
    known = set(fac.code)
    transforms = [t.model_dump(exclude_none=True) for t in body.transforms]
    for t in transforms:
        codes = t.get("facility_codes", []) + ([t["facility_code"]] if "facility_code" in t else [])
        unknown = [c for c in codes if c not in known]
        if unknown:
            raise HTTPException(422, f"Unknown facility code(s): {', '.join(unknown)}")
    out = simulator.simulate(st.ds, st.champion, st.evaluation["per_series"], transforms, body.name)
    cols = ["facility", "medicine", "p_stockout_7", "p_stockout_14", "days_of_stock", "mean_daily_demand"]
    out["top_risks"] = label(out["top_risks"])[cols]
    out["transfers"] = [
        dict(
            from_name=fac.loc[t["from_id"]]["name"],
            to_name=fac.loc[t["to_id"]]["name"],
            medicine=med.loc[t["medicine_id"]]["name"],
            quantity=t["quantity"],
        )
        for t in out["transfers"]
    ]
    return clean(dict(run_id=out["run_id"], scenario=out["scenario"], generated_at=out["generated_at"], data=out))


@router.post("/reset")
def reset(seed: Annotated[int, Query(ge=1, le=10_000)] = 42) -> dict[str, Any]:
    """Regenerate the demo data and clear all decisions (can be disabled with ENABLE_RESET=false)."""
    if not settings.enable_reset:
        raise HTTPException(403, "Reset is disabled on this deployment")
    st = get_state()
    with st.lock:
        st.reset(seed)
    return envelope(dict(status="reset", seed=seed))
