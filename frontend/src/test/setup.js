import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  window.location.hash = ''
})

// jsdom has no layout engine; Recharts' ResponsiveContainer only needs these to exist.
globalThis.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
}

// axe-core probes canvas for icon fonts; jsdom has no canvas, so answer "not available" quietly.
HTMLCanvasElement.prototype.getContext = () => null

// A prop-type mismatch between a component and the data it receives fails the test instead of only logging.
const logError = console.error
console.error = (...args) => {
  if (typeof args[0] === 'string' && /Failed (%s|prop) type/.test(args[0])) {
    throw new Error(`Prop type check failed: ${args.slice(1).join(' ')}`)
  }
  logError(...args)
}
