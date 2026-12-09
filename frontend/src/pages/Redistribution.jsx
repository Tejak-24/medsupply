import { ArrowRightLeft, Download, Info, Route } from 'lucide-react'
import { inr, num, useApi, withContext } from '../api'
import FacilityMap from '../components/FacilityMap'
import RecommendationCard from '../components/RecommendationCard'
import { Card, DataState, Provenance, Table } from '../components/ui'
import { pagePropTypes } from '../propShapes'

export default function Redistribution({ refreshKey, onChange, facility }) {
  const recs = useApi(withContext('/api/recommendations', facility), [refreshKey])
  const red = useApi('/api/redistribution', [refreshKey])
  const ov = useApi('/api/overview', [refreshKey])
  const transfers = (recs.data?.rows || []).filter((r) => r.type === 'TRANSFER')
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Smart redistribution</h1>
          <p className="muted">
            A mixed-integer program per medicine (SciPy HiGHS) that respects every donor&apos;s 14-day reserve, batch
            expiry, cold chain and transport cost, and prefers stock that would otherwise expire.
          </p>
        </div>
        <Provenance meta={recs.meta} />
      </div>
      <div className="grid-2-1">
        <section aria-label="Transfer recommendations">
          <h2 className="sr-only">Transfer recommendations</h2>
          <DataState
            loading={recs.loading}
            error={recs.error}
            reload={recs.reload}
            empty={!transfers.length}
            emptyText="No transfer is needed for this view: every at-risk facility is covered, or no donor can release stock safely."
          >
            {transfers.map((r) => (
              <RecommendationCard key={r.id} rec={r} onDecided={onChange} facility={facility} />
            ))}
          </DataState>
        </section>
        <div>
          <Card title="Proposed transfers on the network" icon={ArrowRightLeft}>
            <DataState loading={ov.loading} error={ov.error} reload={ov.reload}>
              {ov.data && <FacilityMap facilities={ov.data.facilities} routes={ov.data.routes_proposed} height={280} />}
            </DataState>
          </Card>
          <Card
            title="Transfer plan details"
            icon={Route}
            action={
              <a className="btn ghost" href="/api/export/transfers.csv" download>
                <Download size={14} aria-hidden="true" /> Download CSV
              </a>
            }
          >
            <DataState
              loading={red.loading}
              error={red.error}
              reload={red.reload}
              empty={!red.data?.transfers?.length}
              emptyText="The optimizer proposes no transfers right now."
            >
              <Table
                caption="Transfer plan with stock before and after"
                columns={['From → To', 'Medicine', 'Qty', 'Donor after', 'Recipient after', 'Cost']}
              >
                {red.data?.transfers.map((t) => (
                  <tr key={t.id}>
                    <td>
                      {t.from_name} → {t.to_name}
                    </td>
                    <td>{t.medicine.split(' ').slice(0, 2).join(' ')}</td>
                    <td>{num(t.quantity)}</td>
                    <td>
                      {num(t.donor_stock_after)} <span className="muted small">(reserve {num(t.donor_reserve)})</span>
                    </td>
                    <td>
                      {num(t.recipient_stock_before)} → {num(t.recipient_stock_after)}
                    </td>
                    <td>{inr(t.cost)}</td>
                  </tr>
                ))}
              </Table>
              <p className="muted small">
                <Info size={12} aria-hidden="true" /> {red.data?.solver}. Unmet need goes to procurement:{' '}
                {red.data?.unmet?.length
                  ? red.data.unmet
                      .map(
                        (u) =>
                          `${u.medicine.split(' ')[0]} at ${u.facility} (${u.units} units, ${u.reason.replace('_', ' ')})`,
                      )
                      .join('; ')
                  : 'none'}
                .
              </p>
            </DataState>
          </Card>
        </div>
      </div>
    </>
  )
}

Redistribution.propTypes = pagePropTypes
