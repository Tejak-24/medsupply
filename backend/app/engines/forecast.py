"""Demand forecasting: transparent baselines, backtest-based model selection, dispersion fit.

Methods compared (rolling-origin backtest, 7-day horizon, 4 weekly origins):
  - seasonal_naive : same weekday last week
  - ma28           : 28-day moving average x weekday profile
  - ewma           : exponentially weighted mean (half-life 7 days) x weekday profile
The method with the lowest overall WAPE becomes the champion used by the pipeline.
Days flagged as stocked out are censored: they are excluded from every demand estimate.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from itertools import pairwise

import numpy as np
import pandas as pd
from scipy.stats import nbinom

METHODS = ("seasonal_naive", "ma28", "ewma")


def _weekday_profile(s: pd.Series) -> np.ndarray:
    tail = s.dropna().iloc[-84:]
    if tail.empty or tail.mean() == 0:
        return np.ones(7)
    by = tail.groupby(tail.index.map(lambda d: d.weekday())).mean()
    prof = np.array([by.get(i, tail.mean()) for i in range(7)]) / tail.mean()
    return np.where(prof > 0, prof, 1.0)


def _level(s: pd.Series, method: str) -> float:
    clean = s.dropna()
    if clean.empty:
        return 0.0
    if method == "ma28":
        return float(clean.iloc[-28:].mean())
    if method == "ewma":
        return float(clean.ewm(halflife=7).mean().iloc[-1])
    return float(clean.iloc[-7:].mean())


def predict(s: pd.Series, method: str, horizon_dates: Sequence[date]) -> np.ndarray:
    """Mean demand per future date from a daily demand series indexed by date (NaN = censored day)."""
    if method == "seasonal_naive":
        clean = s.ffill().fillna(0)
        last_week = clean.iloc[-7:]
        lookup = {d.weekday(): v for d, v in last_week.items()}
        return np.array([lookup.get(d.weekday(), last_week.mean()) for d in horizon_dates], dtype=float)
    prof = _weekday_profile(s)
    lvl = _level(s, method)
    return np.array([lvl * prof[d.weekday()] for d in horizon_dates], dtype=float)


def series_matrix(consumption: pd.DataFrame) -> dict[tuple[int, int], pd.Series]:
    """Demand series per (facility_id, medicine_id), with NaN on censored (stocked-out) days."""
    out = {}
    c = consumption.copy()
    c["demand"] = c["qty"].where(c["stocked_out"] == 0)
    for key, g in c.groupby(["facility_id", "medicine_id"]):
        out[key] = g.set_index("date")["demand"].astype(float)
    return out


def backtest(series: dict, origins: int = 4, horizon: int = 7) -> dict:
    """Rolling-origin backtest. Returns overall metrics per method and per-series WAPE of each method."""
    abs_err = dict.fromkeys(METHODS, 0.0)
    actual_sum = 0.0
    naive_mae_denom = 0.0
    per_series = {}
    n_points = 0
    for key, s in series.items():
        s_err = dict.fromkeys(METHODS, 0.0)
        s_act = 0.0
        for o in range(origins, 0, -1):
            cut = len(s) - o * horizon
            train, test = s.iloc[:cut], s.iloc[cut : cut + horizon]
            mask = test.notna().values
            if mask.sum() == 0:
                continue
            for m in METHODS:
                pred = predict(train, m, list(test.index))
                e = np.abs(pred[mask] - test.values[mask]).sum()
                abs_err[m] += e
                s_err[m] += e
            a = test.values[mask].sum()
            actual_sum += a
            s_act += a
            n_points += int(mask.sum())
            # in-sample one-step seasonal naive MAE for MASE scaling
            tr = train.dropna()
            if len(tr) > 7:
                naive_mae_denom += np.abs(tr.values[7:] - tr.values[:-7]).mean() * mask.sum()
        per_series[key] = {m: (s_err[m] / s_act if s_act > 0 else np.nan) for m in METHODS}
    overall = []
    for m in METHODS:
        overall.append(
            dict(
                method=m,
                mae=round(abs_err[m] / max(n_points, 1), 3),
                wape=round(abs_err[m] / actual_sum, 4) if actual_sum else None,
                mase=round(abs_err[m] / naive_mae_denom, 3) if naive_mae_denom else None,
            )
        )
    champion = min(overall, key=lambda r: r["wape"])["method"]
    return dict(
        methods=overall,
        champion=champion,
        per_series=per_series,
        origins=origins,
        horizon_days=horizon,
        series_count=len(series),
    )


def dispersion(s: pd.Series, mu: float) -> float:
    """Negative-binomial shape k from recent variance: var = mu + mu^2/k. Clipped to [2, 200]."""
    clean = s.dropna().iloc[-56:]
    if len(clean) < 14 or mu <= 0:
        return 10.0
    resid = clean.values - clean.rolling(7, min_periods=1).mean().values
    var = max(float(np.var(resid)) + mu * 0.0, 1e-6)
    excess = var - mu
    if excess <= 0:
        return 200.0
    return float(np.clip(mu * mu / excess, 2.0, 200.0))


def anomaly(s: pd.Series) -> dict:
    """Robust z-score of recent days vs 28-day median/MAD, plus 7-day vs 28-day level ratio."""
    clean = s.dropna()
    if len(clean) < 35:
        return dict(flag=False, max_z=0.0, ratio=1.0)
    base = clean.iloc[-35:-7]
    med = float(base.median())
    mad = float((base - med).abs().median()) * 1.4826 or 1.0
    recent = clean.iloc[-7:]
    z = ((recent - med) / mad).values
    ratio = float(recent.mean() / base.mean()) if base.mean() > 0 else 1.0
    flag = bool((np.abs(z) > 3.5).sum() >= 2 or ratio > 1.4)
    return dict(flag=flag, max_z=round(float(np.max(z)), 2), ratio=round(ratio, 2))


def accuracy_audit(
    consumption: pd.DataFrame, champion: str, origins: int = 4, horizon: int = 7, seed: int = 11
) -> dict:
    """Three checks that the numbers can be trusted.

    All are measured on held-out weeks, using only data from before each cut-off:

    1. Noise floor: the generator's hidden true demand rate, used as a forecast, gives the lowest error any
       method could reach on this data. The champion's WAPE is reported against it.
    2. Interval coverage: share of held-out days inside the negative-binomial 10-90% interval (nominal 80%).
    3. Stockout-probability calibration: for each series and cut-off, five stock levels (2-10 days of cover)
       are set; the engine's P(7-day demand > stock) is compared with what actually happened in the held-out
       week. Reported as reliability bins and Brier score vs a no-skill baseline.
    """
    rng = np.random.default_rng(seed)
    c = consumption.copy()
    c["demand"] = c["qty"].where(c["stocked_out"] == 0)
    has_truth = "true_mean" in c
    err_champ = err_oracle = actual = 0.0
    inside = total = 0
    probs, outcomes = [], []
    for _, group in c.groupby(["facility_id", "medicine_id"]):
        g = group.set_index("date")
        s = g["demand"].astype(float)
        for o in range(origins, 0, -1):
            cut = len(s) - o * horizon
            train, test = s.iloc[:cut], s.iloc[cut : cut + horizon]
            mask = test.notna().values
            if mask.sum() < horizon:
                continue
            mu = predict(train, champion, list(test.index))
            y = test.values
            err_champ += np.abs(mu - y).sum()
            actual += y.sum()
            if has_truth:
                err_oracle += np.abs(g["true_mean"].iloc[cut : cut + horizon].values - y).sum()
            k = dispersion(train, float(mu.mean()))
            p = k / (k + np.maximum(mu, 1e-9))
            lo, hi = nbinom.ppf(0.1, k, p), nbinom.ppf(0.9, k, p)
            inside += int(((y >= lo) & (y <= hi)).sum())
            total += len(y)
            if mu.sum() <= 0:
                continue
            sims = rng.negative_binomial(k, np.broadcast_to(p, (2000, horizon))).sum(1)
            for cover in (2, 4, 6, 8, 10):
                stock = cover * mu.mean()
                probs.append(float((sims > stock).mean()))
                outcomes.append(float(y.sum() > stock))
    probs, outcomes = np.array(probs), np.array(outcomes)
    brier = float(np.mean((probs - outcomes) ** 2))
    base = float(np.mean((outcomes.mean() - outcomes) ** 2))
    bins = []
    edges = [0, 0.1, 0.3, 0.5, 0.7, 0.9, 1.0001]
    for a, b in pairwise(edges):
        sel = (probs >= a) & (probs < b)
        if sel.sum():
            bins.append(
                dict(
                    range=f"{a:.0%}-{min(b, 1):.0%}",
                    cases=int(sel.sum()),
                    predicted=round(float(probs[sel].mean()), 3),
                    observed=round(float(outcomes[sel].mean()), 3),
                )
            )
    champ_wape = err_champ / actual
    out = dict(
        champion=champion,
        champion_wape=round(champ_wape, 4),
        interval_coverage=round(inside / max(total, 1), 3),
        interval_nominal=0.8,
        stockout_calibration=dict(
            cases=len(probs),
            brier=round(brier, 4),
            no_skill_brier=round(base, 4),
            brier_skill_score=round(1 - brier / base, 3) if base else None,
            bins=bins,
        ),
    )
    if has_truth:
        floor = err_oracle / actual
        out.update(noise_floor_wape=round(floor, 4), gap_to_floor=round(champ_wape / floor - 1, 3))
    return out
