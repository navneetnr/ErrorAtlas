import { ArrowUpRight, CircleAlert } from 'lucide-react'

const statusClass = value => `pill ${value || 'unknown'}`
export default function ErrorTable({ rows = [], onSelect, compact = false }) {
  if (!rows.length) return <div className="empty-inline"><CircleAlert size={17} /><span>No analyzed findings to display yet.</span></div>
  return <div className="table-wrap"><table><thead><tr><th>Error</th><th>Language</th><th>Location</th><th>Classification</th><th>Priority</th><th /></tr></thead>
    <tbody>{rows.slice(0, compact ? 6 : 200).map((error, index) => <tr key={error.error_id || `${error.analysis_id}-${index}`} onClick={() => onSelect?.(error)}>
      <td><strong>{error.exception_name || error.name || 'Error pattern'}</strong><small>{error.category || error.type || 'finding'}</small></td>
      <td><span className="language-tag">{error.language || 'Python'}</span></td>
      <td className="mono">{error.file || error.files?.[0] || '—'}{error.line ? `:${error.line}` : ''}</td>
      <td><span className={statusClass(error.documentation_status)}>{error.documentation_status || 'unknown'}</span></td>
      <td>{error.demand_score == null ? <span className="muted">Not scored</span> : <strong>{Number(error.demand_score).toFixed(0)}<small>/100</small></strong>}</td>
      <td><ArrowUpRight size={15} className="table-arrow" /></td>
    </tr>)}</tbody></table></div>
}
