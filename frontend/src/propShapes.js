/** Prop shapes shared by pages and components, mirroring the API payloads they render. */
import PropTypes from 'prop-types'

/** Props every page receives from the app shell. `facility` is '' for the district view. */
export const pagePropTypes = {
  refreshKey: PropTypes.number.isRequired,
  facility: PropTypes.string.isRequired,
  onChange: PropTypes.func,
  go: PropTypes.func,
}

/** Provenance block returned with every API response. */
export const metaShape = PropTypes.shape({
  run_id: PropTypes.number,
  scenario: PropTypes.string,
  as_of: PropTypes.string,
  context: PropTypes.shape({ label: PropTypes.string }),
})

/** One explained recommendation (transfer, emergency order or expiry action). */
export const recommendationShape = PropTypes.shape({
  id: PropTypes.string.isRequired,
  type: PropTypes.oneOf(['TRANSFER', 'EMERGENCY_PROCURE', 'EXPIRY_ACTION']).isRequired,
  status: PropTypes.oneOf(['PENDING', 'APPROVED', 'REJECTED', 'EXECUTED']).isRequired,
  title: PropTypes.string.isRequired,
  priority: PropTypes.number,
  what: PropTypes.string,
  why: PropTypes.arrayOf(PropTypes.string),
  affected: PropTypes.arrayOf(PropTypes.string),
  action: PropTypes.string,
  your_action: PropTypes.string,
  if_no_action: PropTypes.string,
  impact: PropTypes.object,
  constraints: PropTypes.string,
  engine: PropTypes.string,
})

/** A facility as drawn on the map. */
export const mapFacilityShape = PropTypes.shape({
  id: PropTypes.number.isRequired,
  code: PropTypes.string.isRequired,
  name: PropTypes.string.isRequired,
  type: PropTypes.string.isRequired,
  lat: PropTypes.number.isRequired,
  lon: PropTypes.number.isRequired,
  max_p7: PropTypes.number,
  at_risk: PropTypes.number,
})

/** A proposed transfer route between two facilities. */
export const routeShape = PropTypes.shape({
  from_id: PropTypes.number.isRequired,
  to_id: PropTypes.number.isRequired,
  quantity: PropTypes.number.isRequired,
  medicine_id: PropTypes.number,
})
