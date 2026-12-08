"""MedSupply REST API. Every response carries run_id, scenario and generated_at for provenance."""
from __future__ import annotations

import math
from datetime import date, datetime

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .engines import simulator
from .state import get_state

app = FastAPI(title="MedSupply API", version="1.0",
              description="Decision-support prototype on simulated data. Not clinically validated.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def clean(o):
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, pd.DataFrame):
        return clean(o.to_dict("records"))
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        v = float(o)
        return None if math.isnan(v) or math.isinf(v) else v
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.ndarray):
        return clean(o.tolist())
    if isinstance(o, (date, datetime, pd.Timestamp)):
        return o.isoformat()
    return o


def envelope(data, run=None):
    st = get_state()
    run = run or st.run
    return clean(dict(run_id=run["run_id"], scenario=run["scenario"], generated_at=run["generated_at"],
                      as_of=run["as_of"], data=data))


def names():
    st = get_state()
    return (st.ds.facilities.set_index("id"), st.ds.medicines.set_index("id"))


def label(df: pd.DataFrame) -> pd.DataFrame:
    fac, med = names()
    df = df.copy()
    if "facility_id" in df:
        df["facility"] = df.facility_id.map(fac["name"])
        df["facility_code"] = df.facility_id.map(fac["code"])
    if "medicine_id" in df:
        df["medicine"] = df.medicine_id.map(med["name"])
        df["ven"] = df.medicine_id.map(med["ven"])
        df["category"] = df.medicine_id.map(med["category"])
    return df


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/meta")
def meta():
    st = get_state()
    fac = st.ds.facilities.copy()
    return envelope(dict(facilities=fac, medicines=st.ds.medicines, suppliers=st.ds.suppliers,
                         events=st.ds.events, champion=st.champion, seed=st.seed,
                         disclaimer="Decision-support prototype on simulated data. Not clinically validated."))


@app.get("/api/overview")
def overview():
    st = get_state()
    run = st.run
    risk = label(run["risk"])
    exp = run["expiry"]
    soon = exp[(exp.days_to_expiry <= 30) & (exp.days_to_expiry > 0)] if not exp.empty else exp
    at7 = risk[risk.p_stockout_7 >= 0.5]
    top = risk.sort_values(["p_stockout_7", "p_stockout_14"], ascending=False).head(3)
    fac, _ = names()
    fac_status = []
    for f_id, f in fac.iterrows():
        r = risk[risk.facility_id == f_id]
        donor_units = sum(t["quantity"] for t in run["transfers"] if t["from_id"] == f_id)
        fac_status.append(dict(id=f_id, code=f.code, name=f["name"], type=f.type, lat=f.lat, lon=f.lon,
                               max_p7=float(r.p_stockout_7.max()) if not r.empty else 0.0,
                               at_risk=int((r.p_stockout_7 >= 0.5).sum()) if not r.empty else 0,
                               donor_units=donor_units,
                               waste_value=float(r.projected_waste_value.sum()) if not r.empty else 0.0))
    pending = [r for r in run["recommendations"] if r["status"] == "PENDING"]
    kpis = dict(
        medicines_tracked=int(st.ds.medicines.shape[0]), facilities=int(fac.shape[0]),
        at_risk_7d=int(len(at7)), at_risk_14d=int((risk.p_stockout_14 >= 0.5).sum()),
        expiring_30d_batches=int(len(soon)), expiring_30d_units=int(soon.quantity.sum()) if len(soon) else 0,
        projected_waste_value=round(float(exp.waste_value.sum()), 2) if not exp.empty else 0.0,
        suggested_transfers=len([r for r in pending if r["type"] == "TRANSFER"]),
        urgent_orders=len([p for p in run["procurement"] if p["urgency"] == "URGENT"]),
        pending_recommendations=len(pending),
    )
    return envelope(dict(
        kpis=kpis,
        top_risks=top[["facility_id", "facility", "medicine_id", "medicine", "p_stockout_7", "p_stockout_14",
                       "days_of_stock", "expected_stockout_date", "stock_p10", "stock_p50", "stock_p90"]],
        facilities=fac_status, routes_proposed=[dict(from_id=t["from_id"], to_id=t["to_id"], quantity=t["quantity"],
                                                    medicine_id=t["medicine_id"]) for t in run["transfers"]],
        recommendations=pending[:4],
    ))


@app.get("/api/risk")
def risk(horizon: int = 7):
    if horizon not in (7, 14, 30):
        raise HTTPException(400, "horizon must be 7, 14 or 30")
    st = get_state()
    df = label(st.run["risk"]).sort_values(f"p_stockout_{horizon}", ascending=False)
    return envelope(dict(horizon=horizon, rows=df.drop(columns=["stock_p10", "stock_p90"]),
                         method=dict(champion=st.champion, paths=1000, horizon_days=30)))


@app.get("/api/series/{facility_id}/{medicine_id}")
def series(facility_id: int, medicine_id: int):
    st = get_state()
    c = st.ds.consumption
    h = c[(c.facility_id == facility_id) & (c.medicine_id == medicine_id)].tail(60)
    r = st.run["risk"]
    row = r[(r.facility_id == facility_id) & (r.medicine_id == medicine_id)]
    if row.empty:
        raise HTTPException(404, "series not found")
    return envelope(dict(history=h[["date", "qty", "stocked_out"]], risk=label(row).iloc[0].to_dict()))


@app.get("/api/expiry")
def expiry():
    st = get_state()
    exp = st.run["expiry"]
    df = label(exp[exp.days_to_expiry <= 180]).sort_values(["projected_waste", "days_to_expiry"], ascending=[False, True])
    return envelope(dict(rows=df, total_waste_units=int(exp.projected_waste.sum()),
                         total_waste_value=round(float(exp.waste_value.sum()), 2),
                         method="FEFO projection at forecast mean demand"))


@app.get("/api/redistribution")
def redistribution():
    st = get_state()
    fac, med = names()
    rows = []
    for t in st.run["transfers"]:
        rows.append(t | dict(from_name=fac.loc[t["from_id"]]["name"], to_name=fac.loc[t["to_id"]]["name"],
                             medicine=med.loc[t["medicine_id"]]["name"]))
    unmet = []
    for res in st.run["optimizer"]:
        for f, s in res["shortfall"].items():
            unmet.append(dict(facility=fac.loc[f]["name"], medicine=med.loc[res["medicine_id"]]["name"],
                              units=s, reason=res["status"]))
    return envelope(dict(transfers=rows, unmet=unmet, solver="SciPy milp (HiGHS), solved per medicine"))


@app.get("/api/procurement")
def procurement():
    st = get_state()
    df = label(pd.DataFrame(st.run["procurement"])) if st.run["procurement"] else pd.DataFrame()
    total = float(df.cost.sum()) if not df.empty else 0.0
    return envelope(dict(rows=df, total_cost=round(total, 2),
                         urgent=int((df.urgency == "URGENT").sum()) if not df.empty else 0))


@app.get("/api/recommendations")
def recommendations(status: str | None = None):
    st = get_state()
    recs = st.run["recommendations"]
    if status:
        recs = [r for r in recs if r["status"] == status.upper()]
    return envelope(dict(rows=recs))


class Decision(BaseModel):
    decision: str
    note: str = ""


@app.post("/api/recommendations/{rec_id}/decision")
def decide(rec_id: str, body: Decision):
    if body.decision not in ("approve", "reject"):
        raise HTTPException(400, "decision must be approve or reject")
    st = get_state()
    with st.lock:
        try:
            res = st.decide(rec_id, body.decision, body.note)
        except KeyError:
            raise HTTPException(404, "recommendation not found")
        except ValueError as e:
            raise HTTPException(409, str(e))
    return envelope(res)


@app.get("/api/audit")
def audit():
    st = get_state()
    return envelope(dict(rows=list(reversed(st.audit))))


@app.get("/api/forecast-evaluation")
def evaluation():
    st = get_state()
    ev = st.evaluation
    return envelope(dict(methods=ev["methods"], champion=ev["champion"], origins=ev["origins"],
                         horizon_days=ev["horizon_days"], series=ev["series_count"], accuracy=st.audit_accuracy,
                         note="Rolling-origin backtest on simulated history. The model partly recovers "
                              "structure that the generator created; the pipeline, not the score, is the contribution."))


@app.get("/api/scenarios/presets")
def presets():
    return envelope(dict(rows=simulator.PRESETS))


class Scenario(BaseModel):
    name: str = "Custom scenario"
    transforms: list[dict]


@app.post("/api/simulate")
def simulate(body: Scenario):
    st = get_state()
    try:
        out = simulator.simulate(st.ds, st.champion, st.evaluation["per_series"], body.transforms, body.name)
    except KeyError as e:
        raise HTTPException(400, f"unknown code in scenario: {e}")
    out["top_risks"] = label(out["top_risks"])[["facility", "medicine", "p_stockout_7", "p_stockout_14",
                                                "days_of_stock", "mean_daily_demand"]]
    fac, med = names()
    out["transfers"] = [dict(from_name=fac.loc[t["from_id"]]["name"], to_name=fac.loc[t["to_id"]]["name"],
                             medicine=med.loc[t["medicine_id"]]["name"], quantity=t["quantity"])
                        for t in out["transfers"]]
    return clean(dict(run_id=out["run_id"], scenario=out["scenario"], generated_at=out["generated_at"], data=out))


@app.post("/api/reset")
def reset(seed: int = 42):
    st = get_state()
    with st.lock:
        st.reset(seed)
    return envelope(dict(status="reset", seed=seed))



import os  # noqa: E402
from pathlib import Path  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

_static = Path(os.environ.get("STATIC_DIR", Path(__file__).resolve().parents[2] / "frontend" / "dist"))
if _static.is_dir():
    app.mount("/assets", StaticFiles(directory=_static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = _static / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(_static / "index.html")



import threading  # noqa: E402


@app.on_event("startup")
def _warm_up():
    threading.Thread(target=get_state, daemon=True).start()