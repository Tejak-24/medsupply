import { AlertTriangle, ArrowRightLeft, Clock, MapPin, Pill, Sparkles, TrendingDown } from 'lucide-react'
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { inr, num, pct, useApi } from '../api'
import FacilityMap from '../components/FacilityMap'
import { Card, DataState, Kpi, Provenance, RiskPill } from '../components/ui'

const LINE_COLORS = ['#ff5470', '#38bdf8', '#a78bfa']

export default function Overview({ go, refreshKey }) {
  const { loading, error, data, meta, reload } = useApi('/api/overview', [refreshKey])
  return (
    <DataState loading={loading} error={error} reload={reload}>
      {data && <OverviewBody data={data} meta={meta} go={go} />}
    </DataState>
  )
}

function OverviewBody({ data, meta, go }) {
  const k = data.kpis
  const chart = Array.from({ length: 15 }, (_, d) => {
    const row = { day: d === 0 ? 'Today' : `Day ${d}` }
    data.top_risks.forEach((r, i) => { row[`s${i}`] = r.stock_p50[d] })
    return row
  })
  return (
    <>
      <div className="hero">
        <div>
          <h1>The Last-Mile Healthcare Crisis</h1>
          <p>Predicting essential-medicine stockouts across {k.facilities} facilities before they happen, and recommending the cheapest safe fix.</p>
        </div>
        <Provenance meta={meta} />
      </div>
      <div className="kpis">
        <Kpi icon={Pill} label="Medicines tracked" value={k.medicines_tracked} sub={`${k.facilities} facilities`} />
        <Kpi icon={AlertTriangle} tone="critical" label="At risk of stockout (≤ 7 days)" value={k.at_risk_7d} sub={`${k.at_risk_14d} within 14 days`} />
        <Kpi icon={Clock} tone="warning" label="Batches expiring (≤ 30 days)" value={k.expiring_30d_batches} sub={`${num(k.expiring_30d_units)} units · ${inr(k.projected_waste_value)} projected waste`} />
        <Kpi icon={ArrowRightLeft} tone="ok" label="Suggested transfers" value={k.suggested_transfers} sub={`${k.urgent_orders} urgent order(s)`} />
      </div>
      <div className="grid-3">
        <Card title="Projected stock: top at-risk items (median of 1,000 paths)" icon={TrendingDown}>
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={chart} margin={{ top: 10, right: 10, left: -10, bottom: 0 }}>
              <CartesianGrid stroke="#1e2b4d" vertical={false} />
              <XAxis dataKey="day" tick={{ fill: '#8aa0c8', fontSize: 11 }} interval={2} />
              <YAxis tick={{ fill: '#8aa0c8', fontSize: 11 }} />
              <Tooltip contentStyle={{ background: '#0f1b38', border: '1px solid #22325c' }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <ReferenceLine y={0} stroke="#ff5470" strokeDasharray="4 4" />
              {data.top_risks.map((r, i) => (
                <Line key={i} type="monotone" dataKey={`s${i}`} name={`${r.medicine.split(' ')[0]} · ${r.facility}`}
                  stroke={LINE_COLORS[i]} strokeWidth={2} dot={false} />
              ))}
            </LineChart>
          </ResponsiveContainer>
          <div className="chips">
            {data.top_risks.map((r, i) => (
              <span key={i} className="chip" style={{ borderColor: LINE_COLORS[i] }}>
                {r.expected_stockout_date ? `Stockout ~${r.expected_stockout_date}` : 'No stockout expected'} · P7 {pct(r.p_stockout_7)}
              </span>
            ))}
          </div>
        </Card>
        <Card title="Facility network" icon={MapPin} action={<button className="btn ghost" onClick={() => go('redistribution')}>Transfers</button>}>
          <FacilityMap facilities={data.facilities} routes={data.routes_proposed} />
          <div className="legend"><span className="dot critical" /> P(stockout ≤7d) ≥ 50% <span className="dot warning" /> ≥ 20% <span className="dot ok" /> lower · arrows = proposed transfers</div>
        </Card>
        <Card title="Recommendations" icon={Sparkles} action={<button className="btn ghost" onClick={() => go('decisions')}>All</button>}>
          <DataState empty={!data.recommendations.length} emptyText="No pending recommendations.">
            <div className="mini-recs">
              {data.recommendations.map((r) => (
                <div key={r.id} className={`mini-rec mini-${r.type.toLowerCase()}`}>
                  <div>
                    <b>{r.title}</b>
                    <p>{r.what}</p>
                  </div>
                  <button className="btn" onClick={() => go(r.type === 'TRANSFER' ? 'redistribution' : r.type === 'EMERGENCY_PROCURE' ? 'procurement' : 'risk')}>
                    {r.type === 'TRANSFER' ? 'View plan' : r.type === 'EMERGENCY_PROCURE' ? 'Review' : 'Inspect'}
                  </button>
                </div>
              ))}
            </div>
          </DataState>
        </Card>
      </div>
      <Card title="Highest stockout risks right now">
        <table className="tbl">
          <thead><tr><th>Facility</th><th>Medicine</th><th>Days of stock</th><th>P(≤7d)</th><th>P(≤14d)</th><th>Expected stockout</th></tr></thead>
          <tbody>
            {data.top_risks.map((r, i) => (
              <tr key={i}><td>{r.facility}</td><td>{r.medicine}</td><td>{num(r.days_of_stock, 1)}</td>
                <td><RiskPill p={r.p_stockout_7} /></td><td><RiskPill p={r.p_stockout_14} /></td><td>{r.expected_stockout_date || '> 30 days'}</td></tr>
            ))}
          </tbody>
        </table>
      </Card>
    </>
  )
}
