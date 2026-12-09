"""Read-only endpoints. Every response is wrapped with provenance and the user context."""

from __future__ import annotations

from typing import Annotated, Any

import pandas as pd
from fastapi import APIRouter, HTTPException, Path, Query
from fastapi.responses import Response

from ..engines import simulator
from ..engines.briefing import build_briefing
from ..state import get_state
from .context import FacilityCode, resolve_context, scoped_recommendations
from .exports import to_csv
from .serialize import envelope, label, lookups

router = APIRouter(prefix="/api", tags=["data"])
DISCLAIMER = "Decision-support prototype on simulated data. Not clinically validated."
Payload = dict[str, Any]  # an envelope(): provenance + context + data
ItemId = Annotated[int, Path(ge=1, le=1000)]


@router.get("/health")
def health() -> Payload:
    """Liveness probe for the platform health check."""
    return {"status": "ok"}


@router.get("/meta")
def meta() -> Payload:
    """Reference data: facilities, medicines, suppliers, planted events and the selected forecaster."""
    st = get_state()
    return envelope(
        dict(
            facilities=st.ds.facilities,
            medicines=st.ds.medicines,
            suppliers=st.ds.suppliers,
            events=st.ds.events,
            champion=st.champion,
            seed=st.seed,
            disclaimer=DISCLAIMER,
        )
    )


@router.get("/briefing")
def briefing(facility: FacilityCode = None) -> Payload:
    """The assistant's daily briefing for the chosen role: headline, prioritised actions and a watch list."""
    ctx = resolve_context(facility)
    run = get_state().run
    data = build_briefing(label(run["risk"]), scoped_recommendations(ctx), run["procurement"], ctx)
    return envelope(data, context=ctx)


@router.get("/overview")
def overview(facility: FacilityCode = None) -> Payload:
    """Dashboard summary: KPIs, the three most urgent risks, the facility map and pending recommendations."""
    ctx = resolve_context(facility)
    st = get_state()
    run = st.run
    risk, exp = label(run["risk"]), run["expiry"]
    if ctx["facility_id"] is not None:
        risk = risk[risk.facility_id == ctx["facility_id"]]
        exp = exp[exp.facility_id == ctx["facility_id"]]
    soon = exp[(exp.days_to_expiry <= 30) & (exp.days_to_expiry > 0)] if not exp.empty else exp
    top = risk.sort_values(["p_stockout_7", "p_stockout_14"], ascending=False).head(3)
    fac, _ = lookups()
    all_risk = run["risk"]
    facilities = []
    for f_id, f in fac.iterrows():
        r = all_risk[all_risk.facility_id == f_id]
        facilities.append(
            dict(
                id=f_id,
                code=f.code,
                name=f["name"],
                type=f.type,
                lat=f.lat,
                lon=f.lon,
                max_p7=float(r.p_stockout_7.max()) if not r.empty else 0.0,
                at_risk=int((r.p_stockout_7 >= 0.5).sum()) if not r.empty else 0,
                donor_units=sum(t["quantity"] for t in run["transfers"] if t["from_id"] == f_id),
                waste_value=float(r.projected_waste_value.sum()) if not r.empty else 0.0,
            )
        )
    pending = [r for r in scoped_recommendations(ctx) if r["status"] == "PENDING"]
    orders = [p for p in run["procurement"] if ctx["facility_id"] is None or p["facility_id"] == ctx["facility_id"]]
    kpis = dict(
        medicines_tracked=int(st.ds.medicines.shape[0]),
        facilities=int(fac.shape[0]),
        at_risk_7d=int((risk.p_stockout_7 >= 0.5).sum()),
        at_risk_14d=int((risk.p_stockout_14 >= 0.5).sum()),
        expiring_30d_batches=len(soon),
        expiring_30d_units=int(soon.quantity.sum()) if len(soon) else 0,
        projected_waste_value=round(float(exp.waste_value.sum()), 2) if not exp.empty else 0.0,
        suggested_transfers=sum(1 for r in pending if r["type"] == "TRANSFER"),
        urgent_orders=sum(1 for p in orders if p["urgency"] == "URGENT"),
        pending_recommendations=len(pending),
    )
    top_cols = ["facility_id", "facility", "medicine_id", "medicine", "p_stockout_7", "p_stockout_14"]
    top_cols += ["days_of_stock", "expected_stockout_date", "stock_p10", "stock_p50", "stock_p90"]
    routes = [
        dict(from_id=t["from_id"], to_id=t["to_id"], quantity=t["quantity"], medicine_id=t["medicine_id"])
        for t in run["transfers"]
    ]
    return envelope(
        dict(
            kpis=kpis,
            top_risks=top[top_cols],
            facilities=facilities,
            routes_proposed=routes,
            recommendations=pending[:4],
        ),
        context=ctx,
    )


@router.get("/risk")
def risk(horizon: Annotated[int, Query(ge=7, le=30)] = 7, facility: FacilityCode = None) -> Payload:
    """Stockout probability for every facility x medicine at the chosen horizon, most at risk first."""
    if horizon not in (7, 14, 30):
        raise HTTPException(422, "horizon must be 7, 14 or 30")
    ctx = resolve_context(facility)
    st = get_state()
    df = label(st.run["risk"])
    if ctx["facility_id"] is not None:
        df = df[df.facility_id == ctx["facility_id"]]
    df = df.sort_values(f"p_stockout_{horizon}", ascending=False)
    method = dict(champion=st.champion, paths=1000, horizon_days=30)
    return envelope(dict(horizon=horizon, rows=df.drop(columns=["stock_p10", "stock_p90"]), method=method), context=ctx)


@router.get("/series/{facility_id}/{medicine_id}")
def series(facility_id: ItemId, medicine_id: ItemId) -> Payload:
    """The last 60 days of dispensing for one series, with its current risk row."""
    st = get_state()
    c = st.ds.consumption
    history = c[(c.facility_id == facility_id) & (c.medicine_id == medicine_id)].tail(60)
    r = st.run["risk"]
    row = r[(r.facility_id == facility_id) & (r.medicine_id == medicine_id)]
    if row.empty:
        raise HTTPException(404, "series not found")
    return envelope(dict(history=history[["date", "qty", "stocked_out"]], risk=label(row).iloc[0].to_dict()))


@router.get("/expiry")
def expiry(facility: FacilityCode = None) -> Payload:
    """Batches projected to expire unused under FEFO, with value at risk and suggested actions."""
    ctx = resolve_context(facility)
    exp = get_state().run["expiry"]
    if ctx["facility_id"] is not None:
        exp = exp[exp.facility_id == ctx["facility_id"]]
    rows = label(exp[exp.days_to_expiry <= 180]).sort_values(
        ["projected_waste", "days_to_expiry"], ascending=[False, True]
    )
    return envelope(
        dict(
            rows=rows,
            total_waste_units=int(exp.projected_waste.sum()),
            total_waste_value=round(float(exp.waste_value.sum()), 2),
            method="FEFO projection at forecast mean demand",
        ),
        context=ctx,
    )


def _transfer_rows() -> list[dict]:
    fac, med = lookups()
    return [
        t
        | dict(
            from_name=fac.loc[t["from_id"]]["name"],
            to_name=fac.loc[t["to_id"]]["name"],
            medicine=med.loc[t["medicine_id"]]["name"],
        )
        for t in get_state().run["transfers"]
    ]


@router.get("/redistribution")
def redistribution() -> Payload:
    """The optimizer's transfer plan with explanations and binding constraints."""
    fac, med = lookups()
    unmet = [
        dict(facility=fac.loc[f]["name"], medicine=med.loc[res["medicine_id"]]["name"], units=s, reason=res["status"])
        for res in get_state().run["optimizer"]
        for f, s in res["shortfall"].items()
    ]
    return envelope(dict(transfers=_transfer_rows(), unmet=unmet, solver="SciPy milp (HiGHS), solved per medicine"))


def _procurement_rows(ctx: dict) -> list[dict]:
    rows = get_state().run["procurement"]
    if ctx["facility_id"] is not None:
        rows = [p for p in rows if p["facility_id"] == ctx["facility_id"]]
    return label(pd.DataFrame(rows)).to_dict("records") if rows else []


@router.get("/procurement")
def procurement(facility: FacilityCode = None) -> Payload:
    """Recommended purchase orders (reorder point / order-up-to), urgent ones first."""
    ctx = resolve_context(facility)
    rows = _procurement_rows(ctx)
    total = round(sum(r["cost"] for r in rows), 2)
    urgent = sum(1 for r in rows if r["urgency"] == "URGENT")
    return envelope(dict(rows=rows, total_cost=total, urgent=urgent), context=ctx)


@router.get("/recommendations")
def recommendations(
    status: Annotated[str | None, Query(pattern="^(PENDING|APPROVED|REJECTED|EXECUTED)$")] = None,
    facility: FacilityCode = None,
) -> Payload:
    """Recommendations visible to the chosen role, optionally filtered by status."""
    ctx = resolve_context(facility)
    recs = scoped_recommendations(ctx)
    if status:
        recs = [r for r in recs if r["status"] == status]
    return envelope(dict(rows=recs), context=ctx)


@router.get("/audit")
def audit() -> Payload:
    """Append-only log of decisions and pipeline runs."""
    return envelope(dict(rows=list(reversed(get_state().audit))))


@router.get("/forecast-evaluation")
def evaluation() -> Payload:
    """Rolling-origin backtest of every forecaster, the champion and the accuracy audit."""
    st = get_state()
    ev = st.evaluation
    note = (
        "Rolling-origin backtest on simulated history. The model partly recovers structure that the generator "
        "created; the pipeline, not the score, is the contribution."
    )
    return envelope(
        dict(
            methods=ev["methods"],
            champion=ev["champion"],
            origins=ev["origins"],
            horizon_days=ev["horizon_days"],
            series=ev["series_count"],
            accuracy=st.audit_accuracy,
            note=note,
        )
    )


@router.get("/scenarios/presets")
def presets() -> Payload:
    """Ready-made what-if scenarios for the simulator."""
    return envelope(dict(rows=simulator.PRESETS))


# ------------------------------------------------------------------ CSV exports for spreadsheets
def _csv_response(text: str, filename: str) -> Response:
    """A downloadable CSV attachment."""
    return Response(
        content=text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export/procurement.csv", response_class=Response)
def export_procurement(facility: FacilityCode = None) -> Response:
    """Purchase orders as CSV, ready to share with the procurement office."""
    columns = [
        ("urgency", "Urgency"),
        ("facility", "Facility"),
        ("medicine", "Medicine"),
        ("quantity", "Order quantity"),
        ("supplier", "Supplier"),
        ("expected_arrival", "Expected arrival"),
        ("unit_price", "Unit price (INR)"),
        ("cost", "Cost (INR)"),
        ("reorder_point", "Reorder point"),
        ("position", "Inventory position"),
    ]
    return _csv_response(to_csv(_procurement_rows(resolve_context(facility)), columns), "medsupply-orders.csv")


@router.get("/export/transfers.csv", response_class=Response)
def export_transfers() -> Response:
    """The proposed transfer plan as CSV, for dispatch planning."""
    columns = [
        ("from_name", "From"),
        ("to_name", "To"),
        ("medicine", "Medicine"),
        ("quantity", "Quantity"),
        ("eta_hours", "ETA (hours)"),
        ("distance_km", "Distance (km)"),
        ("cost", "Cost (INR)"),
        ("rescued_units", "Units saved from expiry"),
    ]
    return _csv_response(to_csv(_transfer_rows(), columns), "medsupply-transfers.csv")
