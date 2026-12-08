import { describe, expect, it, vi } from 'vitest'
import { api, inr, num, pct, riskLevel, riskWord, withContext } from '../api'

describe('formatting helpers', () => {
  it('formats probabilities, rupees and numbers', () => {
    expect(pct(0.784)).toBe('78%')
    expect(pct(null)).toBe('–')
    expect(inr(1590.4)).toBe('₹1,590')
    expect(num(12345.678, 1)).toBe('12,345.7')
  })

  it('classifies risk by colour band and by words', () => {
    expect(riskLevel(0.9)).toBe('critical')
    expect(riskLevel(0.3)).toBe('warning')
    expect(riskLevel(0.05)).toBe('ok')
    expect(riskWord(0.9)).toBe('high risk')
  })

  it('adds the facility context to any path, safely encoded', () => {
    expect(withContext('/api/overview', '')).toBe('/api/overview')
    expect(withContext('/api/overview', 'PHC-3')).toBe('/api/overview?facility=PHC-3')
    expect(withContext('/api/risk?horizon=7', 'PHC-3')).toBe('/api/risk?horizon=7&facility=PHC-3')
    expect(withContext('/api/x', 'A&B')).toBe('/api/x?facility=A%26B')
  })
})

describe('api()', () => {
  it('returns JSON on success and throws the server message on failure', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce({ ok: true, json: async () => ({ data: 1 }) })
      .mockResolvedValueOnce({
        ok: false,
        status: 403,
        statusText: 'Forbidden',
        json: async () => ({ detail: 'Not yours' }),
      })
    await expect(api('/api/x')).resolves.toEqual({ data: 1 })
    await expect(api('/api/x')).rejects.toThrow('403: Not yours')
  })

  it('never shows raw validation objects to users', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: false,
      status: 422,
      statusText: 'Unprocessable',
      json: async () => ({ detail: [{ loc: ['body'], msg: 'bad' }] }),
    })
    await expect(api('/api/x')).rejects.toThrow('422: The request was not valid.')
  })
})
