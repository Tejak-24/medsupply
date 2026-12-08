import { AlertTriangle, Inbox, Loader2, RefreshCw } from 'lucide-react'
import { pct, riskLevel } from '../api'

export function Card({ title, icon: Icon, action, children, className = '' }) {
  return (
    <section className={`card ${className}`}>
      {(title || action) && (
        <header className="card-head">
          <h3>{Icon && <Icon size={16} />} {title}</h3>
          {action}
        </header>
      )}
      {children}
    </section>
  )
}

export function DataState({ loading, error, empty, reload, children, emptyText = 'Nothing to show.' }) {
  if (loading) return <div className="state"><Loader2 className="spin" size={18} /> Running the pipeline…</div>
  if (error)
    return (
      <div className="state error">
        <AlertTriangle size={18} /> Could not load data ({error}). Is the backend running on port 8000?
        {reload && <button className="btn ghost" onClick={reload}><RefreshCw size={14} /> Retry</button>}
      </div>
    )
  if (empty) return <div className="state"><Inbox size={18} /> {emptyText}</div>
  return children
}

export function Kpi({ icon: Icon, label, value, sub, tone = 'info' }) {
  return (
    <div className={`kpi tone-${tone}`}>
      <div className="kpi-icon"><Icon size={22} /></div>
      <div>
        <div className="kpi-label">{label}</div>
        <div className="kpi-value">{value}</div>
        {sub && <div className="kpi-sub">{sub}</div>}
      </div>
    </div>
  )
}

export function Badge({ children, tone = 'info' }) {
  return <span className={`badge tone-${tone}`}>{children}</span>
}

export function RiskPill({ p }) {
  return <span className={`pill ${riskLevel(p)}`}>{pct(p)}</span>
}

export function BeforeAfter({ label, before, after }) {
  return (
    <div className="ba">
      <div className="ba-label">{label}</div>
      <div className="ba-row">
        <span className="ba-tag">Before</span>
        <div className="ba-track"><div className={`ba-fill ${riskLevel(before)}`} style={{ width: `${before * 100}%` }} /></div>
        <span className="ba-val">{pct(before)}</span>
      </div>
      <div className="ba-row">
        <span className="ba-tag">After</span>
        <div className="ba-track"><div className={`ba-fill ${riskLevel(after)}`} style={{ width: `${Math.max(after * 100, 0.5)}%` }} /></div>
        <span className="ba-val">{pct(after)}</span>
      </div>
    </div>
  )
}

export function Provenance({ meta }) {
  if (!meta) return null
  return (
    <div className="prov">
      Run #{meta.run_id} · {meta.scenario} · as of {meta.as_of} · computed {meta.generated_at?.replace('T', ' ')}
    </div>
  )
}
