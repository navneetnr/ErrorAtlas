import { Activity, AlertTriangle, BookOpenCheck, Github, Home, Search, Settings } from 'lucide-react'
import { NavLink } from 'react-router-dom'

const links = [
  { to: '/', label: 'Overview', icon: Home, end: true },
  { to: '/analysis', label: 'Analyze repository', icon: Search },
  { to: '/errors', label: 'Error findings', icon: AlertTriangle },
  { to: '/undocumented', label: 'Undocumented errors', icon: BookOpenCheck },
  { to: '/github', label: 'GitHub insights', icon: Github },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export default function Sidebar() {
  return <aside className="sidebar">
    <div className="brand"><div className="brand-mark"><Activity size={19} /></div><div><strong>ErrorAtlas</strong><span>Repository intelligence</span></div></div>
    <div className="nav-label">WORKSPACE</div>
    <nav>{links.map(({ to, label, icon: Icon, end }) => <NavLink key={to} to={to} end={end} className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}><Icon size={17} /><span>{label}</span></NavLink>)}</nav>
    <div className="sidebar-bottom"><div className="live-dot" /> Static analysis only <span>·</span> source code is never run</div>
  </aside>
}
