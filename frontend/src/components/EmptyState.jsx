import { Activity } from 'lucide-react'

export default function EmptyState({ title, detail }) {
  return <div className="empty-chart" role="status">
    <Activity size={20} aria-hidden="true" />
    <strong>{title}</strong>
    {detail && <span>{detail}</span>}
  </div>
}
