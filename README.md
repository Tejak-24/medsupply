# MedSupply — Predict. Plan. Prevent.

**The Last-Mile Healthcare Crisis: Preventing Essential Medicine Stockouts Before They Happen**

MedSupply is an AI-powered medicine supply intelligence platform for a network of healthcare facilities. It forecasts demand, computes the **probability** that each medicine runs out at each facility, finds stock that will expire unused, and solves an optimization problem that moves that stock to where it is needed, without pushing any donor below its safety reserve. What transfers cannot cover becomes a procurement plan. Every recommendation explains what is happening, why, who is affected, what to do, what happens otherwise, and the expected impact. A crisis simulator reruns the whole pipeline under outbreaks, supplier delays, stock loss or facility closures and compares four response policies.

> Decision-support prototype running on **simulated data**. Not clinically validated and not deployed in any real facility. All impact figures are simulated estimates.

![Overview](docs/overview.jpg)

## Core features → where they live

| Official feature | Method | Code | API | UI page |
| --- | --- | --- | --- | --- |
| **1. Predictive Stockout Intelligence** | Backtested demand forecast (champion of seasonal naive / 28-day moving average / EWMA), spike detection (robust z-score, 7-vs-28-day ratio), **Monte Carlo** of 1,000 negative-binomial demand paths per facility × medicine with FEFO batch consumption and supplier lead-time noise → P(stockout) at 7/14/30 days, expected stockout date, days of stock, confidence, ranked drivers | `backend/app/engines/forecast.py`, `montecarlo.py`, `pipeline.py` | `GET /api/risk?horizon=7\|14\|30`, `GET /api/series/{f}/{m}`, `GET /api/forecast-evaluation` | Risk & Expiry, Overview |
| **2. Medicine Expiry Intelligence** | Batch-level First-Expiry-First-Out projection against forecast demand → units and ₹ projected to expire unused; batches feed the optimizer with a rescue bonus | `backend/app/engines/expiry.py` | `GET /api/expiry` | Risk & Expiry |
| **3. Smart Resource Redistribution** | **Mixed-integer program** per medicine (SciPy `milp` / HiGHS): donor 14-day reserve, batch limits, use-before-expiry, cold chain, transport cost, fixed trip cost, minimum transfer size; reports binding constraints and before/after risk | `backend/app/engines/optimizer.py` | `GET /api/redistribution` | Redistribution |
| **4. Intelligent Procurement Planning** | Runs on the need left **after** redistribution. Reorder point `μL + z√(Lσ² + μ²σ_L²)`, order-up-to level, VEN-based service levels, pack-size rounding, shelf-life overstock cap, emergency supplier when P(stockout before delivery) > 0.5 | `backend/app/engines/procurement.py` | `GET /api/procurement` | Procurement |
| **5. AI Decision Intelligence** | Rule-based explanation engine filled only with computed values (6 questions per recommendation), approve/reject workflow that applies the action and reruns the pipeline, full audit trail | `backend/app/engines/explain.py`, `backend/app/state.py` | `GET /api/recommendations`, `POST /api/recommendations/{id}/decision`, `GET /api/audit` | Decisions & Audit, Redistribution, Procurement |
| **What-if Crisis Simulator** | Scenario transforms on an in-memory copy → full pipeline rerun → 4 policies scored on the *same* demand paths (common random numbers) | `backend/app/engines/simulator.py` | `GET /api/scenarios/presets`, `POST /api/simulate` | Crisis Simulator |

The explanation engine is **not** a language model and is labelled as such in the UI.

## The brief's example, handled end to end

The brief describes Facility A running out of Medicine X in four days while Facility B has surplus, some of which may expire. The synthetic dataset plants exactly this case, and the following numbers are produced by running the code (seed 42):

1. **Prediction.** PHC Moti Nagar has 140 usable Amoxicillin capsules. Demand jumped to ~1.5× its 4-week average, so the forecast switches to the post-spike level (34.6/day): **4.0 days of stock, P(stockout ≤ 7 days) = 100%, expected stockout 2026-12-11.** Its next delivery (600 units, MedLife Distributors) is delayed 10 days.
2. **Expiry.** CHC Kheda holds batch AMX500-24194 (520 units) expiring in 12 days. FEFO projection: 283 will be used, **237 units (₹498) will expire unused.**
3. **Redistribution.** The optimizer moves **274 units of that expiring batch** from CHC Kheda to PHC Moti Nagar. It stops at 274 because **the donor reserve constraint is binding** (CHC Kheda keeps 376 units, its 14-day p90 cover). It then adds **116 units from PHC Sonpur**. Result: PHC Moti Nagar P(stockout ≤ 7 days) **100% → 0%**, and 237 units are rescued from expiry.
4. **Procurement.** PHC Sonpur, the second donor, gets a routine reorder because outgoing transfers are counted in its inventory position. Separately, PHC Kalpi has ~2 days of insulin. Insulin cannot travel on a non-cold-chain route, so no transfer is feasible and the engine raises an **urgent emergency order of 14 vials (₹3,360 incl. ₹1,120 premium).**
5. **Decision.** Approving a recommendation applies it to the simulated inventory, reruns the pipeline, and writes DETECTED → GENERATED → APPROVED → OUTCOME to the audit trail.

## Architecture

```mermaid
flowchart LR
  UI["React + Recharts frontend<br/>6 pages"] -- REST/JSON --> API["FastAPI<br/>app/main.py"]
  API --> ST["AppState<br/>dataset, decisions, audit"]
  ST --> P["pipeline.run()"]
  subgraph Engines
    F["forecast.py<br/>backtest + champion"] --> MC["montecarlo.py<br/>1,000 paths, FEFO"]
    MC --> E["expiry.py<br/>FEFO waste"]
    E --> O["optimizer.py<br/>MILP (HiGHS)"]
    O --> PR["procurement.py<br/>ROP, order-up-to"]
    PR --> X["explain.py<br/>6-question rules"]
  end
  P --> F
  SIM["simulator.py<br/>scenario overlay, 4 policies"] --> P
  API --> SIM
  GEN["data/generator.py<br/>seeded synthetic network"] --> ST
```

Design rules: stock is derived only from batches (no separate stock counter that can drift); scenarios never modify base data; every API response carries `run_id`, `scenario` and `generated_at`; engines are pure functions over pandas DataFrames.

## Run it

Requirements: Python 3.10+ and Node 18+.

**Backend** (terminal 1)

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**Frontend** (terminal 2)

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The data is generated in memory at startup (seed 42, about 4 seconds), so no database setup is needed. API docs: http://localhost:8000/docs.

**Tests**

```bash
cd backend
python -m pytest -q
```

11 tests cover forecast accuracy against the noise floor, interval coverage and probability calibration, determinism, no negative inventory, detection of the planted stockout, monotonic probabilities, donor reserve and expiry constraints on transfers, the cold-chain block, FEFO consistency, common random numbers, the approve → rerun → audit flow, and simulator policy ordering.

## Synthetic data (all assumptions explicit)

- **Network:** fictional Navgarh district with 1 warehouse, 1 district hospital, 2 CHCs and 5 PHCs, plus lat/lon coordinates. Road distance is 1.3× straight-line distance, travel speed is 35 km/h, and trip cost is ₹400 + ₹14/km plus ₹0.15 per unit. Only routes between cold-chain facilities (warehouse, hospital, CHCs) carry cold-chain medicines.
- **Medicines:** 12 essential medicines across 9 categories, each with a unit cost in ₹, a VEN class, shelf life and pack size.
- **Demand:** 180 days of daily consumption per facility × medicine. Draws are negative binomial (shape 8), scaled by facility size, with a weekday profile, a small random trend, and a 10% seasonal bump for antibiotics and respiratory medicines.
- **Stock:** 1–2 batches per facility × medicine, covering 14–55 days of demand, with staggered expiry dates.
- **Orders:** about 25% of items have an open order from one of two suppliers (lead time 7±2 and 9±2.5 days). An emergency supplier is available with a 2-day lead time at 1.5× the price.
- **Warehouse:** for expiry projection, it is assumed to issue ~50% of district consumption per day.
- **Planted demonstration cases:**
  - imminent stockout plus demand spike (PHC Moti Nagar, Amoxicillin)
  - surplus about to expire (CHC Kheda)
  - supplier delay (MedLife, +10 days)
  - ORS shortage (PHC Tirthpura)
  - cold-chain-blocked insulin shortage (PHC Kalpi)
  - near-expiry Oxytocin (district hospital)
  - a historical stockout recorded as censored demand (PHC Kalpi, Paracetamol)

## How the numbers are computed

- **Censored demand:** days marked as stocked-out are excluded from every demand estimate, because zero dispensing during a stockout is not zero demand.
- **Forecast evaluation:** rolling-origin backtest with 4 weekly cut-offs and a 7-day horizon over 96 series. Results on the seed-42 data:

  | Method | MAE | WAPE | MASE |
  | --- | --- | --- | --- |
  | Seasonal naive | 12.96 | 43.0% | 1.005 |
  | **28-day moving average (champion)** | **9.74** | **32.3%** | **0.755** |
  | EWMA (half-life 7 days) | 9.78 | 32.4% | 0.758 |

  On synthetic data, a model partly recovers structure that the generator created, so these scores show the pipeline works rather than proving real-world accuracy. When a demand spike is detected, the forecast level switches to the post-spike mean, and confidence is capped at MEDIUM.
- **Accuracy audit:** all checks below use held-out weeks only (`forecast.accuracy_audit`, shown on the Risk & Expiry page and enforced by tests). Results for seed 42:

  | Check | Result | What it means |
  | --- | --- | --- |
  | Gap to noise floor | **5.4%** (WAPE 32.3% vs 30.7%) | The generator's hidden true demand rate gives the lowest error any forecast could reach on this data. The champion is within 5.4% of it, so the remaining error is mostly irreducible day-to-day randomness. |
  | 80% prediction-interval coverage | **82.4%** of held-out days | The negative-binomial demand spread is calibrated, not over- or under-confident. |
  | Stockout-probability calibration | Brier **0.098** vs 0.240 no-skill (**59% skill**), 1,920 cases | Predicted vs observed stockout frequency per bin: 2% vs 4%, 19% vs 22%, 36% vs 37%, 62% vs 63%, 81% vs 79%, 99% vs 98%. When the engine says 80%, stockouts happen about 80% of the time. |

  The hidden true rate is used only for this evaluation, never by the forecasting or risk engines.
- **Stockout probability:** share of the 1,000 simulated paths in which demand goes unmet on or before day *d*. Expired batches are written off on their expiry day, stock is consumed FEFO, and arrivals land on a sampled day.
- **Confidence:** HIGH / MEDIUM / LOW, based on the series' backtest WAPE, the amount of uncensored history, and whether a level shift was detected.
- **Simulator:** each policy is scored over a 14-day crisis window on the same random demand paths. For example, in the preset *Diarrhoea outbreak: ORS and zinc +100% at 3 PHCs*, "do nothing" gives 38 expected stockout-days, and the combined policy gives 1.8, at ₹6,514, with 237 fewer units wasted.

## Screenshots

| | |
| --- | --- |
| ![Risk](docs/risk.jpg) | ![Redistribution](docs/redistribution.jpg) |
| ![Procurement](docs/procurement.jpg) | ![Simulator](docs/simulator.jpg) |

## Known limitations

- All data is synthetic. Forecast scores and impact estimates are not evidence of real-world performance.
- The forecast uses transparent statistical baselines. A gradient-boosted global model is planned future work and would need to beat these baselines in the same backtest.
- Routine replenishment beyond existing orders is not simulated inside the 30-day risk horizon. P(stockout ≤ 30 days) therefore means "if no new order is placed", which is why the simulator uses a 14-day crisis window.
- Transport cost and time are estimated from straight-line distance. Recipient consumption of transferred batches ignores the recipient's own older batches.
- State is held in memory and resets when the server restarts. Use "Reset demo" on the Decisions page to regenerate.
- A real deployment would need integration with existing stock systems, validation against real consumption records, and review by pharmacists and supply officers.
