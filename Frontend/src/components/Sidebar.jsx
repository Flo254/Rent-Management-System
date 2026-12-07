import Avatar from './Avatar.jsx'

const ICONS = {
  dashboard: <i className="fa-solid fa-chart-pie" />,
  'admin-records': <i className="fa-solid fa-table-list" />,
  'my-properties': <i className="fa-solid fa-building" />,
  properties: <i className="fa-solid fa-magnifying-glass" />,
  tenancies: <i className="fa-solid fa-key" />,
  bookings: <i className="fa-regular fa-calendar-check" />,
  payments: <i className="fa-solid fa-money-bill-wave" />,
  deposits: <i className="fa-solid fa-vault" />,
  maintenance: <i className="fa-solid fa-screwdriver-wrench" />,
  providers: <i className="fa-solid fa-user-gear" />,
  notifications: <i className="fa-regular fa-bell" />,
  reviews: <i className="fa-solid fa-star" />,
}

export default function Sidebar({
  user,
  role,
  navigation,
  page,
  apiUrl,
  isOpen,
  onNavigate,
  onSignOut,
  onClose,
}) {
  return (
    <>
      <aside className={isOpen ? 'app-sidebar sidebar-open' : 'app-sidebar'}>
        <button className="brand sidebar-brand" onClick={() => onNavigate('dashboard')} aria-label="Open dashboard">
          <span className="brand-mark"><i className="fa-solid fa-house"></i></span><span>Rent Management<strong>System</strong></span>
        </button>
        <button className="sidebar-profile" type="button" onClick={() => onNavigate('profile')} aria-label="Open profile to change your photo">
          <Avatar name={user.name} photoUrl={user.profile_photo_url} className="profile-avatar" />
          <span><strong>{user.name}</strong><small>{role === 'ADMIN' ? 'Administrator' : role.charAt(0).toUpperCase() + role.slice(1).toLowerCase()}</small></span>
        </button>
        <nav className="sidebar-nav" aria-label="Main navigation">
          <span className="sidebar-section-label">WORKSPACE</span>
          {navigation.map(([key, label]) => {
            if (key === 'admin-records') {
              return (
                <div className="sidebar-nav-item" key={key}>
                  <a className="sidebar-link" href={`${apiUrl}/admin/`} target="_blank" rel="noreferrer">
                    <span className="sidebar-nav-icon" aria-hidden="true">{ICONS[key]}</span>
                    <span>{label}</span>
                  </a>
                </div>
              )
            }
            return (
              <div className="sidebar-nav-item" key={key}>
                <button
                  className={page === key ? 'sidebar-link active' : 'sidebar-link'}
                  aria-current={page === key ? 'page' : undefined}
                  onClick={() => onNavigate(key)}
                >
                  <span className="sidebar-nav-icon" aria-hidden="true">{ICONS[key]}</span>
                  <span>{label}</span>
                </button>
              </div>
            )
          })}
          <span className="sidebar-section-label sidebar-section-label-bottom">ACCOUNT</span>
          <button
            className={page === 'profile' ? 'sidebar-link active' : 'sidebar-link'}
            aria-current={page === 'profile' ? 'page' : undefined}
            onClick={() => onNavigate('profile')}
          >
            <span className="sidebar-nav-icon" aria-hidden="true"><i className="fa-regular fa-user"></i></span>
            <span>My profile</span>
          </button>
        </nav>
        <button className="sidebar-logout" onClick={onSignOut}><span aria-hidden="true"><i className="fa-solid fa-arrow-right-from-bracket"></i></span> Sign out</button>
      </aside>
      {isOpen && <button className="sidebar-scrim" onClick={onClose} aria-label="Close navigation" />}
    </>
  )
}
