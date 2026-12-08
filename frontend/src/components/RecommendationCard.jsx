import { useState } from 'react'
import { ArrowRightLeft, Check, Clock, PackagePlus, ShieldAlert, X } from 'lucide-react'
import { api, inr } from '../api'
import { Badge, BeforeAfter } from './ui'

const TYPE = {
  TRANSFER: { icon: ArrowRightLeft, label: 'Redistribution', tone: 'info' },
  EMERGENCY_PROCURE: { icon: PackagePlus, label: 'Emergency procurement', tone: 'warning' },
  EXPIRY_ACTION: { icon: Clock, label: 'Expiry action', tone: 'muted' },
}

export default function RecommendationCard({ rec, onDecided, compact = false }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)
  const t = TYPE[rec.type] || TYPE.TRANSFER
  const decide = async (decision) => {
    setBusy(true); setError(null)
    try {
      const j = await api(`/api/recommendations/${rec.id}/decision`, { method: 'POST', body: { decision } })
      setResult(j.data)
      onDecided && onDecided()
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  const imp = rec.impact || {}
  return (
    <article className={`rec rec-${rec.type.toLowerCase()}`}>
      <header className="rec-head">
        <Badge tone={t.tone}><t.icon size={12} /> {t.label}</Badge>
        <Badge tone={rec.priority === 1 ? 'critical' : 'muted'}>Priority {rec.priority}</Badge>
        {rec.status !== 'PENDING' && <Badge tone={rec.status === 'APPROVED' ? 'ok' : 'muted'}>{rec.status}</Badge>}
      </header>
      <h4>{rec.title}</h4>
      {!compact && (
        <dl className="six">
          <dt>What is happening</dt><dd>{rec.what}</dd>
          <dt>Why</dt><dd><ul>{rec.why.map((w, i) => <li key={i}>{w}</li>)}</ul></dd>
          <dt>Affected</dt><dd>{rec.affected.join(' · ')}</dd>
          <dt>Recommended action</dt><dd>{rec.action}</dd>
          <dt>If no action</dt><dd>{rec.if_no_action}</dd>
          <dt>Constraints</dt><dd className="constraint"><ShieldAlert size={13} /> {rec.constraints}</dd>
        </dl>
      )}
      {compact && <p className="muted small">{rec.what}</p>}
      {rec.type === 'TRANSFER' && !compact && (
        <div className="impact">
          <BeforeAfter label="Recipient P(stockout ≤ 7 days)" before={imp.recipient_p7[0]} after={imp.recipient_p7[1]} />
          <BeforeAfter label="Recipient P(stockout ≤ 30 days)" before={imp.recipient_p30[0]} after={imp.recipient_p30[1]} />
          <BeforeAfter label="Donor P(stockout ≤ 14 days, reserve window)" before={imp.donor_p14[0]} after={imp.donor_p14[1]} />
          <div className="impact-stats">
            <div><span>Waste avoided</span><b>{imp.waste_avoided_units} units · {inr(imp.waste_avoided_value)}</b></div>
            <div><span>Transfer cost</span><b>{inr(imp.transfer_cost)}</b></div>
          </div>
        </div>
      )}
      {rec.type === 'EMERGENCY_PROCURE' && !compact && (
        <div className="impact-stats"><div><span>Order cost</span><b>{inr(imp.order_cost)}</b></div>
          <div><span>Emergency premium</span><b>{inr(imp.premium)}</b></div></div>
      )}
      <footer className="rec-foot">
        <span className="engine">{rec.engine}</span>
        {rec.status === 'PENDING' && !result && (
          <div className="actions">
            <button className="btn ghost" disabled={busy} onClick={() => decide('reject')}><X size={14} /> Reject</button>
            <button className="btn primary" disabled={busy} onClick={() => decide('approve')}><Check size={14} /> {busy ? 'Applying…' : 'Approve'}</button>
          </div>
        )}
      </footer>
      {result?.outcome && <div className="outcome"><Check size={14} /> {result.outcome.summary}</div>}
      {result && !result.outcome && <div className="outcome muted">Rejected and logged in the audit trail.</div>}
      {error && <div className="state error small">{error}</div>}
    </article>
  )
}
