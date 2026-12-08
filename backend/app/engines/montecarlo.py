"""Monte Carlo inventory simulation shared by the risk engine, optimizer checks and crisis simulator.

For one facility x medicine it simulates N demand paths over H days:
  - daily demand ~ NegativeBinomial(mean = forecast_t * multiplier_t, shape = k)
  - stock is held as batches; each day expired batches are written off, then demand is served FEFO
  - scheduled arrivals land on a sampled day (mean + supplier noise)
Demand is drawn first from a seed fixed per series, so different policies evaluated on the same
series see the same demand paths (common random numbers).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

N_PATHS = 1000
HORIZON = 30


@dataclass
class SeriesInput:
    key: tuple
    mu: np.ndarray                       # (H,) mean daily demand
    k: float                             # NB shape
    batches: list                        # [(qty, expiry_day)]  expiry_day = days from today
    arrivals: list = field(default_factory=list)  # [(qty, mean_day, sd_day, expiry_day)]
    seed: int = 0


@dataclass
class SeriesResult:
    first_stockout: np.ndarray           # (N,) day index of first unmet demand, H if none
    stockout_days: np.ndarray            # (N,)
    unmet: np.ndarray                    # (N,)
    waste: np.ndarray                    # (N,)
    stock_p10: np.ndarray                # (H,)
    stock_p50: np.ndarray
    stock_p90: np.ndarray
    stockout_days_14: np.ndarray = None  # (N,) within the first 14 days
    unmet_14: np.ndarray = None

    def p_stockout(self, days: int) -> float:
        return float((self.first_stockout < days).mean())


def run(inp: SeriesInput, n: int = N_PATHS, horizon: int = HORIZON) -> SeriesResult:
    rng = np.random.default_rng(inp.seed)
    mu = np.clip(inp.mu[:horizon], 1e-9, None)
    k = max(inp.k, 1e-3)
    p = k / (k + mu)
    demand = rng.negative_binomial(k, np.broadcast_to(p, (n, horizon))).astype(float)
    demand[:, mu <= 1e-8] = 0.0

    qty, exp, arr = [], [], []
    for q, e in inp.batches:
        if q > 0:
            qty.append(float(q)); exp.append(float(e)); arr.append(np.zeros(n))
    for q, m, sd, e in inp.arrivals:
        if q > 0:
            day = np.maximum(np.rint(m + rng.normal(0, sd, n) if sd > 0 else np.full(n, m)), 0)
            qty.append(float(q)); exp.append(float(e)); arr.append(day)
    if not qty:
        stock = np.zeros((n, horizon))
        first = np.where((demand > 0).any(1), np.argmax(demand > 0, 1), horizon)
        z = np.zeros(horizon)
        return SeriesResult(first, (demand > 0).sum(1).astype(float), demand.sum(1), np.zeros(n), z, z, z,
                            (demand[:, :14] > 0).sum(1).astype(float), demand[:, :14].sum(1))

    order = np.argsort(exp, kind="stable")
    qty = np.array(qty)[order]
    exp = np.array(exp)[order]
    arrive = np.stack(arr, 1)[:, order]
    rem = np.broadcast_to(qty, (n, len(qty))).copy()
    waste = np.zeros(n)
    unmet_total = np.zeros(n)
    so_days = np.zeros(n)
    first = np.full(n, horizon)
    stock = np.zeros((n, horizon))
    so14 = np.zeros(n)
    unmet14 = np.zeros(n)
    for t in range(horizon):
        active = arrive <= t
        expired = exp <= t
        if expired.any():
            w = (rem[:, expired] * active[:, expired]).sum(1)
            waste += w
            rem[:, expired] = np.where(active[:, expired], 0.0, rem[:, expired])
        d = demand[:, t].copy()
        for b in range(len(qty)):
            take = np.minimum(d, rem[:, b] * active[:, b])
            rem[:, b] -= take
            d -= take
        short = d > 1e-9
        unmet_total += d
        so_days += short
        if t < 14:
            so14 += short
            unmet14 += d
        first = np.where(short & (first == horizon), t, first)
        stock[:, t] = (rem * active).sum(1)
    # stock still on hand at horizon end that expires within horizon is already counted
    pct = np.percentile(stock, [10, 50, 90], axis=0)
    return SeriesResult(first, so_days, unmet_total, waste, pct[0], pct[1], pct[2], so14, unmet14)
