import PropTypes from 'prop-types'
import { useId, useState } from 'react'
import { ArrowRightLeft, Check, Clock, PackagePlus, ShieldAlert, UserRound, X } from 'lucide-react'
import { api, inr } from '../api'
import { recommendationShape } from '../propShapes'
import { Badge, BeforeAfter } from './ui'

const TYPE = {
  TRANSFER: { icon: ArrowRightLeft, label: 'Redistribution', tone: 'info' },
  EMERGENCY_PROCURE: { icon: PackagePlus, label: 'Emergency procurement', tone: 'warning' },
  EXPIRY_ACTION: { icon: Clock, label: 'Expiry action', tone: 'muted' },
}

/** One recommendation with its six-question explanation and approve / reject actions. */
export default function RecommendationCard({ rec, onDecided, facility = '', compact = false }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)
  const titleId = useId()
  const t = TYPE[rec.type] || TYPE.TRANSFER
  const decide = async (decision) => {
    setBusy(true)
    setError(null)
    try {
      const j = await api(`/api/recommendations/${encodeURIComponent(rec.id)}/decision`, {
        method: 'POST',
        body: facility ? { decision, facility } : { decision },
      })
      setResult(j.data)
      const message =
        decision === 'approve'
          ? `Approved: ${rec.title}. ${j.data.outcome?.summary ?? ''}`
          : `Rejected: ${rec.title}. Logged in the audit trail.`
      onDecided && onDecided(message.trim())
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }
  const imp = rec.impact || {}
  return (
    <article className={`rec rec-${rec.type.toLowerCase()}`} aria-labelledby={titleId}>
      <div className="rec-head">
        <Badge tone={t.tone}>
          <t.icon size={12} aria-hidden="true" /> {t.label}
        </Badge>
        <Badge tone={rec.priority === 1 ? 'critical' : 'muted'}>Priority {rec.priority}</Badge>
        {rec.status !== 'PENDING' && <Badge tone={rec.status === 'APPROVED' ? 'ok' : 'muted'}>{rec.status}</Badge>}
      </div>
      <h3 id={titleId}>{rec.title}</h3>
      {rec.your_action && (
        <p className="your-action">
          <UserRound size={14} aria-hidden="true" /> <strong>Your next step:</strong> {rec.your_action}
        </p>
      )}
      {!compact && (
        <dl className="six">
          <dt>What is happening</dt>
          <dd>{rec.what}</dd>
          <dt>Why</dt>
          <dd>
            <ul>
              {rec.why.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </dd>
          <dt>Affected</dt>
          <dd>{rec.affected.join(' · ')}</dd>
          <dt>Recommended action</dt>
          <dd>{rec.action}</dd>
          <dt>If no action</dt>
          <dd>{rec.if_no_action}</dd>
          <dt>Constraints</dt>
          <dd className="constraint">
            <ShieldAlert size={13} aria-hidden="true" /> {rec.constraints}
          </dd>
        </dl>
      )}
      {compact && <p className="muted small">{rec.what}</p>}
      {rec.type === 'TRANSFER' && !compact && (
        <div className="impact">
          <BeforeAfter
            label="Recipient P(stockout ≤ 7 days)"
            before={imp.recipient_p7[0]}
            after={imp.recipient_p7[1]}
          />
          <BeforeAfter
            label="Recipient P(stockout ≤ 30 days)"
            before={imp.recipient_p30[0]}
            after={imp.recipient_p30[1]}
          />
          <BeforeAfter
            label="Donor P(stockout ≤ 14 days, reserve window)"
            before={imp.donor_p14[0]}
            after={imp.donor_p14[1]}
          />
          <dl className="impact-stats">
            <div>
              <dt>Waste avoided</dt>
              <dd>
                {imp.waste_avoided_units} units · {inr(imp.waste_avoided_value)}
              </dd>
            </div>
            <div>
              <dt>Transfer cost</dt>
              <dd>{inr(imp.transfer_cost)}</dd>
            </div>
          </dl>
        </div>
      )}
      {rec.type === 'EMERGENCY_PROCURE' && !compact && (
        <dl className="impact-stats">
          <div>
            <dt>Order cost</dt>
            <dd>{inr(imp.order_cost)}</dd>
          </div>
          <div>
            <dt>Emergency premium</dt>
            <dd>{inr(imp.premium)}</dd>
          </div>
        </dl>
      )}
      <div className="rec-foot">
        <span className="engine">{rec.engine}</span>
        {rec.status === 'PENDING' && !result && (
          <div className="actions">
            <button
              type="button"
              className="btn ghost"
              disabled={busy}
              onClick={() => decide('reject')}
              aria-label={`Reject: ${rec.title}`}
            >
              <X size={14} aria-hidden="true" /> Reject
            </button>
            <button
              type="button"
              className="btn primary"
              disabled={busy}
              aria-busy={busy}
              onClick={() => decide('approve')}
              aria-label={`Approve: ${rec.title}`}
            >
              <Check size={14} aria-hidden="true" /> {busy ? 'Applying…' : 'Approve'}
            </button>
          </div>
        )}
      </div>
      <div aria-live="polite">
        {result?.outcome && (
          <p className="outcome">
            <Check size={14} aria-hidden="true" /> {result.outcome.summary}
          </p>
        )}
        {result && !result.outcome && <p className="outcome muted">Rejected and logged in the audit trail.</p>}
      </div>
      {error && (
        <p className="state error small" role="alert">
          {error}
        </p>
      )}
    </article>
  )
}

RecommendationCard.propTypes = {
  rec: recommendationShape.isRequired,
  onDecided: PropTypes.func,
  facility: PropTypes.string,
  compact: PropTypes.bool,
}
