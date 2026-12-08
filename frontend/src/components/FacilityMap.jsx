import { riskLevel } from '../api'

const COLORS = { critical: '#ff5470', warning: '#ffb020', ok: '#22d3a6' }

// Plain SVG projection of facility lat/lon: works offline during a live demo.
export default function FacilityMap({ facilities = [], routes = [], height = 300 }) {
  if (!facilities.length) return null
  const lats = facilities.map((f) => f.lat)
  const lons = facilities.map((f) => f.lon)
  const [minLat, maxLat, minLon, maxLon] = [Math.min(...lats), Math.max(...lats), Math.min(...lons), Math.max(...lons)]
  const W = 560, H = height, pad = 46
  const x = (lon) => pad + ((lon - minLon) / (maxLon - minLon || 1)) * (W - 2 * pad)
  const y = (lat) => H - pad - ((lat - minLat) / (maxLat - minLat || 1)) * (H - 2 * pad)
  const byId = Object.fromEntries(facilities.map((f) => [f.id, f]))
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="map" role="img" aria-label="Facility network map">
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" fill="#38bdf8" />
        </marker>
      </defs>
      {facilities.map((a) =>
        facilities.filter((b) => b.id > a.id).map((b) => (
          <line key={`${a.id}-${b.id}`} x1={x(a.lon)} y1={y(a.lat)} x2={x(b.lon)} y2={y(b.lat)} className="map-edge" />
        )))}
      {routes.map((r, i) => {
        const a = byId[r.from_id], b = byId[r.to_id]
        if (!a || !b) return null
        const mx = (x(a.lon) + x(b.lon)) / 2, my = (y(a.lat) + y(b.lat)) / 2 - 30
        return (
          <g key={i}>
            <path d={`M${x(a.lon)} ${y(a.lat)} Q${mx} ${my} ${x(b.lon)} ${y(b.lat)}`} className="map-route" markerEnd="url(#arrow)" />
            <text x={mx} y={my + 10} className="map-route-label">{r.quantity} units</text>
          </g>
        )
      })}
      {facilities.map((f) => {
        const lvl = f.type === 'WAREHOUSE' ? 'ok' : riskLevel(f.max_p7)
        const r = f.type === 'WAREHOUSE' ? 9 : f.type === 'DISTRICT_HOSPITAL' ? 9 : f.type === 'CHC' ? 7 : 6
        return (
          <g key={f.id}>
            {lvl === 'critical' && <circle cx={x(f.lon)} cy={y(f.lat)} r={r + 8} fill={COLORS.critical} opacity="0.18" className="pulse" />}
            <circle cx={x(f.lon)} cy={y(f.lat)} r={r} fill={COLORS[lvl]} stroke="#0b1530" strokeWidth="2" />
            {f.type === 'WAREHOUSE' && <rect x={x(f.lon) - 3} y={y(f.lat) - 3} width="6" height="6" fill="#0b1530" />}
            <text x={x(f.lon)} y={y(f.lat) - r - 6} className="map-label">{f.code}</text>
            {f.at_risk > 0 && <text x={x(f.lon)} y={y(f.lat) + r + 14} className="map-tag critical">At risk ({f.at_risk})</text>}
            {f.donor_units > 0 && <text x={x(f.lon)} y={y(f.lat) + r + 14} className="map-tag ok">Surplus → {f.donor_units}</text>}
          </g>
        )
      })}
    </svg>
  )
}
