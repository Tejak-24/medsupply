import { useState } from 'react'
import { Activity, Clock, FlaskConical } from 'lucide-react'
import { inr, num, pct, useApi, withContext } from '../api'
import ForecastAccuracy from '../components/ForecastAccuracy'
import SeriesDetail from '../components/SeriesDetail'
import { Badge, Card, DataState, Provenance, RiskPill, Segmented, Table } from '../components/ui'
import { pagePropTypes } from '../propShapes'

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
        <SeriesDetail row={selected} />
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
                {ev.data.accuracy && <ForecastAccuracy accuracy={ev.data.accuracy} />}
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

Risk.propTypes = pagePropTypes
