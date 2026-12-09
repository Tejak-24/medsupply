import PropTypes from 'prop-types'
import { useId } from 'react'
import { AlertTriangle, Inbox, Loader2, RefreshCw } from 'lucide-react'
import { pct, riskLevel, riskWord } from '../api'
import { metaShape } from '../propShapes'

/** Text only screen-reader users hear. */
export function SrOnly({ children, as: Tag = 'span', ...rest }) {
  return (
    <Tag className="sr-only" {...rest}>
      {children}
    </Tag>
  )
}

/** A titled region. The title is a level-2 heading and labels the region for assistive technology. */
export function Card({ title, icon: Icon, action, children, className = '' }) {
  const id = useId()
  return (
    <section className={`card ${className}`} aria-labelledby={title ? id : undefined}>
      {(title || action) && (
        <div className="card-head">
          {title && (
            <h2 id={id}>
              {Icon && <Icon size={16} aria-hidden="true" />} {title}
            </h2>
          )}
          {action}
        </div>
      )}
      {children}
    </section>
  )
}

/** Loading, error and empty states, announced politely (errors assertively) to screen readers. */
export function DataState({ loading, error, empty, reload, children, emptyText = 'Nothing to show.' }) {
  if (loading)
    return (
      <div className="state" role="status" aria-live="polite">
        <Loader2 className="spin" size={18} aria-hidden="true" /> Running the pipeline… the first load can take up to a
        minute.
      </div>
    )
  if (error)
    return (
      <div className="state error" role="alert">
        <AlertTriangle size={18} aria-hidden="true" /> Could not load data ({error}).
        {reload && (
          <button type="button" className="btn ghost" onClick={reload}>
            <RefreshCw size={14} aria-hidden="true" /> Retry
          </button>
        )}
      </div>
    )
  if (empty)
    return (
      <div className="state" role="status">
        <Inbox size={18} aria-hidden="true" /> {emptyText}
      </div>
    )
  return children
}

export function Kpi({ icon: Icon, label, value, sub, tone = 'info' }) {
  return (
    <div className={`kpi tone-${tone}`}>
      <div className="kpi-icon" aria-hidden="true">
        <Icon size={22} />
      </div>
      <dl>
        <dt className="kpi-label">{label}</dt>
        <dd className="kpi-value">{value}</dd>
        {sub && <dd className="kpi-sub">{sub}</dd>}
      </dl>
    </div>
  )
}

export function Badge({ children, tone = 'info' }) {
  return <span className={`badge tone-${tone}`}>{children}</span>
}

/** A probability shown as text plus colour, never colour alone. */
export function RiskPill({ p }) {
  return (
    <span className={`pill ${riskLevel(p)}`}>
      {pct(p)}
      <SrOnly>, {riskWord(p)}</SrOnly>
    </span>
  )
}

/** Before/after bars. The bars are decorative; the numbers are read out as text. */
export function BeforeAfter({ label, before, after }) {
  return (
    <div className="ba" role="group" aria-label={`${label}: before ${pct(before)}, after ${pct(after)}`}>
      <div className="ba-label" aria-hidden="true">
        {label}
      </div>
      {[
        ['Before', before],
        ['After', after],
      ].map(([tag, v]) => (
        <div className="ba-row" key={tag} aria-hidden="true">
          <span className="ba-tag">{tag}</span>
          <div className="ba-track">
            <div className={`ba-fill ${riskLevel(v)}`} style={{ width: `${Math.max(v * 100, 0.5)}%` }} />
          </div>
          <span className="ba-val">{pct(v)}</span>
        </div>
      ))}
    </div>
  )
}

export function Provenance({ meta }) {
  if (!meta) return null
  return (
    <p className="prov">
      Run #{meta.run_id} · {meta.scenario} · data as of {meta.as_of}
      {meta.context?.label ? ` · ${meta.context.label}` : ''}
    </p>
  )
}

/** Accessible segmented control (a group of toggle buttons). */
export function Segmented({ label, options, value, onChange }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          className={o.value === value ? 'on' : ''}
          onClick={() => onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

/**
 * A data table with a caption (visible or screen-reader only) and column headers.
 * By default it sits in its own keyboard-focusable scroll area so it never breaks the layout on small screens;
 * pass `wrap={false}` when the table is already inside a scrollable region.
 */
export function Table({ caption, captionHidden = true, columns, children, className = '', wrap = true }) {
  const table = (
    <table className={`tbl ${className}`}>
      <caption className={captionHidden ? 'sr-only' : 'tbl-caption'}>{caption}</caption>
      <thead>
        <tr>
          {columns.map((c) => (
            <th key={c} scope="col">
              {c}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>{children}</tbody>
    </table>
  )
  if (!wrap) return table
  return (
    <div className="tbl-wrap" role="region" aria-label={`${caption} (scrollable)`} tabIndex={0}>
      {table}
    </div>
  )
}

const tone = PropTypes.oneOf(['info', 'critical', 'warning', 'ok', 'muted'])

SrOnly.propTypes = { children: PropTypes.node, as: PropTypes.elementType }
Card.propTypes = {
  title: PropTypes.node.isRequired,
  icon: PropTypes.elementType,
  action: PropTypes.node,
  children: PropTypes.node,
  className: PropTypes.string,
}
DataState.propTypes = {
  loading: PropTypes.bool,
  error: PropTypes.string,
  empty: PropTypes.bool,
  reload: PropTypes.func,
  children: PropTypes.node,
  emptyText: PropTypes.string,
}
Kpi.propTypes = {
  icon: PropTypes.elementType.isRequired,
  label: PropTypes.string.isRequired,
  value: PropTypes.node,
  sub: PropTypes.node,
  tone,
}
Badge.propTypes = { children: PropTypes.node, tone }
RiskPill.propTypes = { p: PropTypes.number }
BeforeAfter.propTypes = { label: PropTypes.string.isRequired, before: PropTypes.number, after: PropTypes.number }
Provenance.propTypes = { meta: metaShape }
Segmented.propTypes = {
  label: PropTypes.string.isRequired,
  options: PropTypes.arrayOf(
    PropTypes.shape({
      value: PropTypes.oneOfType([PropTypes.string, PropTypes.number]).isRequired,
      label: PropTypes.string.isRequired,
    }),
  ).isRequired,
  value: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
  onChange: PropTypes.func.isRequired,
}
Table.propTypes = {
  caption: PropTypes.string.isRequired,
  captionHidden: PropTypes.bool,
  columns: PropTypes.arrayOf(PropTypes.string).isRequired,
  children: PropTypes.node,
  className: PropTypes.string,
  wrap: PropTypes.bool,
}
