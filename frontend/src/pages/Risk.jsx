import { useState } from 'react'
import { Activity, Clock, FlaskConical } from 'lucide-react'
import { Area, Bar, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { inr, num, pct, useApi, withContext } from '../api'
import { Badge, Card, DataState, Provenance, RiskPill, Segmented, Table } from '../components/ui'

const TOOLTIP = { background: '#0f1b38', border: '1px solid #22325c' }
const TICK = { fill: '#a9bbdb', fontSize: 11 }

export default function Risk({ refreshKey, facility }) {
  const [horizon, setHorizon] = useState(7)
  const [q, setQ] = useState('')
  const [sel, setSel] = useState(null)
  const risk = useApi(withContext(`/api/risk?horizon=${horizon}`, facility), [refreshKey])
  const exp = useApi(withContext('/api/expiry', facility), [refreshKey])
  const ev = useApi('/api/forecast-evaluation')
  const rows = (risk.data?.rows || []).filter((r) =>
    `${r.facility} ${r.medicine}`.toLowerCase().includes(q.toLowerCase()),
  )
  const selected = rows.find((r) => sel && r.facility_id === sel.f && r.medicine_id === sel.m) || rows[0]
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Stockout risk & expiry</h1>
          <p className="muted">
            Monte Carlo over 1,000 demand paths per facility × medicine, first-expiry-first-out batch use, supplier
            delay noise.
          </p>
        </div>
        <Provenance meta={risk.meta} />
      </div>
      <div className="grid-2-1">
        <Card
          title="Stockout probability by facility and medicine"
          icon={Activity}
          action={
            <Segmented
              label="Prediction horizon"
              value={horizon}
              onChange={setHorizon}
              options={[7, 14, 30].map((h) => ({ value: h, label: `${h} days` }))}
            />
          }
        >
          <label htmlFor="risk-filter" className="field-label">
            Filter by facility or medicine
          </label>
          <input
            id="risk-filter"
            className="search"
            type="search"
            placeholder="e.g. Amoxicillin or Kalpi"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <p className="sr-only" aria-live="polite">
            {rows.length} rows shown
          </p>
          <DataState
            loading={risk.loading}
            error={risk.error}
            reload={risk.reload}
            empty={!rows.length}
            emptyText="No rows match your filter."
          >
            <div className="scroll" tabIndex={0} role="region" aria-label="Stockout probability table, scrollable">
              <Table
                caption={`Stockout probability within ${horizon} days, highest first. Choose Details to see why.`}
                wrap={false}
                columns={[
                  'Facility',
                  'Medicine',
                  'Usable',
                  'Demand/day',
                  'Days',
                  `P(≤${horizon}d)`,
                  'Confidence',
                  'Flags',
                  'Details',
                ]}
              >
                {rows.slice(0, 60).map((r) => {
                  const isSel =
                    selected && selected.facility_id === r.facility_id && selected.medicine_id === r.medicine_id
                  return (
                    <tr key={`${r.facility_id}-${r.medicine_id}`} className={isSel ? 'sel' : ''}>
                      <td>{r.facility}</td>
                      <td>{r.medicine}</td>
                      <td>{num(r.usable_stock)}</td>
                      <td>{num(r.mean_daily_demand, 1)}</td>
                      <td>{num(r.days_of_stock, 1)}</td>
                      <td>
                        <RiskPill p={r[`p_stockout_${horizon}`]} />
                      </td>
                      <td>
                        <Badge tone={r.confidence === 'HIGH' ? 'ok' : r.confidence === 'MEDIUM' ? 'info' : 'muted'}>
                          {r.confidence}
                        </Badge>
                      </td>
                      <td>
                        {r.anomaly && <Badge tone="critical">Spike</Badge>}{' '}
                        {r.projected_waste_units > 0 && <Badge tone="warning">Expiry</Badge>}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn small"
                          aria-pressed={isSel}
                          aria-label={`Details for ${r.medicine} at ${r.facility}`}
                          onClick={() => setSel({ f: r.facility_id, m: r.medicine_id })}
                        >
                          Details
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </Table>
            </div>
          </DataState>
        </Card>
        <Detail row={selected} />
      </div>
      <div className="grid-2-1">
        <Card
          title="Batches at risk of expiring unused (first-expiry-first-out projection)"
          icon={Clock}
          action={
            exp.data && (
              <span className="muted small">
                Total projected waste {num(exp.data.total_waste_units)} units · {inr(exp.data.total_waste_value)}
              </span>
            )
          }
        >
          <DataState
            loading={exp.loading}
            error={exp.error}
            reload={exp.reload}
            empty={!exp.data?.rows?.length}
            emptyText="No batches expire within 180 days for this view."
          >
            <div className="scroll short" tabIndex={0} role="region" aria-label="Expiring batches table, scrollable">
              <Table
                caption="Batches expiring within 180 days"
                wrap={false}
                columns={['Facility', 'Medicine', 'Batch', 'Qty', 'Expires', 'Will be used', 'Projected waste']}
              >
                {exp.data?.rows.map((b) => (
                  <tr key={b.batch_id} className={b.projected_waste > 0 ? 'warn-row' : ''}>
                    <td>{b.facility}</td>
                    <td>{b.medicine}</td>
                    <td>{b.batch_no}</td>
                    <td>{num(b.quantity)}</td>
                    <td>
                      {b.expiry_date} ({b.days_to_expiry} days)
                    </td>
                    <td>{num(b.projected_use)}</td>
                    <td>
                      {b.projected_waste > 0 ? (
                        <strong className="warn">
                          {num(b.projected_waste)} · {inr(b.waste_value)}
                        </strong>
                      ) : (
                        'None'
                      )}
                    </td>
                  </tr>
                ))}
              </Table>
            </div>
          </DataState>
        </Card>
        <Card title="Forecast method evaluation (backtest)" icon={FlaskConical}>
          <DataState loading={ev.loading} error={ev.error} reload={ev.reload}>
            {ev.data && (
              <>
                <Table
                  caption="Backtest error by forecasting method; the starred method is used"
                  columns={['Method', 'MAE', 'WAPE', 'MASE']}
                >
                  {ev.data.methods.map((m) => (
                    <tr key={m.method} className={m.method === ev.data.champion ? 'sel' : ''}>
                      <th scope="row">
                        {m.method}
                        {m.method === ev.data.champion && <span aria-label=" (used by the pipeline)"> ★</span>}
                      </th>
                      <td>{m.mae}</td>
                      <td>{pct(m.wape)}</td>
                      <td>{m.mase}</td>
                    </tr>
                  ))}
                </Table>
                {ev.data.accuracy && <Accuracy a={ev.data.accuracy} />}
                <p className="muted small">
                  Rolling origin: {ev.data.origins} weekly cut-offs × {ev.data.horizon_days}-day horizon over{' '}
                  {ev.data.series} series. {ev.data.note}
                </p>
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
      <dl className="acc-stats">
        <div>
          <dt>Gap to noise floor</dt>
          <dd>
            <strong>{pct(a.gap_to_floor)}</strong>
            <small>
              WAPE {pct(a.champion_wape)} vs best possible {pct(a.noise_floor_wape)}
            </small>
          </dd>
        </div>
        <div>
          <dt>80% interval coverage</dt>
          <dd>
            <strong>{pct(a.interval_coverage)}</strong>
            <small>nominal 80%</small>
          </dd>
        </div>
        <div>
          <dt>Stockout probability skill</dt>
          <dd>
            <strong>{pct(cal.brier_skill_score)}</strong>
            <small>
              Brier {cal.brier} vs {cal.no_skill_brier} no-skill
            </small>
          </dd>
        </div>
      </dl>
      <h3 className="h5">Are stockout probabilities calibrated? ({cal.cases} held-out cases)</h3>
      <div
        role="img"
        aria-label="Bar chart comparing predicted and observed stockout rates per probability bin; values are in the table below."
      >
        <ResponsiveContainer width="100%" height={150}>
          <ComposedChart
            data={cal.bins.map((b) => ({
              r: b.range,
              Predicted: Math.round(b.predicted * 100),
              Observed: Math.round(b.observed * 100),
            }))}
            margin={{ top: 5, right: 5, left: -25, bottom: 0 }}
          >
            <CartesianGrid stroke="#1e2b4d" vertical={false} />
            <XAxis dataKey="r" tick={TICK} />
            <YAxis tick={TICK} unit="%" />
            <Tooltip contentStyle={TOOLTIP} />
            <Bar dataKey="Predicted" fill="#a78bfa" radius={[3, 3, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="Observed" fill="#22d3a6" radius={[3, 3, 0, 0]} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <details className="data-table">
        <summary>Show calibration data as a table</summary>
        <Table
          caption="Predicted vs observed stockout rate by bin"
          captionHidden={false}
          columns={['Bin', 'Cases', 'Predicted', 'Observed']}
        >
          {cal.bins.map((b) => (
            <tr key={b.range}>
              <th scope="row">{b.range}</th>
              <td>{b.cases}</td>
              <td>{pct(b.predicted)}</td>
              <td>{pct(b.observed)}</td>
            </tr>
          ))}
        </Table>
      </details>
      <p className="muted small">
        Noise floor = error of the generator&apos;s hidden true demand rate, the best any forecast could do on this
        data. Calibration: stock set to 2 to 10 days of cover; predicted P(7-day demand &gt; stock) vs what happened.
      </p>
    </div>
  )
}

function Detail({ row }) {
  const s = useApi(row ? `/api/series/${row.facility_id}/${row.medicine_id}` : '/api/health', [
    row?.facility_id,
    row?.medicine_id,
  ])
  if (!row)
    return (
      <Card title="Details">
        <p className="state">Choose Details on a row to see why it is at risk.</p>
      </Card>
    )
  const hist = (s.data?.history || [])
    .slice(-30)
    .map((h) => ({ day: h.date.slice(5), demand: h.stocked_out ? null : h.qty }))
  const fut = row.forecast?.slice(0, 14).map((v, i) => ({ day: `+${i}`, forecast: v })) || []
  return (
    <Card title={`${row.medicine} · ${row.facility}`}>
      <div aria-live="polite">
        <dl className="probs">
          <div>
            <dt>Within 7 days</dt>
            <dd>
              <RiskPill p={row.p_stockout_7} />
            </dd>
          </div>
          <div>
            <dt>Within 14 days</dt>
            <dd>
              <RiskPill p={row.p_stockout_14} />
            </dd>
          </div>
          <div>
            <dt>Within 30 days</dt>
            <dd>
              <RiskPill p={row.p_stockout_30} />
            </dd>
          </div>
        </dl>
        <p className="small">
          Expected stockout: <strong>{row.expected_stockout_date || 'none within 30 days'}</strong> · confidence{' '}
          <strong>{row.confidence}</strong>
          {row.backtest_wape != null && ` (backtest WAPE ${pct(row.backtest_wape)})`}
        </p>
        <h3 className="h5">Why (computed drivers)</h3>
        <ul className="drivers">
          {row.drivers?.length ? (
            row.drivers.map((d) => <li key={d.text}>{d.text}</li>)
          ) : (
            <li>No risk drivers detected.</li>
          )}
        </ul>
      </div>
      <h3 className="h5">Last 30 days of demand and the 14-day forecast</h3>
      <div
        role="img"
        aria-label={`Demand history and forecast for ${row.medicine} at ${row.facility}: mean forecast ${num(row.mean_daily_demand, 1)} per day.`}
      >
        <ResponsiveContainer width="100%" height={150}>
          <ComposedChart data={[...hist, ...fut]} margin={{ top: 5, right: 5, left: -25, bottom: 0 }}>
            <CartesianGrid stroke="#1e2b4d" vertical={false} />
            <XAxis dataKey="day" tick={TICK} interval={6} />
            <YAxis tick={TICK} />
            <Tooltip contentStyle={TOOLTIP} />
            <Area dataKey="demand" name="Demand" fill="#38bdf833" stroke="#38bdf8" isAnimationActive={false} />
            <Line
              dataKey="forecast"
              name="Forecast"
              stroke="#c4b5fd"
              strokeDasharray="4 3"
              dot={false}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <h3 className="h5">Projected stock, next 30 days (median of 1,000 paths)</h3>
      <div
        role="img"
        aria-label={`Projected stock starts at ${num(row.stock_p50?.[0])} units and reaches ${num(row.stock_p50?.[29])} units by day 30.`}
      >
        <ResponsiveContainer width="100%" height={130}>
          <ComposedChart
            data={row.stock_p50?.map((v, i) => ({ d: i, p50: v })) || []}
            margin={{ top: 5, right: 5, left: -25, bottom: 0 }}
          >
            <CartesianGrid stroke="#1e2b4d" vertical={false} />
            <XAxis dataKey="d" tick={TICK} />
            <YAxis tick={TICK} />
            <Tooltip contentStyle={TOOLTIP} />
            <Line
              dataKey="p50"
              name="Median stock"
              stroke="#22d3a6"
              dot={false}
              strokeWidth={2}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </Card>
  )
}
