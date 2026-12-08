import { useState } from 'react'
import { Activity, Clock, FlaskConical, Search } from 'lucide-react'
import { Area, Bar, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { inr, num, pct, useApi } from '../api'
import { Badge, Card, DataState, Provenance, RiskPill } from '../components/ui'

export default function Risk({ refreshKey }) {
  const [horizon, setHorizon] = useState(7)
  const [q, setQ] = useState('')
  const [sel, setSel] = useState(null)
  const risk = useApi(`/api/risk?horizon=${horizon}`, [refreshKey])
  const exp = useApi('/api/expiry', [refreshKey])
  const ev = useApi('/api/forecast-evaluation')
  const rows = (risk.data?.rows || []).filter((r) => `${r.facility} ${r.medicine}`.toLowerCase().includes(q.toLowerCase()))
  return (
    <>
      <div className="page-head">
        <div><h1>Stockout risk & expiry</h1><p className="muted">Monte Carlo over 1,000 demand paths per facility × medicine, FEFO batch consumption, supplier lead-time noise.</p></div>
        <Provenance meta={risk.meta} />
      </div>
      <div className="grid-2-1">
        <Card title="Stockout probability by facility × medicine" icon={Activity}
          action={<div className="seg">{[7, 14, 30].map((h) => <button key={h} className={h === horizon ? 'on' : ''} onClick={() => setHorizon(h)}>{h} days</button>)}</div>}>
          <div className="search"><Search size={14} /><input placeholder="Filter facility or medicine" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <DataState loading={risk.loading} error={risk.error} reload={risk.reload} empty={!rows.length}>
            <div className="scroll">
              <table className="tbl clickable">
                <thead><tr><th>Facility</th><th>Medicine</th><th>Usable</th><th>Demand/day</th><th>Days</th><th>P(≤{horizon}d)</th><th>Confidence</th><th>Flags</th></tr></thead>
                <tbody>
                  {rows.slice(0, 60).map((r) => (
                    <tr key={`${r.facility_id}-${r.medicine_id}`} onClick={() => setSel(r)} className={sel && sel.facility_id === r.facility_id && sel.medicine_id === r.medicine_id ? 'sel' : ''}>
                      <td>{r.facility}</td><td>{r.medicine}</td><td>{num(r.usable_stock)}</td><td>{num(r.mean_daily_demand, 1)}</td>
                      <td>{num(r.days_of_stock, 1)}</td><td><RiskPill p={r[`p_stockout_${horizon}`]} /></td>
                      <td><Badge tone={r.confidence === 'HIGH' ? 'ok' : r.confidence === 'MEDIUM' ? 'info' : 'muted'}>{r.confidence}</Badge></td>
                      <td>{r.anomaly && <Badge tone="critical">Spike</Badge>} {r.projected_waste_units > 0 && <Badge tone="warning">Expiry</Badge>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </DataState>
        </Card>
        <Detail row={sel || rows[0]} />
      </div>
      <div className="grid-2-1">
        <Card title="Batches at risk of expiring unused (FEFO projection)" icon={Clock}
          action={exp.data && <span className="muted small">Total projected waste {num(exp.data.total_waste_units)} units · {inr(exp.data.total_waste_value)}</span>}>
          <DataState loading={exp.loading} error={exp.error} reload={exp.reload} empty={!exp.data?.rows?.length}>
            <div className="scroll short">
              <table className="tbl">
                <thead><tr><th>Facility</th><th>Medicine</th><th>Batch</th><th>Qty</th><th>Expires</th><th>Will be used</th><th>Projected waste</th></tr></thead>
                <tbody>
                  {exp.data?.rows.map((b) => (
                    <tr key={b.batch_id} className={b.projected_waste > 0 ? 'warn-row' : ''}>
                      <td>{b.facility}</td><td>{b.medicine}</td><td>{b.batch_no}</td><td>{num(b.quantity)}</td>
                      <td>{b.expiry_date} ({b.days_to_expiry}d)</td><td>{num(b.projected_use)}</td>
                      <td>{b.projected_waste > 0 ? <b className="warn">{num(b.projected_waste)} · {inr(b.waste_value)}</b> : '–'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </DataState>
        </Card>
        <Card title="Forecast method evaluation (backtest)" icon={FlaskConical}>
          <DataState loading={ev.loading} error={ev.error} reload={ev.reload}>
            {ev.data && (
              <>
                <table className="tbl">
                  <thead><tr><th>Method</th><th>MAE</th><th>WAPE</th><th>MASE</th></tr></thead>
                  <tbody>
                    {ev.data.methods.map((m) => (
                      <tr key={m.method} className={m.method === ev.data.champion ? 'sel' : ''}>
                        <td>{m.method}{m.method === ev.data.champion && ' ★'}</td><td>{m.mae}</td><td>{pct(m.wape)}</td><td>{m.mase}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {ev.data.accuracy && <Accuracy a={ev.data.accuracy} />}
                <p className="muted small">Rolling origin: {ev.data.origins} weekly cut-offs × {ev.data.horizon_days}-day horizon over {ev.data.series} series. ★ = champion used by the pipeline. {ev.data.note}</p>
              </>
            )}
          </DataState>
        </Card>
      </div>
    </>
  )
}

function Accuracy({ a }) {
  const cal = a.stockout_calibration
  return (
    <div className="acc">
      <div className="acc-stats">
        <div><span>Gap to noise floor</span><b>{pct(a.gap_to_floor)}</b><small>WAPE {pct(a.champion_wape)} vs best possible {pct(a.noise_floor_wape)}</small></div>
        <div><span>80% interval coverage</span><b>{pct(a.interval_coverage)}</b><small>nominal 80%</small></div>
        <div><span>Stockout P skill</span><b>{pct(cal.brier_skill_score)}</b><small>Brier {cal.brier} vs {cal.no_skill_brier} no-skill</small></div>
      </div>
      <h5>Are stockout probabilities calibrated? ({cal.cases} held-out cases)</h5>
      <ResponsiveContainer width="100%" height={150}>
        <ComposedChart data={cal.bins.map((b) => ({ r: b.range, Predicted: Math.round(b.predicted * 100), Observed: Math.round(b.observed * 100) }))} margin={{ top: 5, right: 5, left: -25, bottom: 0 }}>
          <CartesianGrid stroke="#1e2b4d" vertical={false} />
          <XAxis dataKey="r" tick={{ fill: '#8aa0c8', fontSize: 10 }} />
          <YAxis tick={{ fill: '#8aa0c8', fontSize: 10 }} unit="%" />
          <Tooltip contentStyle={{ background: '#0f1b38', border: '1px solid #22325c' }} />
          <Bar dataKey="Predicted" fill="#a78bfa" radius={[3, 3, 0, 0]} />
          <Bar dataKey="Observed" fill="#22d3a6" radius={[3, 3, 0, 0]} />
        </ComposedChart>
      </ResponsiveContainer>
      <p className="muted small">Noise floor = error of the generator's hidden true demand rate, the best any forecast could do on this data. Calibration: for each series and cut-off, stock set to 2-10 days of cover; predicted P(7-day demand &gt; stock) vs what happened in the held-out week.</p>
    </div>
  )
}

function Detail({ row }) {
  const s = useApi(row ? `/api/series/${row.facility_id}/${row.medicine_id}` : '/api/health', [row?.facility_id, row?.medicine_id])
  if (!row) return <Card title="Details"><div className="state">Select a row.</div></Card>
  const hist = (s.data?.history || []).slice(-30).map((h) => ({ day: h.date.slice(5), demand: h.stocked_out ? null : h.qty }))
  const fut = row.forecast?.slice(0, 14).map((v, i) => ({ day: `+${i}`, forecast: v, p50: row.stock_p50?.[i] })) || []
  return (
    <Card title={`${row.medicine} · ${row.facility}`}>
      <div className="probs">
        <div><span>≤ 7 days</span><RiskPill p={row.p_stockout_7} /></div>
        <div><span>≤ 14 days</span><RiskPill p={row.p_stockout_14} /></div>
        <div><span>≤ 30 days</span><RiskPill p={row.p_stockout_30} /></div>
      </div>
      <p className="small">Expected stockout: <b>{row.expected_stockout_date || 'none within 30 days'}</b> · confidence <b>{row.confidence}</b>{row.backtest_wape != null && ` (backtest WAPE ${pct(row.backtest_wape)})`}</p>
      <h5>Why (computed drivers)</h5>
      <ul className="drivers">{row.drivers?.length ? row.drivers.map((d, i) => <li key={i}>{d.text}</li>) : <li>No risk drivers detected.</li>}</ul>
      <h5>Last 30 days of demand → 14-day forecast</h5>
      <ResponsiveContainer width="100%" height={150}>
        <ComposedChart data={[...hist, ...fut]} margin={{ top: 5, right: 5, left: -25, bottom: 0 }}>
          <CartesianGrid stroke="#1e2b4d" vertical={false} />
          <XAxis dataKey="day" tick={{ fill: '#8aa0c8', fontSize: 10 }} interval={6} />
          <YAxis tick={{ fill: '#8aa0c8', fontSize: 10 }} />
          <Tooltip contentStyle={{ background: '#0f1b38', border: '1px solid #22325c' }} />
          <Area dataKey="demand" name="Demand" fill="#38bdf833" stroke="#38bdf8" />
          <Line dataKey="forecast" name="Forecast" stroke="#a78bfa" strokeDasharray="4 3" dot={false} />
        </ComposedChart>
      </ResponsiveContainer>
      <h5>Projected stock, next 30 days (median of 1,000 paths)</h5>
      <ResponsiveContainer width="100%" height={130}>
        <ComposedChart data={row.stock_p50?.map((v, i) => ({ d: i, p50: v })) || []} margin={{ top: 5, right: 5, left: -25, bottom: 0 }}>
          <CartesianGrid stroke="#1e2b4d" vertical={false} />
          <XAxis dataKey="d" tick={{ fill: '#8aa0c8', fontSize: 10 }} />
          <YAxis tick={{ fill: '#8aa0c8', fontSize: 10 }} />
          <Tooltip contentStyle={{ background: '#0f1b38', border: '1px solid #22325c' }} />
          <Line dataKey="p50" name="Median stock" stroke="#22d3a6" dot={false} strokeWidth={2} />
        </ComposedChart>
      </ResponsiveContainer>
    </Card>
  )
}
