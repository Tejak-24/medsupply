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
CRISIS_DAYS = 14  # the simulator scores policies on the first two weeks
EPS = 1e-9


@dataclass
class SeriesInput:
    """Everything the simulation needs for one facility x medicine."""

    key: tuple[int, int]
    mu: np.ndarray  # (H,) mean daily demand
    k: float  # negative-binomial shape (smaller = more variable)
    batches: list[tuple[float, float]]  # [(qty, expiry_day)], expiry_day = days from today
    arrivals: list[tuple[float, float, float, float]] = field(default_factory=list)  # [(qty, mean_day, sd_day, expiry)]
    seed: int = 0


@dataclass
class SeriesResult:
    """Per-path outcomes and stock percentiles of one simulation."""

    first_stockout: np.ndarray  # (N,) day index of first unmet demand, H if none
    stockout_days: np.ndarray  # (N,)
    unmet: np.ndarray  # (N,)
    waste: np.ndarray  # (N,)
    stock_p10: np.ndarray  # (H,)
    stock_p50: np.ndarray
    stock_p90: np.ndarray
    stockout_days_14: np.ndarray  # (N,) within the first 14 days
    unmet_14: np.ndarray

    def p_stockout(self, days: int) -> float:
        """Share of paths that run out of stock within `days` days."""
        return float((self.first_stockout < days).mean())


@dataclass
class _Layers:
    """Stock layers (on-hand batches and scheduled arrivals) sorted by expiry for FEFO dispensing."""

    qty: np.ndarray  # (B,) units per layer
    expiry: np.ndarray  # (B,) day the layer expires
    arrive: np.ndarray  # (N, B) day the layer becomes available on each path (0 for on-hand stock)


def _layers(inp: SeriesInput, rng: np.random.Generator, n: int) -> _Layers | None:
    """Collect on-hand batches and arrivals; arrival days are sampled per path. None if there is no stock at all."""
    qty, exp, arr = [], [], []
    for q, e in inp.batches:
        if q > 0:
            qty.append(float(q))
            exp.append(float(e))
            arr.append(np.zeros(n))
    for q, m, sd, e in inp.arrivals:
        if q > 0:
            day = np.maximum(np.rint(m + rng.normal(0, sd, n) if sd > 0 else np.full(n, m)), 0)
            qty.append(float(q))
            exp.append(float(e))
            arr.append(day)
    if not qty:
        return None
    order = np.argsort(exp, kind="stable")
    return _Layers(np.array(qty)[order], np.array(exp)[order], np.stack(arr, 1)[:, order])


def _without_stock(demand: np.ndarray, horizon: int) -> SeriesResult:
    """Every day with demand is a stockout day when there is no stock and nothing arriving."""
    n = demand.shape[0]
    has_demand = demand > 0
    zeros = np.zeros(horizon)
    return SeriesResult(
        first_stockout=np.where(has_demand.any(1), np.argmax(has_demand, 1), horizon),
        stockout_days=has_demand.sum(1).astype(float),
        unmet=demand.sum(1),
        waste=np.zeros(n),
        stock_p10=zeros,
        stock_p50=zeros,
        stock_p90=zeros,
        stockout_days_14=has_demand[:, :CRISIS_DAYS].sum(1).astype(float),
        unmet_14=demand[:, :CRISIS_DAYS].sum(1),
    )


def _serve(demand: np.ndarray, layers: _Layers, horizon: int) -> SeriesResult:
    """Day by day: write off expired layers, then serve demand first-expiry-first-out."""
    n = demand.shape[0]
    rem = np.broadcast_to(layers.qty, (n, len(layers.qty))).copy()
    waste, unmet, so_days, so14, unmet14 = (np.zeros(n) for _ in range(5))
    first = np.full(n, horizon)
    stock = np.zeros((n, horizon))
    for t in range(horizon):
        active = layers.arrive <= t
        expired = layers.expiry <= t
        if expired.any():
            waste += (rem[:, expired] * active[:, expired]).sum(1)
            rem[:, expired] = np.where(active[:, expired], 0.0, rem[:, expired])
        d = demand[:, t].copy()
        for b in range(len(layers.qty)):
            take = np.minimum(d, rem[:, b] * active[:, b])
            rem[:, b] -= take
            d -= take
        short = d > EPS
        unmet += d
        so_days += short
        if t < CRISIS_DAYS:
            so14 += short
            unmet14 += d
        first = np.where(short & (first == horizon), t, first)
        stock[:, t] = (rem * active).sum(1)
    pct = np.percentile(stock, [10, 50, 90], axis=0)
    return SeriesResult(first, so_days, unmet, waste, pct[0], pct[1], pct[2], so14, unmet14)


def run(inp: SeriesInput, n: int = N_PATHS, horizon: int = HORIZON) -> SeriesResult:
    """Simulate `n` demand paths over `horizon` days for one series.

    Demand is drawn before any arrival noise from a per-series seed, so two policies simulated on the same series
    face identical demand (common random numbers) and their difference is not sampling noise.
    """
    rng = np.random.default_rng(inp.seed)
    mu = np.clip(inp.mu[:horizon], EPS, None)
    k = max(inp.k, 1e-3)
    demand = rng.negative_binomial(k, np.broadcast_to(k / (k + mu), (n, horizon))).astype(float)
    demand[:, mu <= 1e-8] = 0.0
    layers = _layers(inp, rng, n)
    return _without_stock(demand, horizon) if layers is None else _serve(demand, layers, horizon)
