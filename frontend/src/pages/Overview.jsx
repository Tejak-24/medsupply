import PropTypes from 'prop-types'
import { AlertTriangle, ArrowRightLeft, Clock, MapPin, Pill, Sparkles, TrendingDown } from 'lucide-react'
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { inr, num, pct, useApi, withContext } from '../api'
import { axisTick, GRID_STROKE, TOOLTIP_STYLE, WIDE_MARGIN } from '../chartTheme'
import Briefing from '../components/Briefing'
import FacilityMap from '../components/FacilityMap'
import { Card, DataState, Kpi, Provenance, RiskPill, Table } from '../components/ui'
import { mapFacilityShape, pagePropTypes, recommendationShape, routeShape } from '../propShapes'

const LINE_COLORS = ['#ff5470', '#38bdf8', '#c4b5fd']
const DASHES = [undefined, '6 3', '2 3'] // lines differ by pattern as well as colour

export default function Overview({ go, refreshKey, facility }) {
  const { loading, error, data, meta, reload } = useApi(withContext('/api/overview', facility), [refreshKey])
  return (
    <>
      <div className="hero">
        <div>
          <h1>The Last-Mile Healthcare Crisis</h1>
          <p>Predicting essential-medicine stockouts before they happen, and recommending the cheapest safe fix.</p>
        </div>
        <Provenance meta={meta} />
      </div>
      <Briefing facility={facility} refreshKey={refreshKey} go={go} />
      <DataState loading={loading} error={error} reload={reload}>
        {data && <OverviewBody data={data} go={go} />}
      </DataState>
    </>
  )
}

function OverviewBody({ data, go }) {
  const k = data.kpis
  const days = Array.from({ length: 15 }, (_, d) => d)
  const chart = days.map((d) => {
    const row = { day: d === 0 ? 'Today' : `Day ${d}` }
    data.top_risks.forEach((r, i) => {
      row[`s${i}`] = r.stock_p50[d]
    })
    return row
  })
  const series = data.top_risks.map((r) => `${r.medicine.split(' ')[0]} at ${r.facility}`)
  return (
    <>
      <section aria-label="Key figures" className="kpis">
        <Kpi icon={Pill} label="Medicines tracked" value={k.medicines_tracked} sub={`${k.facilities} facilities`} />
        <Kpi
          icon={AlertTriangle}
          tone="critical"
          label="At risk of stockout (≤ 7 days)"
          value={k.at_risk_7d}
          sub={`${k.at_risk_14d} within 14 days`}
        />
        <Kpi
          icon={Clock}
          tone="warning"
          label="Batches expiring (≤ 30 days)"
          value={k.expiring_30d_batches}
          sub={`${num(k.expiring_30d_units)} units · ${inr(k.projected_waste_value)} projected waste`}
        />
        <Kpi
          icon={ArrowRightLeft}
          tone="ok"
          label="Suggested transfers"
          value={k.suggested_transfers}
          sub={`${k.urgent_orders} urgent order(s)`}
        />
      </section>
      <div className="grid-3">
        <Card title="Projected stock: top at-risk items (median of 1,000 paths)" icon={TrendingDown}>
          <DataState empty={!data.top_risks.length} emptyText="No medicine is at risk for this view.">
            <figure>
              <div
                role="img"
                aria-label={`Line chart of projected stock over 14 days for ${series.join('; ')}. The same values are in the table below.`}
              >
                <ResponsiveContainer width="100%" height={260}>
                  <LineChart data={chart} margin={WIDE_MARGIN}>
                    <CartesianGrid stroke={GRID_STROKE} vertical={false} />
                    <XAxis dataKey="day" tick={axisTick(12)} interval={2} />
                    <YAxis tick={axisTick(12)} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    <ReferenceLine y={0} stroke="#ff5470" strokeDasharray="4 4" />
                    {data.top_risks.map((r, i) => (
                      <Line
                        key={r.facility_id * 100 + r.medicine_id}
                        type="monotone"
                        dataKey={`s${i}`}
                        name={series[i]}
                        stroke={LINE_COLORS[i]}
                        strokeWidth={2}
                        strokeDasharray={DASHES[i]}
                        dot={false}
                        isAnimationActive={false}
                      />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <figcaption className="chips">
                {data.top_risks.map((r, i) => (
                  <span key={series[i]} className="chip" style={{ borderColor: LINE_COLORS[i] }}>
                    {series[i]}:{' '}
                    {r.expected_stockout_date ? `stockout ~${r.expected_stockout_date}` : 'no stockout expected'} ·
                    P(≤7d) {pct(r.p_stockout_7)}
                  </span>
                ))}
              </figcaption>
              <details className="data-table">
                <summary>Show chart data as a table</summary>
                <Table
                  caption="Projected median stock (units) by day"
                  captionHidden={false}
                  columns={['Day', ...series]}
                >
                  {days.map((d) => (
                    <tr key={d}>
                      <th scope="row">{d === 0 ? 'Today' : `Day ${d}`}</th>
                      {data.top_risks.map((r) => (
                        <td key={r.facility_id * 100 + r.medicine_id}>{num(r.stock_p50[d])}</td>
                      ))}
                    </tr>
                  ))}
                </Table>
              </details>
            </figure>
          </DataState>
        </Card>
        <Card
          title="Facility network"
          icon={MapPin}
          action={
            <button type="button" className="btn ghost" onClick={() => go('redistribution')}>
              View transfers
            </button>
          }
        >
          <FacilityMap facilities={data.facilities} routes={data.routes_proposed} />
          <p className="legend">
            <span className="dot critical" aria-hidden="true" /> High risk (≥ 50% within 7 days)
            <span className="dot warning" aria-hidden="true" /> Medium (≥ 20%)
            <span className="dot ok" aria-hidden="true" /> Low · dashed arrows = proposed transfers
          </p>
        </Card>
        <Card
          title="Recommendations"
          icon={Sparkles}
          action={
            <button type="button" className="btn ghost" onClick={() => go('decisions')}>
              View all
            </button>
          }
        >
          <DataState empty={!data.recommendations.length} emptyText="No pending recommendations for this view.">
            <ul className="mini-recs">
              {data.recommendations.map((r) => {
                const target =
                  r.type === 'TRANSFER' ? 'redistribution' : r.type === 'EMERGENCY_PROCURE' ? 'procurement' : 'risk'
                const verb =
                  r.type === 'TRANSFER' ? 'View plan' : r.type === 'EMERGENCY_PROCURE' ? 'Review order' : 'Inspect'
                return (
                  <li key={r.id} className={`mini-rec mini-${r.type.toLowerCase()}`}>
                    <div>
                      <p className="mini-title">{r.title}</p>
                      <p>{r.your_action || r.what}</p>
                    </div>
                    <button type="button" className="btn" onClick={() => go(target)} aria-label={`${verb}: ${r.title}`}>
                      {verb}
                    </button>
                  </li>
                )
              })}
            </ul>
          </DataState>
        </Card>
      </div>
      <Card title="Highest stockout risks right now">
        <DataState empty={!data.top_risks.length} emptyText="No medicine is at risk for this view.">
          <Table
            caption="Highest stockout risks"
            columns={['Facility', 'Medicine', 'Days of stock', 'P(≤7d)', 'P(≤14d)', 'Expected stockout']}
          >
            {data.top_risks.map((r) => (
              <tr key={r.facility_id * 100 + r.medicine_id}>
                <td>{r.facility}</td>
                <td>{r.medicine}</td>
                <td>{num(r.days_of_stock, 1)}</td>
                <td>
                  <RiskPill p={r.p_stockout_7} />
                </td>
                <td>
                  <RiskPill p={r.p_stockout_14} />
                </td>
                <td>{r.expected_stockout_date || '> 30 days'}</td>
              </tr>
            ))}
          </Table>
        </DataState>
      </Card>
    </>
  )
}

Overview.propTypes = pagePropTypes

OverviewBody.propTypes = {
  data: PropTypes.shape({
    kpis: PropTypes.objectOf(PropTypes.number).isRequired,
    top_risks: PropTypes.arrayOf(
      PropTypes.shape({
        facility_id: PropTypes.number.isRequired,
        medicine_id: PropTypes.number.isRequired,
        facility: PropTypes.string.isRequired,
        medicine: PropTypes.string.isRequired,
        p_stockout_7: PropTypes.number,
        p_stockout_14: PropTypes.number,
        days_of_stock: PropTypes.number,
        stock_p50: PropTypes.arrayOf(PropTypes.number),
      }),
    ).isRequired,
    facilities: PropTypes.arrayOf(mapFacilityShape).isRequired,
    routes_proposed: PropTypes.arrayOf(routeShape).isRequired,
    recommendations: PropTypes.arrayOf(recommendationShape).isRequired,
  }).isRequired,
  go: PropTypes.func.isRequired,
}
