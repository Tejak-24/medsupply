import PropTypes from 'prop-types'
import { Bar, CartesianGrid, ComposedChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { pct } from '../api'
import { axisTick, COMPACT_MARGIN, GRID_STROKE, SERIES_COLORS, TOOLTIP_STYLE } from '../chartTheme'
import { Table } from './ui'

/** Forecast accuracy audit: gap to the noise floor, interval coverage and stockout-probability calibration. */
export default function ForecastAccuracy({ accuracy: a }) {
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
            margin={COMPACT_MARGIN}
          >
            <CartesianGrid stroke={GRID_STROKE} vertical={false} />
            <XAxis dataKey="r" tick={axisTick()} />
            <YAxis tick={axisTick()} unit="%" />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Bar dataKey="Predicted" fill={SERIES_COLORS.predicted} radius={[3, 3, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="Observed" fill={SERIES_COLORS.observed} radius={[3, 3, 0, 0]} isAnimationActive={false} />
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

ForecastAccuracy.propTypes = {
  accuracy: PropTypes.shape({
    gap_to_floor: PropTypes.number,
    champion_wape: PropTypes.number,
    noise_floor_wape: PropTypes.number,
    interval_coverage: PropTypes.number,
    stockout_calibration: PropTypes.shape({
      brier: PropTypes.number,
      no_skill_brier: PropTypes.number,
      brier_skill_score: PropTypes.number,
      cases: PropTypes.number,
      bins: PropTypes.arrayOf(
        PropTypes.shape({
          range: PropTypes.string.isRequired,
          cases: PropTypes.number,
          predicted: PropTypes.number,
          observed: PropTypes.number,
        }),
      ).isRequired,
    }).isRequired,
  }).isRequired,
}
