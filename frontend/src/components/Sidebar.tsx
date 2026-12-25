import {
  AudioLines,
  BellRing,
  ChevronLeft,
  ChevronRight,
  Clock3,
  LayoutDashboard,
  MessageSquareText,
  Settings2,
  Sparkles,
  CheckSquare2,
  type LucideIcon,
} from 'lucide-react'
import { StatusBadge } from './ui'

export type PageId = 'dashboard' | 'chat' | 'voice' | 'tasks' | 'reminders' | 'history' | 'settings'

const navigation: { id: PageId; label: string; icon: LucideIcon }[] = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'chat', label: 'Chat', icon: MessageSquareText },
  { id: 'voice', label: 'Voice assistant', icon: AudioLines },
  { id: 'tasks', label: 'Tasks', icon: CheckSquare2 },
  { id: 'reminders', label: 'Reminders', icon: BellRing },
  { id: 'history', label: 'History', icon: Clock3 },
  { id: 'settings', label: 'Settings', icon: Settings2 },
]

export function Sidebar({
  page,
  collapsed,
  connection,
  onNavigate,
  onToggle,
}: {
  page: PageId
  collapsed: boolean
  connection: 'checking' | 'online' | 'offline'
  onNavigate: (page: PageId) => void
  onToggle: () => void
}) {
  return (
    <aside className={`sidebar ${collapsed ? 'sidebar-collapsed' : ''}`}>
      <div className="brand">
        <div className="brand-mark"><Sparkles size={21} /></div>
        {!collapsed && <div className="brand-copy"><strong>JARVIS</strong><span>PERSONAL INTELLIGENCE</span></div>}
      </div>

      <div className="sidebar-label">{!collapsed && 'WORKSPACE'}</div>
      <nav className="sidebar-nav" aria-label="Main navigation">
        {navigation.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            className={`nav-item ${page === id ? 'nav-item-active' : ''}`}
            onClick={() => onNavigate(id)}
            aria-current={page === id ? 'page' : undefined}
            title={collapsed ? label : undefined}
          >
            <Icon size={18} strokeWidth={1.8} />
            {!collapsed && <span>{label}</span>}
            {id === 'voice' && !collapsed && <span className="nav-live">LIVE</span>}
          </button>
        ))}
      </nav>

      <div className="sidebar-bottom">
        {!collapsed && (
          <div className="sidebar-status-card">
            <div className="sidebar-status-heading"><span className="tiny-orbit" />SYSTEM LINK</div>
            <StatusBadge
              state={connection}
              label={connection === 'online' ? 'Backend connected' : connection === 'checking' ? 'Checking backend' : 'Backend offline'}
            />
            <p>Local services · private by design</p>
          </div>
        )}
        <button className="collapse-button" onClick={onToggle} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
          {collapsed ? <ChevronRight size={17} /> : <ChevronLeft size={17} />}
          {!collapsed && <span>Collapse menu</span>}
        </button>
      </div>
    </aside>
  )
}
