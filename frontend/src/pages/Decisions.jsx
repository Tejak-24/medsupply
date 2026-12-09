import { useState } from 'react'
import { History, RotateCcw } from 'lucide-react'
import { api, useApi, withContext } from '../api'
import RecommendationCard from '../components/RecommendationCard'
import { Badge, Card, DataState, Provenance, Segmented } from '../components/ui'
import { pagePropTypes } from '../propShapes'

const TONE = { DETECTED: 'muted', GENERATED: 'info', APPROVED: 'ok', REJECTED: 'critical', OUTCOME: 'ok' }
const FILTERS = ['PENDING', 'APPROVED', 'REJECTED', 'ALL']

export default function Decisions({ refreshKey, onChange, facility }) {
  const [filter, setFilter] = useState('PENDING')
  const [resetMsg, setResetMsg] = useState('')
  const recs = useApi(withContext('/api/recommendations', facility), [refreshKey])
  const audit = useApi('/api/audit', [refreshKey])
  const rows = (recs.data?.rows || []).filter((r) => filter === 'ALL' || r.status === filter)
  const reset = async () => {
    try {
      await api('/api/reset', { method: 'POST' })
      setResetMsg('')
      onChange('Demo data regenerated and all decisions cleared.')
    } catch (e) {
      setResetMsg(`Reset failed: ${e.message}`)
    }
  }
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Decision intelligence & audit trail</h1>
          <p className="muted">
            Every recommendation answers what, why, who, what to do, what happens otherwise and the expected impact,
            using only computed values. Approving applies the action to the simulated stock and re-runs the pipeline.
          </p>
        </div>
        <Provenance meta={recs.meta} />
      </div>
      <div className="grid-2-1">
        <section aria-label="Recommendations">
          <h2 className="sr-only">Recommendations</h2>
          <Segmented
            label="Filter recommendations by status"
            value={filter}
            onChange={setFilter}
            options={FILTERS.map((f) => ({ value: f, label: f.charAt(0) + f.slice(1).toLowerCase() }))}
          />
          <DataState
            loading={recs.loading}
            error={recs.error}
            reload={recs.reload}
            empty={!rows.length}
            emptyText={`No ${filter.toLowerCase()} recommendations for this view.`}
          >
            {rows.map((r) => (
              <RecommendationCard key={r.id} rec={r} onDecided={onChange} facility={facility} />
            ))}
          </DataState>
        </section>
        <Card
          title="Audit trail"
          icon={History}
          action={
            <button type="button" className="btn ghost" onClick={reset}>
              <RotateCcw size={14} aria-hidden="true" /> Reset demo
            </button>
          }
        >
          <p className="sr-only" role="status">
            {resetMsg}
          </p>
          <DataState
            loading={audit.loading}
            error={audit.error}
            reload={audit.reload}
            empty={!audit.data?.rows?.length}
          >
            <div className="audit-wrap" tabIndex={0} role="region" aria-label="Audit events, newest first, scrollable">
              <ol className="audit">
                {audit.data?.rows.map((e) => (
                  <li key={e.id}>
                    <div>
                      <Badge tone={TONE[e.event]}>{e.event}</Badge>{' '}
                      <span className="muted small">
                        <time dateTime={e.at}>{e.at.replace('T', ' ')}</time> · {e.actor}
                      </span>
                    </div>
                    <p className="small">
                      <strong>{e.recommendation_id}</strong>: {e.note}
                    </p>
                  </li>
                ))}
              </ol>
            </div>
          </DataState>
        </Card>
      </div>
    </>
  )
}

Decisions.propTypes = pagePropTypes
