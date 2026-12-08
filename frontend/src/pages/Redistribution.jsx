import { ArrowRightLeft, Info } from 'lucide-react'
import { inr, num, useApi } from '../api'
import FacilityMap from '../components/FacilityMap'
import RecommendationCard from '../components/RecommendationCard'
import { Card, DataState, Provenance } from '../components/ui'

export default function Redistribution({ refreshKey, onChange }) {
  const recs = useApi('/api/recommendations', [refreshKey])
  const red = useApi('/api/redistribution', [refreshKey])
  const ov = useApi('/api/overview', [refreshKey])
  const transfers = (recs.data?.rows || []).filter((r) => r.type === 'TRANSFER')
  return (
    <>
      <div className="page-head">
        <div><h1>Smart redistribution</h1>
          <p className="muted">Mixed-integer program per medicine (SciPy HiGHS): respects donor 14-day reserves, batch expiry, cold chain and transport cost; prefers stock that would otherwise expire.</p></div>
        <Provenance meta={recs.meta} />
      </div>
      <div className="grid-2-1">
        <div>
          <DataState loading={recs.loading} error={recs.error} reload={recs.reload} empty={!transfers.length}
            emptyText="No transfer is needed: every at-risk facility is covered or no donor can release stock safely.">
            {transfers.map((r) => <RecommendationCard key={r.id} rec={r} onDecided={onChange} />)}
          </DataState>
        </div>
        <div>
          <Card title="Proposed transfers on the network" icon={ArrowRightLeft}>
            <DataState loading={ov.loading} error={ov.error} reload={ov.reload}>
              {ov.data && <FacilityMap facilities={ov.data.facilities} routes={ov.data.routes_proposed} height={280} />}
            </DataState>
          </Card>
          <Card title="Transfer plan details">
            <DataState loading={red.loading} error={red.error} reload={red.reload} empty={!red.data?.transfers?.length}>
              <table className="tbl">
                <thead><tr><th>From → To</th><th>Medicine</th><th>Qty</th><th>Donor after</th><th>Recipient after</th><th>Cost</th></tr></thead>
                <tbody>
                  {red.data?.transfers.map((t) => (
                    <tr key={t.id}><td>{t.from_name} → {t.to_name}</td><td>{t.medicine.split(' ').slice(0, 2).join(' ')}</td><td>{num(t.quantity)}</td>
                      <td>{num(t.donor_stock_after)} <span className="muted small">(reserve {num(t.donor_reserve)})</span></td>
                      <td>{num(t.recipient_stock_before)} → {num(t.recipient_stock_after)}</td><td>{inr(t.cost)}</td></tr>
                  ))}
                </tbody>
              </table>
              <p className="muted small"><Info size={12} /> {red.data?.solver}. Unmet need goes to procurement: {red.data?.unmet?.length ? red.data.unmet.map((u) => `${u.medicine.split(' ')[0]} at ${u.facility} (${u.units} units, ${u.reason})`).join('; ') : 'none'}.</p>
            </DataState>
          </Card>
        </div>
      </div>
    </>
  )
}
