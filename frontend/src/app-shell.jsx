import { useRef, useState } from 'react'

const icons = {
  orchards: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  setup: 'M12 21v-8M12 16C7 16 4 13 4 8c5 0 8 3 8 8Zm0-3c0-5 3-8 8-8 0 5-3 8-8 8Z',
  add: 'M12 5v14M5 12h14',
  advisory: 'M20 13a8 8 0 0 1-16 0c0-4 8-11 8-11s8 7 8 11Z M8 13a4 4 0 0 0 4 4',
  moisture: 'M2 7c3-4 7-4 10 0s7 4 10 0M2 12c3-4 7-4 10 0s7 4 10 0M2 17c3-4 7-4 10 0s7 4 10 0',
  weather: 'M6 15a4 4 0 0 1 0-8 5 5 0 0 1 9.5 1.5A3.25 3.25 0 1 1 17 15H6m2 3-1 2m5-2-1 2m5-2-1 2',
  activity: 'M3 12h4l3-7 4 14 3-7h4',
  compare: 'M3 3v18h18M8 16v-4m5 4V8m5 8V5',
  simulation: 'M9 3h6m-5 0v6l-5 8a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-8V3M8 13h8',
  notifications: 'M18 8a6 6 0 0 0-12 0c0 6-3 7-3 9h18c0-2-3-3-3-9M10 21h4',
  settings: 'M4 6h16M4 12h16M4 18h16M8 4v4m8 2v4m-6 2v4',
  accounts: 'M15 8a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM5 20v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2',
  demo: 'M20 6c0 1.66-3.58 3-8 3s-8-1.34-8-3 3.58-3 8-3 8 1.34 8 3ZM4 6v12c0 1.66 3.58 3 8 3s8-1.34 8-3V6M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3',
  recovery: 'M14 10a5 5 0 1 0-4.9 4l1.9 2h3v3h3l3 3 2-2-7.1-7.1M6 9h.01',
  menu: 'M4 6h16M4 12h16M4 18h16',
  close: 'm6 6 12 12M18 6 6 18',
  logout: 'M10 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h5m-1-8h11m-4-4 4 4-4 4',
  refresh: 'M20 10a8 8 0 0 0-14-4L3 9m0-5v5h5m-4 5a8 8 0 0 0 14 4l3-3m0 5v-5h-5',
  report: 'M7 3h7l4 4v14H6V3h1m7 0v5h4m-8 5h4m-4 4h4',
  chevron: 'm6 9 6 6 6-6',
}

export function Icon({ name }) {
  return <svg className="ui-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
    <path d={icons[name]} />
  </svg>
}

export function BrandMark() {
  return <span className="brand-mark" aria-hidden="true"><Icon name="advisory" /></span>
}

function Sidebar({ label, tabs, screen, onSelect }) {
  const [open, setOpen] = useState(false)
  const toggle = useRef(null)
  const mainTabs = tabs.filter(([key]) => key !== 'settings' && key !== 'notifications')
  const accountTabs = tabs.filter(([key]) => key === 'settings' || key === 'notifications')
  const navButton = ([key, title, count]) => <button type="button" key={key}
    aria-current={screen === key ? 'page' : undefined}
    onClick={() => {
      onSelect(key)
      setOpen(false)
      if (open) toggle.current?.focus()
    }}>
    <Icon name={key} /><span>{title}</span>{count > 0 && <span className="nav-count" aria-label={`${count} unread`}>{count}</span>}
  </button>
  return <aside className="sidebar" onKeyDown={event => {
    if (event.key === 'Escape' && open) {
      setOpen(false)
      toggle.current?.focus()
    }
  }}>
    <div className="sidebar-head">
      <span className="brand"><BrandMark /><span>Smart Irrigation<br /> Advisor</span></span>
      <button ref={toggle} type="button" className="mobile-menu" aria-label={open ? 'Close navigation' : 'Open navigation'}
        aria-expanded={open} aria-controls="workspace-links" onClick={() => setOpen(value => !value)}>
        <Icon name={open ? 'close' : 'menu'} />
      </button>
    </div>
    <nav id="workspace-links" className={`sidebar-links ${open ? 'is-open' : ''}`} aria-label="Workspace navigation">
      <div className="nav-group"><p>{label}</p>{mainTabs.map(navButton)}</div>
      <div className="nav-group"><p>Account</p>{accountTabs.map(navButton)}</div>
    </nav>
  </aside>
}

export function WorkspaceFrame({ account, onLogout, label, tabs, screen, onSelect, children }) {
  const role = account.role.charAt(0).toUpperCase() + account.role.slice(1)
  return <div className="workspace-layout">
    <a className="skip" href="#main-content">Skip to content</a>
    <Sidebar label={label} tabs={tabs} screen={screen} onSelect={onSelect} />
    <div className="workspace-stage">
      <header className="topbar">
        <div className="content-width topbar-inner">
          <span className="prototype">Prototype <span className="prototype-divider" aria-hidden="true">/</span> simulated data</span>
          <div className="account">
            <span className="account-role">{role}</span>
            <button type="button" onClick={onLogout}><Icon name="logout" />Sign out</button>
          </div>
        </div>
      </header>
      <main className="content-width workspace workspace-body" id="main-content" tabIndex={-1}>
        {children}
      </main>
    </div>
  </div>
}
