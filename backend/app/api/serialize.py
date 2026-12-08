"""Turn engine results (pandas / numpy / dates) into JSON-safe, labelled API payloads."""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from ..state import get_state


def clean(o: Any) -> Any:
    """Convert numpy/pandas/date values into JSON-safe Python values (NaN and infinity become null)."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, pd.DataFrame):
        return clean(o.to_dict("records"))
    if isinstance(o, np.integer):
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


def envelope(data: Any, run: dict | None = None, context: dict | None = None) -> dict:
    """Wrap a payload with provenance (run, scenario, time) and the user context it was computed for."""
    run = run or get_state().run
    return clean(
        dict(
            run_id=run["run_id"],
            scenario=run["scenario"],
            generated_at=run["generated_at"],
            as_of=run["as_of"],
            context=context or dict(role="district", label="District supply officer"),
            data=data,
        )
    )


def lookups() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Facilities and medicines indexed by id."""
    st = get_state()
    return st.ds.facilities.set_index("id"), st.ds.medicines.set_index("id")


def label(df: pd.DataFrame) -> pd.DataFrame:
    """Add human-readable facility and medicine names to a result table."""
    fac, med = lookups()
    df = df.copy()
    if "facility_id" in df:
        df["facility"] = df.facility_id.map(fac["name"])
        df["facility_code"] = df.facility_id.map(fac["code"])
    if "medicine_id" in df:
        df["medicine"] = df.medicine_id.map(med["name"])
        df["ven"] = df.medicine_id.map(med["ven"])
        df["category"] = df.medicine_id.map(med["category"])
    return df
