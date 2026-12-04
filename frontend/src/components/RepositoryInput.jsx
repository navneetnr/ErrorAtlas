import { Github, Search } from 'lucide-react'

export default function RepositoryInput({ value, onChange, onSubmit, loading }) {
  return <form className="repo-form" onSubmit={onSubmit}>
    <label htmlFor="repo-url">Public GitHub repository</label>
    <div className="repo-input-row"><Github size={18} /><input id="repo-url" type="url" required value={value} onChange={e => onChange(e.target.value)} placeholder="https://github.com/owner/repository" /><button className="button primary" disabled={loading}><Search size={16} />{loading ? 'Analyzing…' : 'Analyze repository'}</button></div>
    <p>Repository source is cloned for read-only static analysis. Its code is never executed.</p>
  </form>
}
