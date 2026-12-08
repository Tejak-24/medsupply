import { ShoppingCart } from 'lucide-react'
import { inr, num, pct, useApi } from '../api'
import RecommendationCard from '../components/RecommendationCard'
import { Badge, Card, DataState, Kpi, Provenance } from '../components/ui'
import { AlertTriangle, IndianRupee, Package } from 'lucide-react'

export default function Procurement({ refreshKey, onChange }) {
  const p = useApi('/api/procurement', [refreshKey])
  const recs = useApi('/api/recommendations', [refreshKey])
  const urgent = (recs.data?.rows || []).filter((r) => r.type === 'EMERGENCY_PROCURE')
  const rows = p.data?.rows || []
  return (
    <>
      <div className="page-head">
        <div><h1>Procurement planning</h1>
          <p className="muted">Runs after redistribution on the remaining need. Reorder point = μ·L + z·√(L·σ² + μ²·σ_L²); service level by VEN class (V 99%, E 95%, N 90%); quantities rounded to pack size and capped by shelf life.</p></div>
        <Provenance meta={p.meta} />
      </div>
      <DataState loading={p.loading} error={p.error} reload={p.reload}>
        <div className="kpis three">
          <Kpi icon={Package} label="Orders recommended" value={rows.length} />
          <Kpi icon={AlertTriangle} tone="critical" label="Urgent (emergency supplier)" value={p.data?.urgent ?? 0} />
          <Kpi icon={IndianRupee} tone="ok" label="Total planned spend" value={inr(p.data?.total_cost)} />
        </div>
        {urgent.map((r) => <RecommendationCard key={r.id} rec={r} onDecided={onChange} />)}
        <Card title="Purchase recommendations" icon={ShoppingCart}>
          <DataState empty={!rows.length} emptyText="Every item is above its reorder point.">
            <div className="scroll">
              <table className="tbl">
                <thead><tr><th>Urgency</th><th>Facility</th><th>Medicine</th><th>Position</th><th>Reorder pt</th><th>Order qty</th><th>Supplier</th><th>Arrives</th><th>P(stockout before)</th><th>Cost</th></tr></thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i}>
                      <td><Badge tone={r.urgency === 'URGENT' ? 'critical' : 'muted'}>{r.urgency}</Badge></td>
                      <td>{r.facility}</td><td>{r.medicine}</td>
                      <td title={`usable ${r.usable_stock} + on order ${r.on_order} + inbound ${r.inbound_transfers} - outbound ${r.outbound_transfers}`}>{num(r.position)}</td>
                      <td>{num(r.reorder_point)}</td><td><b>{num(r.quantity)}</b></td><td>{r.supplier}</td><td>{r.expected_arrival}</td>
                      <td>{pct(r.p_stockout_before_delivery)}</td><td>{inr(r.cost)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </DataState>
        </Card>
      </DataState>
    </>
  )
}
