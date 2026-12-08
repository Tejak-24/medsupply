import { useState } from 'react'
import { History, RotateCcw } from 'lucide-react'
import { api, useApi } from '../api'
import RecommendationCard from '../components/RecommendationCard'
import { Badge, Card, DataState, Provenance } from '../components/ui'

const TONE = { DETECTED: 'muted', GENERATED: 'info', APPROVED: 'ok', REJECTED: 'critical', OUTCOME: 'ok' }

export default function Decisions({ refreshKey, onChange }) {
  const [filter, setFilter] = useState('PENDING')
  const recs = useApi('/api/recommendations', [refreshKey])
  const audit = useApi('/api/audit', [refreshKey])
  const rows = (recs.data?.rows || []).filter((r) => filter === 'ALL' || r.status === filter)
  const reset = async () => { await api('/api/reset', { method: 'POST' }); onChange() }
  return (
    <>
      <div className="page-head">
        <div><h1>AI decision intelligence & audit trail</h1>
          <p className="muted">Every recommendation answers what, why, who, what to do, what happens otherwise and the expected impact, using only computed values. Approving applies the action to the simulated state and re-runs the pipeline.</p></div>
        <Provenance meta={recs.meta} />
      </div>
      <div className="grid-2-1">
        <div>
          <div className="seg">{['PENDING', 'APPROVED', 'REJECTED', 'ALL'].map((s) => <button key={s} className={s === filter ? 'on' : ''} onClick={() => setFilter(s)}>{s}</button>)}</div>
          <DataState loading={recs.loading} error={recs.error} reload={recs.reload} empty={!rows.length} emptyText={`No ${filter.toLowerCase()} recommendations.`}>
            {rows.map((r) => <RecommendationCard key={r.id} rec={r} onDecided={onChange} />)}
          </DataState>
        </div>
        <Card title="Audit trail" icon={History} action={<button className="btn ghost" onClick={reset} title="Regenerate the demo data and clear decisions"><RotateCcw size={14} /> Reset demo</button>}>
          <DataState loading={audit.loading} error={audit.error} reload={audit.reload} empty={!audit.data?.rows?.length}>
            <ol className="audit">
              {audit.data?.rows.map((e) => (
                <li key={e.id}>
                  <div><Badge tone={TONE[e.event]}>{e.event}</Badge> <span className="muted small">{e.at.replace('T', ' ')} · {e.actor}</span></div>
                  <div className="small"><b>{e.recommendation_id}</b>: {e.note}</div>
                </li>
              ))}
            </ol>
          </DataState>
        </Card>
      </div>
    </>
  )
}
