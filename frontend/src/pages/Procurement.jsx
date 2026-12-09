import { AlertTriangle, Download, IndianRupee, Package, ShoppingCart } from 'lucide-react'
import { inr, num, pct, useApi, withContext } from '../api'
import RecommendationCard from '../components/RecommendationCard'
import { Badge, Card, DataState, Kpi, Provenance, Table } from '../components/ui'
import { pagePropTypes } from '../propShapes'

export default function Procurement({ refreshKey, onChange, facility }) {
  const p = useApi(withContext('/api/procurement', facility), [refreshKey])
  const recs = useApi(withContext('/api/recommendations', facility), [refreshKey])
  const urgent = (recs.data?.rows || []).filter((r) => r.type === 'EMERGENCY_PROCURE')
  const rows = p.data?.rows || []
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Procurement planning</h1>
          <p className="muted">
            Runs after redistribution, on the remaining need. Reorder point = μ·L + z·√(L·σ² + μ²·σ_L²); service level
            by VEN class (vital 99%, essential 95%, non-essential 90%); quantities rounded to pack size and capped by
            shelf life.
          </p>
        </div>
        <Provenance meta={p.meta} />
      </div>
      <DataState loading={p.loading} error={p.error} reload={p.reload}>
        <section aria-label="Procurement summary" className="kpis three">
          <Kpi icon={Package} label="Orders recommended" value={rows.length} />
          <Kpi icon={AlertTriangle} tone="critical" label="Urgent (emergency supplier)" value={p.data?.urgent ?? 0} />
          <Kpi icon={IndianRupee} tone="ok" label="Total planned spend" value={inr(p.data?.total_cost)} />
        </section>
        {urgent.length > 0 && (
          <section aria-label="Urgent orders">
            <h2 className="sr-only">Urgent orders</h2>
            {urgent.map((r) => (
              <RecommendationCard key={r.id} rec={r} onDecided={onChange} facility={facility} />
            ))}
          </section>
        )}
        <Card
          title="Purchase recommendations"
          icon={ShoppingCart}
          action={
            <a className="btn ghost" href={withContext('/api/export/procurement.csv', facility)} download>
              <Download size={14} aria-hidden="true" /> Download CSV
            </a>
          }
        >
          <DataState empty={!rows.length} emptyText="Every item is above its reorder point for this view.">
            <div className="scroll" tabIndex={0} role="region" aria-label="Purchase recommendations table, scrollable">
              <Table
                caption="Recommended purchase orders, most urgent first"
                wrap={false}
                columns={[
                  'Urgency',
                  'Facility',
                  'Medicine',
                  'Position',
                  'Reorder point',
                  'Order qty',
                  'Supplier',
                  'Arrives',
                  'P(stockout before)',
                  'Cost',
                ]}
              >
                {rows.map((r) => (
                  <tr key={`${r.facility_id}-${r.medicine_id}`}>
                    <td>
                      <Badge tone={r.urgency === 'URGENT' ? 'critical' : 'muted'}>{r.urgency}</Badge>
                    </td>
                    <td>{r.facility}</td>
                    <td>{r.medicine}</td>
                    <td>
                      {num(r.position)}
                      <span className="sr-only">
                        {' '}
                        (usable {r.usable_stock}, on order {r.on_order}, inbound {r.inbound_transfers}, outbound{' '}
                        {r.outbound_transfers})
                      </span>
                    </td>
                    <td>{num(r.reorder_point)}</td>
                    <td>
                      <strong>{num(r.quantity)}</strong>
                    </td>
                    <td>{r.supplier}</td>
                    <td>{r.expected_arrival}</td>
                    <td>{pct(r.p_stockout_before_delivery)}</td>
                    <td>{inr(r.cost)}</td>
                  </tr>
                ))}
              </Table>
            </div>
          </DataState>
        </Card>
      </DataState>
    </>
  )
}

Procurement.propTypes = pagePropTypes
