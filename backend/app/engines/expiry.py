"""Batch-level expiry intelligence: deterministic FEFO projection against forecast demand.

For each facility x medicine, batches are consumed in First-Expiry-First-Out order at the
forecast mean daily demand. Units still in a batch on its expiry date are projected waste.
"""

from __future__ import annotations

from datetime import date

import pandas as pd


def project(batches: pd.DataFrame, daily_mean: dict[tuple[int, int], float], as_of: date) -> pd.DataFrame:
    """Project how much of each batch will be used before it expires.

    Args:
        batches: usable stock, one row per batch.
        daily_mean: forecast mean daily demand per (facility_id, medicine_id).
        as_of: the simulation's "today".

    Returns:
        One row per batch with days_to_expiry, projected_use, projected_waste and waste_value.
    """
    out = []
    for (f, m), g in batches.groupby(["facility_id", "medicine_id"]):
        mu = max(daily_mean.get((f, m), 0.0), 0.0)
        day = 0.0  # day on which the next unit is consumed
        for _, b in g.sort_values("expiry_date").iterrows():
            dte = (b.expiry_date - as_of).days
            if dte <= 0:
                out.append(
                    dict(
                        batch_id=b.id,
                        facility_id=f,
                        medicine_id=m,
                        batch_no=b.batch_no,
                        quantity=int(b.quantity),
                        expiry_date=b.expiry_date,
                        days_to_expiry=dte,
                        projected_use=0,
                        projected_waste=int(b.quantity),
                        unit_cost=b.unit_cost,
                    )
                )
                continue
            start = max(day, 0.0)
            capacity = max(dte - start, 0.0) * mu
            use = min(float(b.quantity), capacity)
            waste = float(b.quantity) - use
            day = start + (use / mu if mu > 0 else 0.0)
            out.append(
                dict(
                    batch_id=b.id,
                    facility_id=f,
                    medicine_id=m,
                    batch_no=b.batch_no,
                    quantity=int(b.quantity),
                    expiry_date=b.expiry_date,
                    days_to_expiry=dte,
                    projected_use=round(use),
                    projected_waste=round(waste),
                    unit_cost=b.unit_cost,
                )
            )
    df = pd.DataFrame(out)
    if not df.empty:
        df["waste_value"] = (df.projected_waste * df.unit_cost).round(2)
    return df
