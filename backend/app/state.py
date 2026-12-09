"""In-memory application state: base dataset, cached pipeline run, decisions and audit trail."""

from __future__ import annotations

import threading
from datetime import datetime

import pandas as pd

from .data.generator import generate
from .engines import forecast as fc
from .engines import pipeline


class AppState:
    """Holds the demo dataset, the latest pipeline run, user decisions and the audit trail.

    All mutations happen under `lock`; every change re-runs the pipeline so all pages stay consistent.
    """

    def __init__(self, seed: int = 42) -> None:
        self.lock = threading.Lock()
        self.reset(seed)

    def reset(self, seed: int = 42) -> None:
        """Regenerate the dataset, re-evaluate the forecasters, clear decisions and run the pipeline."""
        self.seed = seed
        self.ds = generate(seed)
        self.evaluation = fc.backtest(fc.series_matrix(self.ds.consumption))
        self.champion = self.evaluation["champion"]
        self.audit_accuracy = fc.accuracy_audit(self.ds.consumption, self.champion)
        self.decisions: dict = {}
        self.audit: list = []
        self.run = None
        self.rerun()
        for r in self.run["recommendations"]:
            self._log(r["id"], "DETECTED", "system", r["what"])
            self._log(r["id"], "GENERATED", "system", r["title"], dict(engine=r["engine"]))

    def rerun(self) -> dict:
        """Run the pipeline on the current data and decisions."""
        self.run = pipeline.run(self.ds, self.champion, self.evaluation["per_series"], decisions=self.decisions)
        return self.run

    def _log(self, rec_id: str, event: str, actor: str, note: str, details: dict | None = None) -> None:
        self.audit.append(
            dict(
                id=len(self.audit) + 1,
                recommendation_id=rec_id,
                event=event,
                actor=actor,
                note=note,
                details=details or {},
                at=datetime.now().isoformat(timespec="seconds"),
            )
        )

    def decide(self, rec_id: str, decision: str, note: str = "", actor: str = "District supply officer") -> dict:
        """Approve or reject a pending recommendation; approval applies it and re-runs the pipeline."""
        rec = next((r for r in self.run["recommendations"] if r["id"] == rec_id), None)
        if rec is None:
            raise KeyError(rec_id)
        if rec["status"] != "PENDING":
            raise ValueError(f"Recommendation already {rec['status']}")
        if decision == "reject":
            self.decisions[rec_id] = dict(status="REJECTED")
            self._log(rec_id, "REJECTED", actor, note or "Rejected", dict(title=rec["title"]))
            self.rerun()
            return dict(status="REJECTED")
        outcome = self._apply(rec)
        self.decisions[rec_id] = dict(status="APPROVED")
        self._log(rec_id, "APPROVED", actor, note or "Approved", dict(title=rec["title"]))
        self.rerun()
        after = self._outcome(rec)
        self._log(rec_id, "OUTCOME", "system", after["summary"], after | outcome)
        return dict(status="APPROVED", outcome=after)

    def _apply(self, rec: dict) -> dict:
        """Apply an approved recommendation to the simulated stock or order book."""
        ds = self.ds
        if rec["type"] == "TRANSFER":
            t = rec["payload"]
            b = ds.batches
            new_rows = []
            for item in t["batches"]:
                idx = b.index[b.id == item["batch_id"]][0]
                q = int(item["quantity"])
                if b.at[idx, "quantity"] < q:
                    raise ValueError("Insufficient stock in source batch; transfer rejected")
                b.at[idx, "quantity"] = int(b.at[idx, "quantity"]) - q
                row = b.loc[idx].to_dict()
                row.update(
                    id=int(b.id.max()) + 1 + len(new_rows),
                    facility_id=t["to_id"],
                    quantity=q,
                    received_date=ds.as_of,
                    batch_no=row["batch_no"] + "-T",
                )
                new_rows.append(row)
            ds.batches = pd.concat([b, pd.DataFrame(new_rows)], ignore_index=True)
            if (ds.batches.quantity < 0).any():  # defensive: the check above makes this unreachable
                raise ValueError("Transfer would create negative inventory; rejected")
            return dict(applied="transfer", quantity=t["quantity"])
        if rec["type"] == "EMERGENCY_PROCURE":
            p = rec["payload"]
            o = ds.orders
            ds.orders = pd.concat(
                [
                    o,
                    pd.DataFrame(
                        [
                            dict(
                                id=int(o.id.max()) + 1,
                                supplier_id=p["supplier_id"],
                                facility_id=p["facility_id"],
                                medicine_id=p["medicine_id"],
                                quantity=p["quantity"],
                                order_date=ds.as_of,
                                expected_day=int(p["lead_days"]),
                                delay_days=0,
                                status="ORDERED",
                            )
                        ]
                    ),
                ],
                ignore_index=True,
            )
            return dict(applied="order", quantity=p["quantity"])
        return dict(applied="flagged_for_fefo")

    def _outcome(self, rec: dict) -> dict:
        """Describe the re-computed risk for the facilities a decision touched."""
        risk = self.run["risk"]
        parts = []
        for f in rec["facility_ids"]:
            r = risk[(risk.facility_id == f) & (risk.medicine_id == rec["medicine_id"])]
            if not r.empty:
                r = r.iloc[0]
                fname = self.ds.facilities.set_index("id").loc[f]["name"]
                parts.append(f"{fname}: P(stockout 7d) now {r.p_stockout_7:.0%}, {r.days_of_stock} days of stock")
        return dict(
            summary="Simulated outcome after re-running the pipeline: " + "; ".join(parts)
            if parts
            else "Batch flagged for first-expiry-first-out dispensing"
        )


class _SharedState:
    """Holds the single AppState of this process; built lazily, exactly once."""

    instance: AppState | None = None
    lock = threading.Lock()


def get_state() -> AppState:
    """Return the shared state, building it exactly once even under concurrent first requests."""
    if _SharedState.instance is None:
        with _SharedState.lock:
            if _SharedState.instance is None:
                _SharedState.instance = AppState()
    return _SharedState.instance
