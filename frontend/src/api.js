import { useCallback, useEffect, useState } from 'react'

const BASE = import.meta.env.VITE_API_URL || ''

/** Fetch JSON from the API; throws an Error with the server's message on failure. */
export async function api(path, options = {}) {
  const res = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const j = await res.json()
      detail = typeof j.detail === 'string' ? j.detail : 'The request was not valid.'
    } catch {
      /* body was not JSON */
    }
    throw new Error(`${res.status}: ${detail}`)
  }
  return res.json()
}

/** Add the user's facility context (if any) to an API path. */
export function withContext(path, facility) {
  if (!facility) return path
  return `${path}${path.includes('?') ? '&' : '?'}facility=${encodeURIComponent(facility)}`
}

/** Load an API path and expose loading / error / data state plus a reload function. */
export function useApi(path, deps = []) {
  const [state, setState] = useState({ loading: true, error: null, data: null, meta: null })
  const load = useCallback(() => {
    // Keep showing the previous data while refreshing, so the page does not flash or lose its place.
    setState((s) => ({ ...s, loading: s.data == null, error: null }))
    api(path)
      .then((j) => setState({ loading: false, error: null, data: j.data, meta: j }))
      .catch((e) => setState({ loading: false, error: e.message, data: null, meta: null }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps])
  useEffect(() => {
    load()
  }, [load])
  return { ...state, reload: load }
}

export const pct = (p) => (p == null ? '–' : `${Math.round(p * 100)}%`)
export const inr = (v) => (v == null ? '–' : `₹${Math.round(v).toLocaleString('en-IN')}`)
export const num = (v, d = 0) => (v == null ? '–' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d }))
export const riskLevel = (p) => (p >= 0.5 ? 'critical' : p >= 0.2 ? 'warning' : 'ok')
export const riskWord = (p) => (p >= 0.5 ? 'high risk' : p >= 0.2 ? 'medium risk' : 'low risk')
