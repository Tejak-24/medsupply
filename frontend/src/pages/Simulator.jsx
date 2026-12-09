import { useEffect, useState } from 'react'
import { FlaskConical, Play, Zap } from 'lucide-react'
import { api, useApi } from '../api'
import SimulationResults from '../components/SimulationResults'
import { Card, DataState } from '../components/ui'

const EMPTY = {
  demandMult: 1,
  demandFacility: '',
  demandCategory: '',
  delay: 0,
  lossFrac: 0,
  lossFacility: '',
  closure: '',
}

/** Turn the form controls into the scenario transforms the API expects. */
function buildTransforms(c) {
  const t = []
  if (c.demandMult !== 1)
    t.push({
      type: 'demand',
      multiplier: c.demandMult,
      ...(c.demandFacility && { facility_codes: [c.demandFacility] }),
      ...(c.demandCategory && { categories: [c.demandCategory] }),
    })
  if (c.delay > 0) t.push({ type: 'supplier_delay', days: c.delay })
  if (c.lossFrac > 0)
    t.push({ type: 'stock_loss', fraction: c.lossFrac, ...(c.lossFacility && { facility_codes: [c.lossFacility] }) })
  if (c.closure) t.push({ type: 'closure', facility_code: c.closure })
  return t
}

export default function Simulator() {
  const presets = useApi('/api/scenarios/presets')
  const meta = useApi('/api/meta')
  const [preset, setPreset] = useState('')
  const [c, setC] = useState(EMPTY)
  const [res, setRes] = useState({ loading: false, error: null, data: null })
  const set = (k) => (e) => setC({ ...c, [k]: e.target.type === 'range' ? Number(e.target.value) : e.target.value })
  const custom = buildTransforms(c)

  const run = async (name, transforms) => {
    setRes({ loading: true, error: null, data: null })
    try {
      const j = await api('/api/simulate', { method: 'POST', body: { name, transforms } })
      setRes({ loading: false, error: null, data: j.data })
    } catch (e) {
      setRes({ loading: false, error: e.message, data: null })
    }
  }
  useEffect(() => {
    if (presets.data && !res.data && !res.loading) {
      const p = presets.data.rows[0]
      setPreset(p.id)
      run(p.name, p.transforms)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presets.data])

  const facs = meta.data?.facilities?.filter((f) => f.type !== 'WAREHOUSE') || []
  const cats = [...new Set(meta.data?.medicines?.map((m) => m.category) || [])]
  const facilityOptions = facs.map((f) => (
    <option key={f.code} value={f.code}>
      {f.code} · {f.name}
    </option>
  ))
  return (
    <>
      <div className="page-head">
        <div>
          <h1>What-if crisis simulator</h1>
          <p className="muted">
            Each run re-executes the full pipeline on a modified copy of the data, then scores four responses on the
            same 1,000 demand paths per item over a 14-day crisis window.
          </p>
        </div>
      </div>
      <div className="grid-1-2">
        <div>
          <Card title="Crisis presets" icon={Zap}>
            <DataState loading={presets.loading} error={presets.error} reload={presets.reload}>
              <div className="presets" role="group" aria-label="Crisis presets">
                {presets.data?.rows.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    className={`preset ${preset === p.id ? 'on' : ''}`}
                    aria-pressed={preset === p.id}
                    disabled={res.loading}
                    onClick={() => {
                      setPreset(p.id)
                      run(p.name, p.transforms)
                    }}
                  >
                    {p.name}
                  </button>
                ))}
              </div>
            </DataState>
          </Card>
          <Card title="Build your own scenario" icon={FlaskConical}>
            <form
              className="form"
              onSubmit={(e) => {
                e.preventDefault()
                setPreset('')
                run('Custom scenario', custom)
              }}
            >
              <fieldset>
                <legend>Demand change</legend>
                <label htmlFor="sim-demand">
                  Demand multiplier <output htmlFor="sim-demand">{c.demandMult.toFixed(1)}×</output>
                </label>
                <input
                  id="sim-demand"
                  type="range"
                  min="0.5"
                  max="3"
                  step="0.1"
                  value={c.demandMult}
                  onChange={set('demandMult')}
                  aria-valuetext={`${c.demandMult.toFixed(1)} times normal demand`}
                />
                <div className="row2">
                  <div>
                    <label htmlFor="sim-demand-fac">Facility</label>
                    <select id="sim-demand-fac" value={c.demandFacility} onChange={set('demandFacility')}>
                      <option value="">All facilities</option>
                      {facilityOptions}
                    </select>
                  </div>
                  <div>
                    <label htmlFor="sim-demand-cat">Medicine category</label>
                    <select id="sim-demand-cat" value={c.demandCategory} onChange={set('demandCategory')}>
                      <option value="">All categories</option>
                      {cats.map((x) => (
                        <option key={x}>{x}</option>
                      ))}
                    </select>
                  </div>
                </div>
              </fieldset>
              <fieldset>
                <legend>Supply disruption</legend>
                <label htmlFor="sim-delay">
                  Supplier delay <output htmlFor="sim-delay">{c.delay} days</output>
                </label>
                <input
                  id="sim-delay"
                  type="range"
                  min="0"
                  max="20"
                  value={c.delay}
                  onChange={set('delay')}
                  aria-valuetext={`${c.delay} days`}
                />
                <label htmlFor="sim-loss">
                  Inventory loss <output htmlFor="sim-loss">{Math.round(c.lossFrac * 100)}%</output>
                </label>
                <input
                  id="sim-loss"
                  type="range"
                  min="0"
                  max="1"
                  step="0.05"
                  value={c.lossFrac}
                  onChange={set('lossFrac')}
                  aria-valuetext={`${Math.round(c.lossFrac * 100)} percent`}
                />
                <label htmlFor="sim-loss-fac">Where the loss happens</label>
                <select id="sim-loss-fac" value={c.lossFacility} onChange={set('lossFacility')}>
                  <option value="">All facilities</option>
                  {facilityOptions}
                </select>
                <label htmlFor="sim-closure">Temporary closure</label>
                <select id="sim-closure" value={c.closure} onChange={set('closure')}>
                  <option value="">No closure</option>
                  {facilityOptions}
                </select>
              </fieldset>
              <div className="row2">
                <button type="button" className="btn ghost" onClick={() => setC(EMPTY)}>
                  Reset controls
                </button>
                <button
                  type="submit"
                  className="btn primary"
                  disabled={res.loading || custom.length === 0}
                  aria-describedby="sim-hint"
                >
                  <Play size={14} aria-hidden="true" /> Run scenario
                </button>
              </div>
              <p id="sim-hint" className="muted small">
                {custom.length === 0
                  ? 'Change at least one control to run a custom scenario.'
                  : `${custom.length} change(s) ready to run.`}
              </p>
            </form>
          </Card>
        </div>
        <section aria-label="Simulation results" aria-busy={res.loading}>
          <h2 className="sr-only">Simulation results</h2>
          <DataState
            loading={res.loading}
            error={res.error}
            empty={!res.data}
            emptyText="Pick a preset or build a scenario."
          >
            {res.data && <SimulationResults result={res.data} />}
          </DataState>
        </section>
      </div>
    </>
  )
}
