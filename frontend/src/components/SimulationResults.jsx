import PropTypes from 'prop-types'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { inr, num } from '../api'
import { axisTick, GRID_STROKE, SERIES_COLORS, TOOLTIP_STYLE, WIDE_MARGIN } from '../chartTheme'
import { Card, DataState, RiskPill, Table } from './ui'

const shortName = (medicine) => medicine.split(' ').slice(0, 2).join(' ')

/** Side-by-side outcome of the four response policies, plus the most affected items and the transfers made. */
export default function SimulationResults({ result }) {
  const pol = result.policies
  const chart = pol.map((p) => ({
    name: p.policy.replace(' (recommended)', ''),
    'Stockout-days': p.expected_stockout_days,
    'At-risk items': p.series_at_risk,
  }))
  return (
    <>
      <Card title={`Policy comparison · ${result.scenario}`}>
        <ul className="policies" aria-live="polite">
          {pol.map((p) => (
            <li
              key={p.policy}
              className={`policy ${p.policy.includes('recommended') ? 'best' : ''} ${p.policy === 'Do nothing' ? 'bad' : ''}`}
            >
              <h3>{p.policy}</h3>
              <p className="big">
                {num(p.expected_stockout_days, 1)}
                <span> stockout-days</span>
              </p>
              <ul>
                <li>
                  Unmet demand <strong>{num(p.expected_unmet_units)}</strong> units
                </li>
                <li>
                  Items at risk <strong>{p.series_at_risk}</strong> at <strong>{p.facilities_at_risk}</strong>{' '}
                  facilities
                </li>
                <li>
                  Projected waste <strong>{num(p.projected_waste_units)}</strong> units · {inr(p.projected_waste_value)}
                </li>
                <li>
                  Cost <strong>{inr(p.cost)}</strong> ({p.transfers} transfers, {p.emergency_orders} emergency orders)
                </li>
                {p.policy !== 'Do nothing' && (
                  <li className="good">
                    Prevents <strong>{num(p.stockout_days_prevented, 1)}</strong> stockout-days
                  </li>
                )}
              </ul>
            </li>
          ))}
        </ul>
        <div
          role="img"
          aria-label={`Bar chart of stockout-days per policy: ${pol.map((p) => `${p.policy} ${num(p.expected_stockout_days, 1)}`).join('; ')}.`}
        >
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={chart} margin={WIDE_MARGIN}>
              <CartesianGrid stroke={GRID_STROKE} vertical={false} />
              <XAxis dataKey="name" tick={axisTick(12)} />
              <YAxis tick={axisTick(12)} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar
                dataKey="Stockout-days"
                fill={SERIES_COLORS.stockout}
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              />
              <Bar
                dataKey="At-risk items"
                fill={SERIES_COLORS.demand}
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <p className="muted small">{result.note}</p>
      </Card>
      <div className="grid-2">
        <Card title="Most affected items under this scenario">
          <Table caption="Most affected items" columns={['Facility', 'Medicine', 'Days', 'P(≤7d)', 'P(≤14d)']}>
            {result.top_risks.map((r) => (
              <tr key={`${r.facility}-${r.medicine}`}>
                <td>{r.facility}</td>
                <td>{shortName(r.medicine)}</td>
                <td>{num(r.days_of_stock, 1)}</td>
                <td>
                  <RiskPill p={r.p_stockout_7} />
                </td>
                <td>
                  <RiskPill p={r.p_stockout_14} />
                </td>
              </tr>
            ))}
          </Table>
        </Card>
        <Card title="Transfers the optimizer would make">
          <DataState
            empty={!result.transfers.length}
            emptyText="No safe transfer exists: every donor would break its reserve."
          >
            <Table caption="Transfers under this scenario" columns={['From → To', 'Medicine', 'Qty']}>
              {result.transfers.map((t) => (
                <tr key={`${t.from_name}-${t.to_name}-${t.medicine}`}>
                  <td>
                    {t.from_name} → {t.to_name}
                  </td>
                  <td>{shortName(t.medicine)}</td>
                  <td>{num(t.quantity)}</td>
                </tr>
              ))}
            </Table>
          </DataState>
        </Card>
      </div>
    </>
  )
}

const policyShape = PropTypes.shape({
  policy: PropTypes.string.isRequired,
  expected_stockout_days: PropTypes.number.isRequired,
  expected_unmet_units: PropTypes.number,
  series_at_risk: PropTypes.number,
  facilities_at_risk: PropTypes.number,
  projected_waste_units: PropTypes.number,
  projected_waste_value: PropTypes.number,
  cost: PropTypes.number,
  transfers: PropTypes.number,
  emergency_orders: PropTypes.number,
  stockout_days_prevented: PropTypes.number,
})

SimulationResults.propTypes = {
  result: PropTypes.shape({
    scenario: PropTypes.string.isRequired,
    note: PropTypes.string,
    policies: PropTypes.arrayOf(policyShape).isRequired,
    top_risks: PropTypes.arrayOf(
      PropTypes.shape({
        facility: PropTypes.string.isRequired,
        medicine: PropTypes.string.isRequired,
        days_of_stock: PropTypes.number,
        p_stockout_7: PropTypes.number,
        p_stockout_14: PropTypes.number,
      }),
    ).isRequired,
    transfers: PropTypes.arrayOf(
      PropTypes.shape({
        from_name: PropTypes.string.isRequired,
        to_name: PropTypes.string.isRequired,
        medicine: PropTypes.string.isRequired,
        quantity: PropTypes.number.isRequired,
      }),
    ).isRequired,
  }).isRequired,
}
