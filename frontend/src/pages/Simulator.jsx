import { useEffect, useState } from 'react'
import { FlaskConical, Play, Zap } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, inr, num, useApi } from '../api'
import { Card, DataState, RiskPill } from '../components/ui'

const EMPTY = { demandMult: 1, demandFacility: '', demandCategory: '', delay: 0, lossFrac: 0, lossFacility: '', closure: '' }

export default function Simulator() {
  const presets = useApi('/api/scenarios/presets')
  const meta = useApi('/api/meta')
  const [preset, setPreset] = useState('')
  const [c, setC] = useState(EMPTY)
  const [res, setRes] = useState({ loading: false, error: null, data: null })
  const set = (k) => (e) => setC({ ...c, [k]: e.target.type === 'range' ? Number(e.target.value) : e.target.value })

  const custom = () => {
    const t = []
    if (c.demandMult !== 1) t.push({ type: 'demand', multiplier: c.demandMult, ...(c.demandFacility && { facility_codes: [c.demandFacility] }), ...(c.demandCategory && { categories: [c.demandCategory] }) })
    if (c.delay > 0) t.push({ type: 'supplier_delay', days: c.delay })
    if (c.lossFrac > 0) t.push({ type: 'stock_loss', fraction: c.lossFrac, ...(c.lossFacility && { facility_codes: [c.lossFacility] }) })
    if (c.closure) t.push({ type: 'closure', facility_code: c.closure })
    return t
  }
  const run = async (name, transforms) => {
    setRes({ loading: true, error: null, data: null })
    try {
      const j = await api('/api/simulate', { method: 'POST', body: { name, transforms } })
      setRes({ loading: false, error: null, data: j.data })
    } catch (e) { setRes({ loading: false, error: e.message, data: null }) }
  }
  useEffect(() => {
    if (presets.data && !res.data && !res.loading) {
      const p = presets.data.rows[0]; setPreset(p.id); run(p.name, p.transforms)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presets.data])

  const facs = meta.data?.facilities?.filter((f) => f.type !== 'WAREHOUSE') || []
  const cats = [...new Set(meta.data?.medicines?.map((m) => m.category) || [])]
  const pol = res.data?.policies || []
  const chart = pol.map((p) => ({ name: p.policy.replace(' (recommended)', ''), 'Stockout-days': p.expected_stockout_days, 'At-risk items': p.series_at_risk }))
  return (
    <>
      <div className="page-head">
        <div><h1>What-if crisis simulator</h1>
          <p className="muted">Each run re-executes the full pipeline on a modified copy of the data, then scores four policies on the same 1,000 demand paths per item over a 14-day crisis window.</p></div>
      </div>
      <div className="grid-1-2">
        <div>
          <Card title="Crisis presets" icon={Zap}>
            <DataState loading={presets.loading} error={presets.error} reload={presets.reload}>
              <div className="presets">
                {presets.data?.rows.map((p) => (
                  <button key={p.id} className={`preset ${preset === p.id ? 'on' : ''}`} disabled={res.loading}
                    onClick={() => { setPreset(p.id); run(p.name, p.transforms) }}>{p.name}</button>
                ))}
              </div>
            </DataState>
          </Card>
          <Card title="Build your own scenario" icon={FlaskConical}>
            <div className="form">
              <label>Demand multiplier <b>{c.demandMult.toFixed(1)}×</b><input type="range" min="0.5" max="3" step="0.1" value={c.demandMult} onChange={set('demandMult')} /></label>
              <div className="row2">
                <select value={c.demandFacility} onChange={set('demandFacility')}><option value="">All facilities</option>{facs.map((f) => <option key={f.code} value={f.code}>{f.code} · {f.name}</option>)}</select>
                <select value={c.demandCategory} onChange={set('demandCategory')}><option value="">All categories</option>{cats.map((x) => <option key={x}>{x}</option>)}</select>
              </div>
              <label>Supplier delay <b>{c.delay} days</b><input type="range" min="0" max="20" value={c.delay} onChange={set('delay')} /></label>
              <label>Inventory loss <b>{Math.round(c.lossFrac * 100)}%</b><input type="range" min="0" max="1" step="0.05" value={c.lossFrac} onChange={set('lossFrac')} /></label>
              <select value={c.lossFacility} onChange={set('lossFacility')}><option value="">Loss at all facilities</option>{facs.map((f) => <option key={f.code} value={f.code}>{f.code} · {f.name}</option>)}</select>
              <label>Temporary closure</label>
              <select value={c.closure} onChange={set('closure')}><option value="">No closure</option>{facs.map((f) => <option key={f.code} value={f.code}>{f.code} · {f.name}</option>)}</select>
              <div className="row2">
                <button className="btn ghost" onClick={() => setC(EMPTY)}>Reset</button>
                <button className="btn primary" disabled={res.loading || custom().length === 0} onClick={() => { setPreset(''); run('Custom scenario', custom()) }}><Play size={14} /> Run scenario</button>
              </div>
              {custom().length === 0 && <p className="muted small">Move a slider or pick an option to enable a custom run.</p>}
            </div>
          </Card>
        </div>
        <div>
          <DataState loading={res.loading} error={res.error} empty={!res.data} emptyText="Pick a preset or build a scenario.">
            {res.data && (
              <>
                <Card title={`Policy comparison · ${res.data.scenario}`}>
                  <div className="policies">
                    {pol.map((p) => (
                      <div key={p.policy} className={`policy ${p.policy.includes('recommended') ? 'best' : ''} ${p.policy === 'Do nothing' ? 'bad' : ''}`}>
                        <h4>{p.policy}</h4>
                        <div className="big">{num(p.expected_stockout_days, 1)}<span> stockout-days</span></div>
                        <ul>
                          <li>Unmet demand <b>{num(p.expected_unmet_units)}</b> units</li>
                          <li>Items at risk <b>{p.series_at_risk}</b> at <b>{p.facilities_at_risk}</b> facilities</li>
                          <li>Projected waste <b>{num(p.projected_waste_units)}</b> units · {inr(p.projected_waste_value)}</li>
                          <li>Cost <b>{inr(p.cost)}</b> ({p.transfers} transfers, {p.emergency_orders} emergency orders)</li>
                          {p.policy !== 'Do nothing' && <li className="good">Prevents <b>{num(p.stockout_days_prevented, 1)}</b> stockout-days</li>}
                        </ul>
                      </div>
                    ))}
                  </div>
                  <ResponsiveContainer width="100%" height={220}>
                    <BarChart data={chart} margin={{ top: 10, right: 10, left: -10, bottom: 0 }}>
                      <CartesianGrid stroke="#1e2b4d" vertical={false} />
                      <XAxis dataKey="name" tick={{ fill: '#8aa0c8', fontSize: 11 }} />
                      <YAxis tick={{ fill: '#8aa0c8', fontSize: 11 }} />
                      <Tooltip contentStyle={{ background: '#0f1b38', border: '1px solid #22325c' }} />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="Stockout-days" fill="#ff5470" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="At-risk items" fill="#38bdf8" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                  <p className="muted small">{res.data.note}</p>
                </Card>
                <div className="grid-2">
                  <Card title="Most affected items under this scenario">
                    <table className="tbl"><thead><tr><th>Facility</th><th>Medicine</th><th>Days</th><th>P(≤7d)</th><th>P(≤14d)</th></tr></thead>
                      <tbody>{res.data.top_risks.map((r, i) => <tr key={i}><td>{r.facility}</td><td>{r.medicine.split(' ').slice(0, 2).join(' ')}</td><td>{num(r.days_of_stock, 1)}</td><td><RiskPill p={r.p_stockout_7} /></td><td><RiskPill p={r.p_stockout_14} /></td></tr>)}</tbody></table>
                  </Card>
                  <Card title="Transfers the optimizer would make">
                    <DataState empty={!res.data.transfers.length} emptyText="No safe transfer exists: every donor would break its reserve.">
                      <table className="tbl"><thead><tr><th>From → To</th><th>Medicine</th><th>Qty</th></tr></thead>
                        <tbody>{res.data.transfers.map((t, i) => <tr key={i}><td>{t.from_name} → {t.to_name}</td><td>{t.medicine.split(' ').slice(0, 2).join(' ')}</td><td>{num(t.quantity)}</td></tr>)}</tbody></table>
                    </DataState>
                  </Card>
                </div>
              </>
            )}
          </DataState>
        </div>
      </div>
    </>
  )
}
