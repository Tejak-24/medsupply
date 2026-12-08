"""Synthetic healthcare supply-chain data for one fictional district.

All data is simulated. Deterministic for a given seed. Planted demonstration cases:
  1. PHC-3 has ~4 days of Amoxicillin left after a respiratory demand spike (1.8x for 6 days).
  2. CHC-2 holds an Amoxicillin batch expiring in 12 days that it cannot fully use in time;
     its 14-day reserve limits how much it can give, so the optimizer's reserve constraint binds.
  3. MedLife Distributors has a 10-day delay on Amoxicillin deliveries.
  4. PHC-5 is low on ORS (used by the outbreak scenario in the simulator).
  6. PHC-2 has ~3 days of insulin; cold-chain rules block transfers, so an emergency order is needed.
  5. PHC-2 had a Paracetamol stockout ~2 months ago (censored demand in history).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd

AS_OF = date(2026, 12, 8)  # "today" in the simulation
HISTORY_DAYS = 180
CURRENCY = "INR"

FACILITIES = [
    # code, name, type, lat, lon, demand multiplier
    ("WH-1", "Navgarh District Warehouse", "WAREHOUSE", 22.720, 77.540, 0.0),
    ("DH-1", "Navgarh District Hospital", "DISTRICT_HOSPITAL", 22.700, 77.500, 4.0),
    ("CHC-1", "CHC Sundarpur", "CHC", 22.880, 77.420, 2.0),
    ("CHC-2", "CHC Kheda", "CHC", 22.560, 77.660, 1.25),
    ("PHC-1", "PHC Devgaon", "PHC", 22.950, 77.560, 1.0),
    ("PHC-2", "PHC Kalpi", "PHC", 22.820, 77.300, 0.9),
    ("PHC-3", "PHC Moti Nagar", "PHC", 22.610, 77.760, 1.0),
    ("PHC-4", "PHC Sonpur", "PHC", 22.470, 77.420, 0.8),
    ("PHC-5", "PHC Tirthpura", "PHC", 22.640, 77.280, 1.1),
]

MEDICINES = [
    # code, name, category, unit cost INR, VEN, shelf life days, base daily demand at a PHC, pack size, cold chain
    ("AMX500", "Amoxicillin 500 mg capsule", "Antibiotic", 2.1, "V", 730, 20, 100, 0),
    ("PCM500", "Paracetamol 500 mg tablet", "Analgesic", 0.6, "E", 1095, 60, 100, 0),
    ("ORS", "ORS sachet (WHO formula)", "Rehydration", 5.0, "V", 730, 15, 50, 0),
    ("ZNC20", "Zinc 20 mg dispersible tablet", "Rehydration", 0.9, "V", 730, 12, 100, 0),
    ("MET500", "Metformin 500 mg tablet", "Antidiabetic", 0.8, "E", 1095, 40, 100, 0),
    ("AML5", "Amlodipine 5 mg tablet", "Antihypertensive", 0.7, "E", 1095, 30, 100, 0),
    ("INSR", "Insulin regular 40 IU/ml, 10 ml vial", "Antidiabetic", 160.0, "V", 540, 0.8, 1, 1),
    ("OXY10", "Oxytocin 10 IU injection", "Obstetric", 12.0, "V", 540, 0.6, 10, 1),
    ("ACT", "Artemether-lumefantrine tablet pack", "Antimalarial", 18.0, "V", 730, 3, 10, 0),
    ("SAL100", "Salbutamol 100 mcg inhaler", "Respiratory", 110.0, "E", 730, 0.8, 1, 0),
    ("IFA", "Iron + folic acid tablet", "Supplement", 0.3, "E", 1095, 50, 100, 0),
    ("CTX", "Ceftriaxone 1 g injection", "Antibiotic", 35.0, "V", 730, 2, 10, 0),
]

SUPPLIERS = [
    # id, name, lead mean, lead sd, is_emergency, price multiplier
    (1, "MedLife Distributors", 7.0, 2.0, 0, 1.0),
    (2, "Shree Pharma Supply", 9.0, 2.5, 0, 0.97),
    (3, "RapidMed Emergency Supply", 2.0, 0.5, 1, 1.5),
]

MIN_RESERVE_DAYS = 14
TARGET_COVER_DAYS = 14


@dataclass
class Dataset:
    as_of: date
    facilities: pd.DataFrame
    medicines: pd.DataFrame
    suppliers: pd.DataFrame
    batches: pd.DataFrame
    consumption: pd.DataFrame
    orders: pd.DataFrame
    routes: pd.DataFrame
    events: list = field(default_factory=list)

    def copy(self) -> Dataset:
        return Dataset(
            as_of=self.as_of,
            facilities=self.facilities.copy(),
            medicines=self.medicines.copy(),
            suppliers=self.suppliers.copy(),
            batches=self.batches.copy(),
            consumption=self.consumption.copy(),
            orders=self.orders.copy(),
            routes=self.routes.copy(),
            events=list(self.events),
        )


def _haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def generate(seed: int = 42) -> Dataset:
    rng = np.random.default_rng(seed)
    fac = pd.DataFrame(FACILITIES, columns=["code", "name", "type", "lat", "lon", "demand_mult"])
    fac.insert(0, "id", range(1, len(fac) + 1))
    fac["has_cold_chain"] = fac["type"].isin(["WAREHOUSE", "DISTRICT_HOSPITAL", "CHC"]).astype(int)
    med = pd.DataFrame(
        MEDICINES,
        columns=[
            "code",
            "name",
            "category",
            "unit_cost",
            "ven",
            "shelf_life_days",
            "base_daily",
            "pack_size",
            "cold_chain",
        ],
    )
    med.insert(0, "id", range(1, len(med) + 1))
    sup = pd.DataFrame(SUPPLIERS, columns=["id", "name", "lead_mean", "lead_sd", "is_emergency", "price_mult"])

    fid = dict(zip(fac.code, fac.id, strict=True))
    mid = dict(zip(med.code, med.id, strict=True))

    # ---- routes (road distance ~ 1.3 x straight line) ----
    routes = []
    for _, a in fac.iterrows():
        for _, b in fac.iterrows():
            if a.id == b.id:
                continue
            km = round(_haversine_km(a.lat, a.lon, b.lat, b.lon) * 1.3, 1)
            routes.append(
                dict(
                    from_id=a.id,
                    to_id=b.id,
                    distance_km=km,
                    travel_hours=round(km / 35.0 + 0.5, 2),
                    cost_per_unit=0.15,
                    fixed_cost=round(400 + 14 * km, 0),
                    cold_chain=int(a.has_cold_chain and b.has_cold_chain),
                )
            )
    routes = pd.DataFrame(routes)

    # ---- consumption history ----
    days = [AS_OF - timedelta(days=HISTORY_DAYS - i) for i in range(HISTORY_DAYS)]  # ends yesterday
    dow_factor = np.array([1.15, 1.08, 1.02, 1.0, 1.05, 0.95, 0.6])  # Mon..Sun
    rows = []
    for _, f in fac.iterrows():
        if f.demand_mult == 0:
            continue
        for _, m in med.iterrows():
            mu0 = m.base_daily * f.demand_mult * rng.uniform(0.8, 1.2)
            trend = rng.uniform(-0.0008, 0.0012)
            k = 8.0
            for t, d in enumerate(days):
                mu = mu0 * dow_factor[d.weekday()] * (1 + trend * t)
                # seasonal respiratory bump for antibiotics / salbutamol in last 60 days
                if m.category in ("Antibiotic", "Respiratory") and t > HISTORY_DAYS - 60:
                    mu *= 1.1
                # planted spike: PHC-3 amoxicillin last 6 days
                if f.code == "PHC-3" and m.code == "AMX500" and t >= HISTORY_DAYS - 6:
                    mu *= 1.8
                p = k / (k + mu)
                q = int(rng.negative_binomial(k, p)) if mu > 0 else 0
                stocked_out = 0
                # planted censored demand: PHC-2 paracetamol stockout 62..56 days ago
                if f.code == "PHC-2" and m.code == "PCM500" and HISTORY_DAYS - 62 <= t < HISTORY_DAYS - 56:
                    q, stocked_out = 0, 1
                rows.append((f.id, m.id, d, q, stocked_out, mu))
    # true_mean is the generator's hidden demand rate. It is used ONLY to measure the irreducible noise floor
    # in the forecast evaluation, never by the forecasting or risk engines.
    cons = pd.DataFrame(rows, columns=["facility_id", "medicine_id", "date", "qty", "stocked_out", "true_mean"])

    # ---- batches ----
    recent_mean = cons[cons.date >= AS_OF - timedelta(days=28)].groupby(["facility_id", "medicine_id"]).qty.mean()
    batches = []
    bid = 1

    def add_batch(f_id, m_id, qty, expiry_days, received_days_ago=30):
        nonlocal bid
        mrow = med[med.id == m_id].iloc[0]
        batches.append(
            dict(
                id=bid,
                facility_id=f_id,
                medicine_id=m_id,
                batch_no=f"{mrow.code}-{24000 + bid}",
                quantity=int(max(qty, 0)),
                received_date=AS_OF - timedelta(days=received_days_ago),
                expiry_date=AS_OF + timedelta(days=int(expiry_days)),
                unit_cost=float(mrow.unit_cost),
            )
        )
        bid += 1

    for _, f in fac.iterrows():
        for _, m in med.iterrows():
            key = (f.id, m.id)
            if f.code == "WH-1":
                district = recent_mean.xs(m.id, level="medicine_id").sum()
                if m.code == "AMX500":
                    continue  # warehouse is out of amoxicillin, awaiting the delayed delivery
                cover = rng.uniform(20, 40)
                add_batch(f.id, m.id, district * cover * 0.6, rng.integers(200, 600))
                add_batch(f.id, m.id, district * cover * 0.4, rng.integers(300, 700))
                continue
            mu = recent_mean.get(key, 0)
            cover = rng.uniform(14, 55)
            if m.code == "AMX500" and f.code in ("DH-1", "CHC-1"):
                cover = rng.uniform(15, 18)  # demo: only CHC-2 has releasable amoxicillin
            total = mu * cover
            if m.pack_size == 1 or total < 30:
                add_batch(f.id, m.id, math.ceil(total) + 2, rng.integers(120, 500))
            else:
                share = rng.uniform(0.35, 0.65)
                add_batch(f.id, m.id, total * share, rng.integers(60, 400))
                add_batch(f.id, m.id, total * (1 - share), rng.integers(250, 650))

    def clear(f_code: str, m_code: str) -> None:
        """Remove the generated batches of one facility x medicine before planting a demo case."""
        batches[:] = [b for b in batches if (b["facility_id"], b["medicine_id"]) != (fid[f_code], mid[m_code])]

    # planted case 1: PHC-3 amoxicillin ~4 days at spiked demand
    clear("PHC-3", "AMX500")
    add_batch(fid["PHC-3"], mid["AMX500"], 140, 210)
    # planted case 2: CHC-2 amoxicillin batch expiring in 12 days that it cannot fully use
    clear("CHC-2", "AMX500")
    add_batch(fid["CHC-2"], mid["AMX500"], 520, 12, received_days_ago=700)
    add_batch(fid["CHC-2"], mid["AMX500"], 130, 420)
    # planted case 4: PHC-5 low on ORS (~6 days)
    clear("PHC-5", "ORS")
    add_batch(fid["PHC-5"], mid["ORS"], recent_mean.get((fid["PHC-5"], mid["ORS"]), 16) * 6, 300)
    # planted case 6: PHC-2 has ~3 days of insulin; PHC routes are not cold-chain capable, so no transfer
    # is possible and the procurement engine must raise an emergency order
    clear("PHC-2", "INSR")
    add_batch(fid["PHC-2"], mid["INSR"], 1, 200)
    # a second near-expiry case: DH oxytocin batch expiring in 20 days
    add_batch(fid["DH-1"], mid["OXY10"], 160, 20, received_days_ago=500)

    batches = pd.DataFrame(batches).sort_values(["facility_id", "medicine_id", "expiry_date"]).reset_index(drop=True)

    # ---- open procurement orders ----
    orders = []
    oid = 1
    for _, f in fac.iterrows():
        for _, m in med.iterrows():
            if f.code == "PHC-2" and m.code == "INSR":
                continue
            if rng.random() < 0.25 or (f.code in ("PHC-3", "WH-1") and m.code == "AMX500"):
                sup_id = 1 if m.id % 2 == 1 else 2
                mu = recent_mean.get((f.id, m.id), 20)
                qty = int(math.ceil(max(mu, 1) * 21 / m.pack_size) * m.pack_size)
                if f.code == "WH-1":
                    qty = int(
                        math.ceil(recent_mean.xs(m.id, level="medicine_id").sum() * 21 / m.pack_size) * m.pack_size
                    )
                expected = int(rng.integers(3, 12))
                delay = 0
                if m.code == "AMX500" and f.code in ("PHC-3", "WH-1"):
                    sup_id, expected, delay = 1, 3, 10
                orders.append(
                    dict(
                        id=oid,
                        supplier_id=sup_id,
                        facility_id=f.id,
                        medicine_id=m.id,
                        quantity=qty,
                        order_date=AS_OF - timedelta(days=4),
                        expected_day=expected,
                        delay_days=delay,
                        status="DELAYED" if delay else "ORDERED",
                    )
                )
                oid += 1
    orders = pd.DataFrame(orders)

    events = [
        dict(
            type="SUPPLIER_DELAY",
            supplier="MedLife Distributors",
            medicine="Amoxicillin 500 mg capsule",
            detail="Deliveries delayed 10 days (planted demo case)",
        ),
        dict(
            type="DEMAND_SURGE",
            facility="PHC Moti Nagar",
            medicine="Amoxicillin 500 mg capsule",
            detail="Respiratory cases: demand ~1.8x for the last 6 days (planted demo case)",
        ),
    ]
    return Dataset(AS_OF, fac, med, sup, batches, cons, orders, routes, events)
