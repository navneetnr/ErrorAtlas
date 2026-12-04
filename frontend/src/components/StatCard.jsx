import { ArrowUpRight } from 'lucide-react'

export default function StatCard({ label, value, detail, icon: Icon, tone = 'blue' }) {
  return <article className="stat-card">
    <div className={`stat-icon ${tone}`}><Icon size={18} /></div>
    <div className="stat-label">{label}</div>
    <div className="stat-value">{value ?? '—'}</div>
    <div className="stat-detail">{detail}<ArrowUpRight size={13} /></div>
  </article>
}
