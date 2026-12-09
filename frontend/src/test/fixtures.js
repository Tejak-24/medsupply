import { vi } from 'vitest'

const envelope = (data, context = { role: 'district', label: 'District supply officer' }) => ({
  run_id: 1,
  scenario: 'Baseline',
  generated_at: '2026-12-08T10:00:00',
  as_of: '2026-12-08',
  context,
  data,
})

export const facilities = [
  {
    id: 1,
    code: 'WH-1',
    name: 'Navgarh District Warehouse',
    type: 'WAREHOUSE',
    lat: 22.72,
    lon: 77.54,
    max_p7: 0,
    at_risk: 0,
    donor_units: 0,
  },
  {
    id: 4,
    code: 'CHC-2',
    name: 'CHC Kheda',
    type: 'CHC',
    lat: 22.56,
    lon: 77.66,
    max_p7: 0,
    at_risk: 0,
    donor_units: 274,
  },
  {
    id: 7,
    code: 'PHC-3',
    name: 'PHC Moti Nagar',
    type: 'PHC',
    lat: 22.61,
    lon: 77.76,
    max_p7: 1,
    at_risk: 1,
    donor_units: 0,
  },
]

export const transferRec = {
  id: 'T-AMX500-CHC-2-PHC-3',
  type: 'TRANSFER',
  priority: 1,
  status: 'PENDING',
  title: 'Transfer 274 units of Amoxicillin 500 mg capsule from CHC Kheda to PHC Moti Nagar',
  facility_ids: [4, 7],
  what: 'Amoxicillin at PHC Moti Nagar has a 100% chance of stocking out within 7 days.',
  why: ['Usable stock covers 4.0 days', 'Next delivery delayed 10 days'],
  affected: ['PHC Moti Nagar (shortage risk)', 'CHC Kheda (donor)'],
  action: 'Transfer 274 units from CHC Kheda to PHC Moti Nagar.',
  if_no_action: 'Expected stockout on 2026-12-11.',
  constraints: 'donor keeps its 14-day reserve of 376 units',
  engine: 'Rule-based explanation generated from computed values (no LLM)',
  your_action: 'Approve the transfer and notify both facilities.',
  impact: {
    recipient_p7: [1, 0],
    recipient_p30: [1, 0.08],
    donor_p14: [0, 0],
    waste_avoided_units: 237,
    waste_avoided_value: 498,
    transfer_cost: 654,
  },
  payload: { from_id: 4, to_id: 7, quantity: 274 },
}

export const riskRow = {
  facility_id: 7,
  facility: 'PHC Moti Nagar',
  medicine_id: 1,
  medicine: 'Amoxicillin 500 mg capsule',
  p_stockout_7: 1,
  p_stockout_14: 1,
  p_stockout_30: 1,
  days_of_stock: 4,
  expected_stockout_date: '2026-12-11',
  stock_p10: Array(30).fill(0),
  stock_p50: Array.from({ length: 30 }, (_, i) => Math.max(0, 140 - 35 * i)),
  stock_p90: Array(30).fill(0),
  mean_daily_demand: 35,
  confidence: 'high',
  backtest_wape: 0.31,
  forecast: Array(30).fill(35),
  drivers: [{ text: 'Usable stock covers 4.0 days at current demand' }],
}

export const accuracy = {
  champion_wape: 0.323,
  noise_floor_wape: 0.307,
  gap_to_floor: 0.054,
  interval_coverage: 0.824,
  stockout_calibration: {
    cases: 1920,
    brier: 0.0976,
    no_skill_brier: 0.2404,
    brier_skill_score: 0.594,
    bins: [
      { range: '0%-10%', cases: 317, predicted: 0.021, observed: 0.044 },
      { range: '90%-100%', cases: 695, predicted: 0.99, observed: 0.983 },
    ],
  },
}

const policy = (policy, days, extra = {}) => ({
  policy,
  expected_stockout_days: days,
  expected_unmet_units: days * 10,
  series_at_risk: 1,
  facilities_at_risk: 1,
  projected_waste_units: 328,
  projected_waste_value: 1590,
  cost: 0,
  transfers: 0,
  emergency_orders: 0,
  stockout_days_prevented: 38 - days,
  ...extra,
})

export const simulation = {
  scenario: 'ORS outbreak',
  note: 'Simulated estimates over the 14-day crisis window.',
  policies: [
    policy('Do nothing', 38),
    policy('Redistribute', 5.5, { cost: 4114, transfers: 3, projected_waste_units: 91 }),
    policy('Emergency procurement', 1.8, { cost: 6960, emergency_orders: 5 }),
    policy('Combined (recommended)', 1.8, { cost: 6514, transfers: 3, emergency_orders: 1 }),
  ],
  top_risks: [
    { facility: 'PHC Moti Nagar', medicine: 'Amoxicillin 500 mg capsule', days_of_stock: 4, p_stockout_7: 1 },
  ],
  transfers: [],
}

export const routes = {
  '/api/meta': () =>
    envelope({ facilities, medicines: [{ code: 'AMX500', category: 'Antibiotic' }], suppliers: [], events: [] }),
  '/api/briefing': (url) =>
    envelope({
      role: url.includes('facility=') ? 'In-charge, CHC Kheda' : 'District supply officer',
      headline: '1 medicine(s) at the district are likely to run out within 7 days.',
      actions: [
        {
          rec_id: transferRec.id,
          type: 'TRANSFER',
          priority: 1,
          text: 'Approve the transfer.',
          title: transferRec.title,
        },
      ],
      stats: {
        critical: 1,
        watch: 0,
        pending_decisions: 1,
        urgent_orders: 0,
        routine_orders: 2,
        projected_waste_value: 1590,
      },
      watch_list: [],
    }),
  '/api/overview': () =>
    envelope({
      kpis: {
        medicines_tracked: 12,
        facilities: 9,
        at_risk_7d: 1,
        at_risk_14d: 1,
        expiring_30d_batches: 2,
        expiring_30d_units: 680,
        projected_waste_value: 1590,
        suggested_transfers: 1,
        urgent_orders: 0,
        pending_recommendations: 1,
      },
      top_risks: [riskRow],
      facilities,
      routes_proposed: [{ from_id: 4, to_id: 7, quantity: 274, medicine_id: 1 }],
      recommendations: [transferRec],
    }),
  '/api/recommendations': () => envelope({ rows: [transferRec] }),
  '/api/audit': () => envelope({ rows: [] }),
}

/** Replace window.fetch with a router over the fixtures above; records every requested URL. */
export function mockFetch(extra = {}) {
  const table = { ...routes, ...extra }
  const calls = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options = {}) => {
    calls.push({ url, options })
    const path = Object.keys(table)
      .sort((a, b) => b.length - a.length)
      .find((p) => url.startsWith(p))
    if (!path) return { ok: false, status: 404, statusText: 'Not found', json: async () => ({ detail: 'not found' }) }
    const body = table[path](url, options)
    const status = body?.__status || 200
    return { ok: status < 400, status, statusText: 'x', json: async () => body }
  })
  return calls
}
