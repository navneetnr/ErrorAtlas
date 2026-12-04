import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { Activity, AlertOctagon, AlertTriangle, ArrowRight, BookOpenCheck, Boxes, CircleHelp, FileCode2, Github, ShieldCheck, Siren } from 'lucide-react'
import { Link, Route, Routes, useParams } from 'react-router-dom'
import ErrorTable from './components/ErrorTable.jsx'
import EmptyState from './components/EmptyState.jsx'
import RepositoryInput from './components/RepositoryInput.jsx'
import Sidebar from './components/Sidebar.jsx'
import StatCard from './components/StatCard.jsx'
import { analyzeRepository, errorMessage, getErrors, getOverview, getRepositories, getRepository, getGithubIssues, getGithubDiagnostics, getMlStatus, testGithub } from './services/api.js'

const DashboardCharts = lazy(() => import('./components/DashboardCharts.jsx'))
const dateLabel = value => value ? new Date(value).toLocaleDateString() : '—'
const severityBand = score => Number(score || 0) >= 0.8 ? 'High' : Number(score || 0) >= 0.5 ? 'Medium' : Number(score || 0) > 0 ? 'Low' : 'Unscored'

function Header({ title, subtitle, right }) { return <header className="page-header"><div><div className="eyebrow"><span className="live-dot" /> ERRORATLAS / ANALYSIS</div><h1>{title}</h1><p>{subtitle}</p></div>{right}</header> }
function Panel({ title, subtitle, action, children, className = '' }) { return <section className={`panel ${className}`}><div className="panel-heading"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>{children}</section> }

function Dashboard() {
  const [overview, setOverview] = useState(null)
  const [repositories, setRepositories] = useState([])
  const [error, setError] = useState('')
  useEffect(() => { Promise.all([getOverview(), getRepositories()]).then(([o, r]) => { setOverview(o); setRepositories(r) }).catch(e => setError(errorMessage(e))) }, [])
  const statusData = useMemo(() => overview ? Object.entries(overview.documentation_status || {}).map(([name, value]) => ({ name, value })).filter(x => x.value) : [], [overview])
  const languageData = useMemo(() => overview ? Object.entries(overview.supported_languages || {}).map(([name, value]) => ({ name, value })) : [], [overview])
  const priorityData = useMemo(() => overview ? Object.entries(overview.priority_distribution || {}).map(([name, value]) => ({ name, value })).filter(x => x.value) : [], [overview])
  if (error) return <><Header title="Workspace overview" subtitle="Repository analysis at a glance." /><div className="alert error">{error}</div></>
  if (!overview) return <><Header title="Workspace overview" subtitle="Loading saved repository analyses." /><div className="loading-line">Loading dashboard data…</div></>
  const latest = overview.latest_errors || []
  return <>
    <Header title="Workspace overview" subtitle="A research view of detected errors, documentation gaps, and developer signals." right={<Link to="/analysis" className="button primary"><FileCode2 size={16} />Analyze repository</Link>} />
    <div className="stats-grid">
      <StatCard label="Repositories analyzed" value={overview.repositories_analyzed} detail="Saved analyses" icon={Boxes} />
      <StatCard label="Source files scanned" value={overview.source_files_scanned} detail="Supported files" icon={FileCode2} tone="teal" />
      <StatCard label="Errors detected" value={overview.detected_errors} detail="Aggregated patterns" icon={AlertTriangle} tone="amber" />
      <StatCard label="Undocumented" value={overview.documentation_status?.undocumented ?? 0} detail="Review candidates" icon={BookOpenCheck} tone="rose" />
      <StatCard label="Relevant issues" value={overview.github_relevant_issues} detail={`${overview.github_actual_issues} actual issues fetched`} icon={Github} tone="purple" />
      <StatCard label="High severity evidence" value={overview.high_priority_errors ?? 0} detail="Explicit severe terms (score ≥ 0.8)" icon={Siren} tone="amber" />
    </div>
    {overview.repositories_analyzed === 0 && <div className="welcome-card"><div className="welcome-icon"><Activity size={22} /></div><div><h2>Your analysis workspace is ready</h2><p>Start with a public GitHub repository. Charts and findings will appear here after a real analysis is saved.</p></div><Link className="button secondary" to="/analysis">Start analysis <ArrowRight size={15} /></Link></div>}
    <Suspense fallback={<div className="loading-line">Loading visualizations…</div>}><DashboardCharts statusData={statusData} languageData={languageData} priorityData={priorityData} /></Suspense>
    <div className="content-grid bottom-grid">
      <Panel title="Latest findings" subtitle="Most recent analyzed error patterns" action={<Link to="/errors" className="text-link">View all <ArrowRight size={14} /></Link>}><ErrorTable rows={latest} compact /></Panel>
      <Panel title="Recent analyses" subtitle="Persisted repository runs"><div className="recent-list">{repositories.length ? repositories.slice(0, 6).map(item => <Link to={`/repositories/${item.id}`} className="recent-item" key={item.id}><div className="repo-avatar"><Github size={16} /></div><div><strong>{item.repository_name}</strong><small>{item.repository_url}</small></div><time>{dateLabel(item.analyzed_at)}</time></Link>) : <EmptyState title="No repository analyses saved" detail="Completed runs will appear here." />}</div></Panel>
    </div>
  </>
}

function AnalysisPage({ onAnalyzed }) {
  const [url, setUrl] = useState('')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  async function submit(event) {
    event.preventDefault(); setError(''); setResult(null); setLoading(true)
    try { const data = await analyzeRepository({ repository_url: url, max_issues: 300 }); setResult(data); onAnalyzed(data) }
    catch (err) { setError(errorMessage(err)) }
    finally { setLoading(false) }
  }
  return <>
    <Header title="Analyze repository" subtitle="Run non-executing static analysis against a public GitHub repository." />
    <Panel title="Repository source" subtitle="Enter a repository root URL to begin."><RepositoryInput value={url} onChange={setUrl} onSubmit={submit} loading={loading} />{loading && <div className="progress-box"><span className="spinner" /><div><strong>Analysis in progress</strong><small>Fetching repository, scanning supported sources, matching documentation, and checking GitHub issues.</small></div></div>}{error && <div className="alert error"><AlertOctagon size={17} />{error}</div>}</Panel>
    {result && <><div className="alert success"><ShieldCheck size={17} />Analysis completed and saved. <span className="mono">{result.analysis_id}</span></div>{result.unsupported_languages?.map(language => <div className="alert neutral" key={language}>{language} detected, but analysis is not yet supported.</div>)}{result.warnings?.map((warning,index) => <div className="alert neutral" key={index}>{warning}</div>)}<div className="stats-grid compact-stats"><StatCard label="Source files" value={result.repository?.files_analyzed} detail="Analyzed" icon={FileCode2} /><StatCard label="Languages" value={result.supported_languages?.length || 0} detail={(result.supported_languages || []).join(', ') || 'None detected'} icon={Boxes} tone="teal" /><StatCard label="Detected errors" value={result.error_count} detail="Aggregated patterns" icon={AlertTriangle} tone="amber" /><StatCard label="Relevant issues" value={result.github_issue_stats?.relevant_issues ?? 0} detail={`${result.github_issue_stats?.actual_issues ?? 'Unavailable'} actual issues`} icon={Github} tone="purple" /></div><Panel title="Undocumented findings" subtitle="Each finding includes source evidence and a suggested documentation improvement."><ErrorTable rows={(result.errors || []).filter(e => e.documentation_status !== 'documented')} /></Panel><Panel title="GitHub issue fetch details"><IssueStats stats={result.github_issue_stats} /></Panel></>}
  </>
}

function IssueStats({ stats }) {
  if (!stats) return <p className="muted">Issue metrics are unavailable.</p>
  if (stats.status === 'error') return <div className="alert error">{stats.reason || 'GitHub issue fetch failed.'}</div>
  if (stats.status === 'not_requested') return <div className="alert neutral">{stats.reason}</div>
  return <div className="issue-metrics">{[['API records', stats.total_api_records], ['Actual issues', stats.actual_issues], ['Relevant issues', stats.relevant_issues], ['Pull requests excluded', stats.pull_requests_excluded], ['Duplicates removed', stats.duplicates_removed], ['Unrelated issues', stats.unrelated_issues_filtered], ['Failed requests', stats.failed_requests ?? 0], ['Pages', stats.pages_fetched], ['Rate limit remaining', stats.rate_limit_remaining ?? 'unknown']].map(([label, value]) => <div key={label}><span>{label}</span><strong>{value ?? '—'}</strong></div>)}{stats.status === 'ok' && stats.relevant_issues == null && <p>Relevance is calculated during repository analysis.</p>}{stats.reason && <p>{stats.reason}</p>}</div>
}

function ErrorsPage({ current, initialStatus = '' }) {
  const [rows, setRows] = useState([]); const [language, setLanguage] = useState(''); const [status, setStatus] = useState(initialStatus); const [type, setType] = useState(''); const [severity, setSeverity] = useState(''); const [confidenceMin, setConfidenceMin] = useState(0); const [priorityMin, setPriorityMin] = useState(0); const [sortBy, setSortBy] = useState('demand'); const [error, setError] = useState(''); const [selected, setSelected] = useState(null)
  useEffect(() => { getErrors({ limit: 1000, ...(language ? { language } : {}), ...(status ? { status } : {}) }).then(r => setRows(r.errors)).catch(e => setError(errorMessage(e))) }, [language, status, current])
  const filteredRows = useMemo(() => rows.filter(item => {
    const score=Number(item.severity_score || 0); const band=score>=.8?'high':score>=.5?'medium':score>0?'low':'unscored'
    const confidence=Number(item.confidence_score ?? item.classification_confidence ?? ({high:1,medium:.65,low:.3}[item.confidence] || 0))
    return (!type || (item.category || item.type)===type) && (!severity || band===severity) && confidence>=Number(confidenceMin)/100 && Number(item.demand_score || 0)>=Number(priorityMin)
  }).sort((a,b) => sortBy==='frequency' ? (a.frequency_rank ?? 99999)-(b.frequency_rank ?? 99999) : sortBy==='confidence' ? Number(a.confidence_score ?? a.classification_confidence ?? 0)-Number(b.confidence_score ?? b.classification_confidence ?? 0) : Number(b.demand_score || 0)-Number(a.demand_score || 0)), [rows,type,severity,confidenceMin,priorityMin,sortBy])
  const errorTypes=[...new Set(rows.map(item=>item.category || item.type).filter(Boolean))].sort()
  return <><Header title="Error findings" subtitle="Filter source-grounded error patterns across saved repository analyses." />{error && <div className="alert error">{error}</div>}<Panel title="Findings" subtitle={`${filteredRows.length} findings shown`}><div className="filter-row"><label>Language<select value={language} onChange={e => setLanguage(e.target.value)}><option value="">All languages</option>{['python','java','javascript','typescript','go','c','cpp','php','ruby'].map(x => <option key={x}>{x}</option>)}</select></label><label>Error type<select value={type} onChange={e => setType(e.target.value)}><option value="">All error types</option>{errorTypes.map(x=><option key={x}>{x}</option>)}</select></label><label>Documentation status<select value={status} onChange={e => setStatus(e.target.value)}><option value="">All statuses</option><option value="documented">Documented</option><option value="undocumented">Undocumented</option><option value="uncertain">Uncertain</option></select></label><label>Severity evidence<select value={severity} onChange={e => setSeverity(e.target.value)}><option value="">All severity levels</option><option value="high">High evidence</option><option value="medium">Medium evidence</option><option value="low">Low evidence</option><option value="unscored">No explicit evidence</option></select></label><label>Sort<select value={sortBy} onChange={e => setSortBy(e.target.value)}><option value="demand">Highest developer demand</option><option value="frequency">Highest frequency</option><option value="confidence">Lowest confidence</option></select></label></div><div className="filter-row range-filters"><label>Minimum confidence: {confidenceMin}%<input type="range" min="0" max="100" value={confidenceMin} onChange={e => setConfidenceMin(e.target.value)} /></label><label>Minimum priority score: {priorityMin}<input type="range" min="0" max="100" value={priorityMin} onChange={e => setPriorityMin(e.target.value)} /></label></div><ErrorTable rows={filteredRows} onSelect={setSelected} /></Panel>{selected && <ErrorDetails error={selected} onClose={() => setSelected(null)} />}</>
}

function ErrorDetails({ error, onClose }) {
  return <div className="detail-overlay" onClick={onClose}><section className="detail-panel" onClick={e => e.stopPropagation()}><button className="close-button" onClick={onClose}>Close</button><div className="eyebrow">{error.language} / {error.category || error.type}</div><h2>{error.exception_name}</h2><p>{error.reasoning}</p><dl><dt>Repository</dt><dd>{error.repository || 'See analysis record'}</dd><dt>Source</dt><dd className="mono">{error.file || error.files?.[0]}:{error.line || error.locations?.[0]?.line}</dd><dt>Function</dt><dd>{error.function || error.functions?.join(', ') || 'Not identified'}</dd><dt>Confidence</dt><dd>{error.confidence || error.classification_confidence}</dd><dt>Occurrences</dt><dd>{error.occurrences || 1}</dd><dt>Frequency rank</dt><dd>{error.frequency_rank ?? '—'}</dd><dt>Severity score</dt><dd>{error.severity_score ?? 'No explicit severity evidence'}</dd><dt>Evidence-based priority</dt><dd>{severityBand(error.severity_score)}</dd><dt>Developer demand</dt><dd>{error.demand_score == null ? 'Insufficient GitHub issue evidence' : `${error.demand_score}/100`}</dd><dt>Demand evidence</dt><dd>{error.demand_explanation || 'Insufficient GitHub issue evidence for developer-demand scoring.'}</dd></dl><h3>Score components</h3><pre>{JSON.stringify({ frequency: error.occurrences, severity: error.severity_evidence, developer_demand: error.score_breakdown || error.demand_score }, null, 2)}</pre><h3>Source evidence</h3><pre>{error.source_evidence || error.locations?.[0]?.source_evidence}</pre><h3>Documentation evidence</h3>{(error.documentation_evidence || error.evidence || []).map((item, i) => <div className="evidence-card" key={i}><strong>{item.file || item.location}</strong><p>{item.explanation || item.snippet || item.matching_text}</p></div>)}<h3>Suggested improvement</h3><p>{error.documentation_improvement_suggestion || 'Describe the conditions and expected handling supported by the source evidence.'}</p><h3>Related GitHub issues</h3>{(error.related_issues || []).map(issue => <a className="issue-link" href={issue.url} target="_blank" rel="noreferrer" key={issue.id || issue.number}>#{issue.number} {issue.title}</a>)}</section></div>
}

function GithubPage() {
  const [url, setUrl] = useState(''); const [result, setResult] = useState(null); const [connection, setConnection] = useState(null); const [busy, setBusy] = useState(false); const [error, setError] = useState('')
  async function fetchIssues(e) { e.preventDefault(); setBusy(true); setError(''); setResult(null); try { setResult(await getGithubIssues({ repository_url: url, max_issues: 100 })) } catch (err) { setError(errorMessage(err)) } finally { setBusy(false) } }
  async function check() { setConnection(null); setError(''); try { setConnection(await getGithubDiagnostics()) } catch (err) { setError(errorMessage(err)) } }
  return <><Header title="GitHub insights" subtitle="Inspect GitHub API connectivity and issue relevance independently." right={<button className="button secondary" onClick={check}><Github size={16} />Run diagnostics</button>} />{connection && <Panel title="GitHub connection diagnostics"><p>{connection.github_reachable ? 'GitHub API is reachable.' : connection.failure_reason || 'GitHub API is not reachable.'}</p>{[['Backend status', connection.backend_status], ['DNS resolved', connection.dns_resolved ? `Yes (${connection.dns_addresses} addresses)` : 'No'], ['HTTP status', connection.http_status ?? 'No response'], ['Authentication', connection.authentication_status], ['Token configured', connection.token_configured ? 'Yes' : 'No'], ['Rate limit remaining', connection.rate_limit_remaining ?? '—'], ['API response time', connection.response_time_ms == null ? '—' : `${connection.response_time_ms} ms`]].map(([label, value]) => <div className="setting-row" key={label}><span>{label}</span><strong>{value}</strong></div>)}</Panel>}{error && <div className="alert error">{error}</div>}<Panel title="Fetch repository issues" subtitle="The API response reports raw records, pull requests, actual issues, and duplicates separately."><form className="repo-form" onSubmit={fetchIssues}><label htmlFor="github-url">GitHub repository URL</label><div className="repo-input-row"><Github size={18} /><input id="github-url" type="url" required value={url} onChange={e => setUrl(e.target.value)} placeholder="https://github.com/owner/repository" /><button className="button primary" disabled={busy}>{busy ? 'Fetching…' : 'Fetch issues'}</button></div></form></Panel>{result && <><Panel title="Fetch statistics"><IssueStats stats={result.stats} /></Panel><Panel title="Retrieved issues" subtitle={`${result.issues.length} unique actual issue records`}><div className="issue-list">{result.issues.map(issue => <a key={issue.id || issue.number} href={issue.url} target="_blank" rel="noreferrer"><strong>#{issue.number} {issue.title}</strong><small>{issue.state} · {issue.comments} comments · {issue.labels.join(', ')}</small></a>)}</div></Panel></>}</>
}

function SettingsPage() {
  const [ml, setMl] = useState(null); const [github, setGithub] = useState(null); const [error, setError] = useState('')
  useEffect(() => { Promise.all([getMlStatus(), testGithub()]).then(([a,b]) => { setMl(a); setGithub(b) }).catch(e => setError(errorMessage(e))) }, [])
  return <><Header title="Settings & system status" subtitle="Configuration stays on the backend; credentials are never sent to this interface." />{error && <div className="alert neutral">{error}</div>}<div className="content-grid"><Panel title="GitHub API"><p>{github?.message || 'Checking GitHub connectivity…'}</p><div className="setting-row"><span>Token configured</span><strong>{github ? (github.token_configured ? 'Yes' : 'No · unauthenticated quota applies') : '—'}</strong></div><div className="setting-row"><span>Requests remaining</span><strong>{github?.rate_limit_remaining ?? '—'}</strong></div><div className="setting-row"><span>DNS resolved</span><strong>{github ? (github.dns_resolved ? 'Yes' : 'No') : '—'}</strong></div><div className="setting-row"><span>API response time</span><strong>{github?.response_time_ms == null ? '—' : `${github.response_time_ms} ms`}</strong></div></Panel><Panel title="Classification assistance"><p>{ml?.method || 'Loading ML status…'}</p><div className="setting-row"><span>TF-IDF available</span><strong>{ml ? (ml.tfidf_available ? 'Yes' : 'No') : '—'}</strong></div><div className="setting-row"><span>Supervised classifier</span><strong>Not trained</strong></div><p className="muted">No verified labeled dataset is present. Similarity is an unsupervised retrieval hint, not a trained error classifier or an accuracy claim.</p></Panel></div></>
}

function RepositoryPage() {
  const { id } = useParams(); const [result, setResult] = useState(null); const [error, setError] = useState('')
  useEffect(() => { getRepository(id).then(setResult).catch(e => setError(errorMessage(e))) }, [id])
  return <><Header title="Repository analysis" subtitle="Saved analysis detail." />{error && <div className="alert error">{error}</div>}{result && <><div className="stats-grid compact-stats"><StatCard label="Errors" value={result.error_count} detail={result.repository?.name} icon={AlertTriangle} /><StatCard label="Languages" value={result.supported_languages?.length} detail={(result.supported_languages || []).join(', ')} icon={Boxes} /></div><Panel title="Detected errors"><ErrorTable rows={result.errors} /></Panel></>}</>
}

export default function App() {
  const [current, setCurrent] = useState(null)
  return <div className="app-shell"><Sidebar /><main className="main-content"><Routes><Route path="/" element={<Dashboard />} /><Route path="/analysis" element={<AnalysisPage onAnalyzed={setCurrent} />} /><Route path="/errors" element={<ErrorsPage current={current} />} /><Route path="/undocumented" element={<ErrorsPage current={current} initialStatus="undocumented" />} /><Route path="/github" element={<GithubPage />} /><Route path="/settings" element={<SettingsPage />} /><Route path="/repositories/:id" element={<RepositoryPage />} /><Route path="*" element={<Dashboard />} /></Routes><footer className="app-footer"><span>ErrorAtlas · Static repository analysis</span><span><CircleHelp size={13} /> Findings are heuristic and should be reviewed.</span></footer></main></div>
}
