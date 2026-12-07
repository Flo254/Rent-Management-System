import { useEffect, useState } from 'react'
import Avatar from './Avatar.jsx'

export default function Header({ user, role, search, setSearch, onNavigate, sidebarOpen, onToggleSidebar, onOpenAuth, apiUrl }) {
  const [today, setToday] = useState(() => new Date())
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  useEffect(() => {
    if (!user) return undefined

    let timeoutId
    const scheduleMidnightRefresh = () => {
      const now = new Date()
      const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1)
      timeoutId = window.setTimeout(() => {
        setToday(new Date())
        scheduleMidnightRefresh()
      }, tomorrow.getTime() - now.getTime() + 50)
    }
    const refreshDate = () => {
      setToday(new Date())
      window.clearTimeout(timeoutId)
      scheduleMidnightRefresh()
    }

    scheduleMidnightRefresh()
    window.addEventListener('focus', refreshDate)
    document.addEventListener('visibilitychange', refreshDate)
    return () => {
      window.clearTimeout(timeoutId)
      window.removeEventListener('focus', refreshDate)
      document.removeEventListener('visibilitychange', refreshDate)
    }
  }, [user])

  if (!user) {
    const close = () => setMobileMenuOpen(false)
    return (
      <header className="sn">
        <div className="sn-inner">
          <button className="sn-brand" onClick={() => { onNavigate('properties'); window.scrollTo({ top: 0, behavior: 'smooth' }); close() }} aria-label="Go to home">
            <span className="sn-brand-mark"><i className="fa-solid fa-house"></i></span>
            <span className="sn-brand-text">Rent Management<strong>System</strong></span>
          </button>
          <button className="sn-toggle" type="button" aria-label={mobileMenuOpen ? 'Close navigation' : 'Open navigation'} aria-expanded={mobileMenuOpen} onClick={() => setMobileMenuOpen(open => !open)}>
            <i className={mobileMenuOpen ? 'fa-solid fa-xmark' : 'fa-solid fa-bars'}></i>
          </button>
          <div className={mobileMenuOpen ? 'sn-menu sn-open' : 'sn-menu'}>
            <nav className="sn-links" aria-label="Main navigation">
              <a className="sn-link" href="#home" onClick={close}>Home</a>
              <a className="sn-link" href="#listings" onClick={close}>Properties</a>
              <a className="sn-link" href="#about" onClick={close}>About</a>
              <a className="sn-link" href="#contact" onClick={close}>Contact</a>
            </nav>
            <div className="sn-actions">
              <button className="sn-btn sn-btn-ghost" onClick={() => { onOpenAuth('login'); close() }}>Login</button>
              <button className="sn-btn sn-btn-gold" onClick={() => { onOpenAuth('register'); close() }}>Register</button>
            </div>
          </div>
        </div>
      </header>
    )
  }

  const firstName = user.name.split(' ')[0]
  return (
    <header className="topbar">
      <div className="container-fluid">
        <div className="dashboard-topbar-heading">
          <button className="dashboard-menu-toggle" onClick={onToggleSidebar} aria-label="Toggle navigation" aria-expanded={sidebarOpen}>
            <i className="fa-solid fa-bars"></i>
          </button>
          <span>Rental workspace</span>
        </div>
        <form className="topbar-search" onSubmit={event => { event.preventDefault(); onNavigate('properties') }}>
          <span aria-hidden="true"><i className="fa-solid fa-magnifying-glass"></i></span>
          <input value={search} onChange={event => setSearch(event.target.value)} placeholder="Search properties by town or area" aria-label="Search properties by town or area" />
          <button type="submit" aria-label="Search"><i className="fa-solid fa-arrow-right"></i></button>
        </form>
        <div className="dashboard-topbar-tools">
          <time className="topbar-date">{today.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })}</time>
          <div className="account-nav">
            <button className="notification-button" onClick={() => onNavigate('notifications')} aria-label="Open notifications"><i className="fa-regular fa-bell"></i></button>
            <button className="topbar-user" onClick={() => onNavigate('profile')} aria-label="Open my profile" title={role === 'ADMIN' ? 'Administrator' : role.charAt(0).toUpperCase() + role.slice(1).toLowerCase()}>
              <Avatar name={user.name} photoUrl={user.profile_photo_url} className="topbar-avatar" />
              <span className="topbar-account">{firstName}</span>
              <i className="fa-solid fa-caret-down topbar-caret" aria-hidden="true"></i>
            </button>
            {role === 'ADMIN' && <a className="admin-shortcut" href={`${apiUrl}/staff/dashboard/`} target="_blank" rel="noreferrer">Staff</a>}
          </div>
        </div>
      </div>
    </header>
  )
}
