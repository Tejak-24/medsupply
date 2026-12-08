import { useCallback, useEffect, useState } from 'react'

const BASE = import.meta.env.VITE_API_URL || ''

export async function api(path, options = {}) {
  const res = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  })
  if (!res.ok) {
    let detail = res.statusText
    try { detail = (await res.json()).detail || detail } catch { /* ignore */ }
    throw new Error(`${res.status}: ${detail}`)
  }
  return res.json()
}

export function useApi(path, deps = []) {
  const [state, setState] = useState({ loading: true, error: null, data: null, meta: null })
  const load = useCallback(() => {
    setState((s) => ({ ...s, loading: true, error: null }))
    api(path)
      .then((j) => setState({ loading: false, error: null, data: j.data, meta: j }))
      .catch((e) => setState({ loading: false, error: e.message, data: null, meta: null }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps])
  useEffect(() => { load() }, [load])
  return { ...state, reload: load }
}

export const pct = (p) => (p == null ? '–' : `${Math.round(p * 100)}%`)
export const inr = (v) => (v == null ? '–' : `₹${Math.round(v).toLocaleString('en-IN')}`)
export const num = (v, d = 0) => (v == null ? '–' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d }))
export const riskLevel = (p) => (p >= 0.5 ? 'critical' : p >= 0.2 ? 'warning' : 'ok')
