import { useState } from 'react'
import { Activity, ArrowRightLeft, Brain, FlaskConical, LayoutDashboard, ShoppingCart } from 'lucide-react'
import Overview from './pages/Overview'
import Risk from './pages/Risk'
import Redistribution from './pages/Redistribution'
import Procurement from './pages/Procurement'
import Simulator from './pages/Simulator'
import Decisions from './pages/Decisions'

const PAGES = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard, el: Overview },
  { id: 'risk', label: 'Risk & Expiry', icon: Activity, el: Risk },
  { id: 'redistribution', label: 'Redistribution', icon: ArrowRightLeft, el: Redistribution },
  { id: 'procurement', label: 'Procurement', icon: ShoppingCart, el: Procurement },
  { id: 'simulator', label: 'Crisis Simulator', icon: FlaskConical, el: Simulator },
  { id: 'decisions', label: 'Decisions & Audit', icon: Brain, el: Decisions },
]

export default function App() {
  const [page, setPage] = useState('overview')
  const [refreshKey, setRefreshKey] = useState(0)
  const Page = PAGES.find((p) => p.id === page).el
  return (
    <div className="app">
      <aside className="side">
        <div className="brand">
          <div className="logo">✚</div>
          <div><div className="name">MedSupply</div><div className="tag">Predict · Plan · Prevent</div></div>
        </div>
        <nav>
          {PAGES.map((p) => (
            <button key={p.id} className={page === p.id ? 'on' : ''} onClick={() => setPage(p.id)}>
              <p.icon size={17} /> {p.label}
            </button>
          ))}
        </nav>
        <div className="side-note">Navgarh district (fictional) · 9 facilities · 12 essential medicines</div>
      </aside>
      <main>
        <Page go={setPage} refreshKey={refreshKey} onChange={() => setRefreshKey((k) => k + 1)} />
        <footer className="disclaimer">Decision-support prototype on simulated data. Not clinically validated. All impact figures are simulated estimates.</footer>
      </main>
    </div>
  )
}
