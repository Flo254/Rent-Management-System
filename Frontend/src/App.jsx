import { useCallback, useEffect, useMemo, useState } from 'react'
import './App.css'
import './dashboard-theme.css'
import { API, api, list } from './services/api.js'
import Empty from './components/EmptyState.jsx'
import Field from './components/Field.jsx'
import Footer from './components/Footer.jsx'
import Header from './components/Header.jsx'
import Profile from './components/Profile.jsx'
import PropertyCard from './components/PropertyCard.jsx'
import PropertyPhoto from './components/PropertyPhoto.jsx'
import Sidebar from './components/Sidebar.jsx'
import StatCard from './components/StatCard.jsx'

const HERO_IMAGE = `${API}/static/images/hero-house.webp`
const GOOGLE_AUTH_ERRORS = {
  google_not_configured: 'Google sign-in is not configured yet. Ask the administrator to add the OAuth settings.',
  google_denied: 'Google sign-in was cancelled.',
  google_invalid_state: 'Google sign-in could not be verified. Please try again.',
  google_unverified_email: 'Google must confirm your email address before you can sign in.',
  google_failed: 'Google sign-in failed. Please try again.',
}

function Deposits({ items, tenancies, manager, onSubmit, busy }) {
  return <section className="page-wrap"><div className="page-heading"><div><p className="eyebrow">DEPOSIT LEDGER</p><h1>Deposits and deductions</h1></div></div>
    {manager && <form className="panel form-grid" onSubmit={event => onSubmit(event, '/api/deposits/', 'POST')}>
      <h2>Record a deposit transaction</h2>
      <label className="field"><span>Tenancy</span><select name="tenancy" required>{tenancies.map(item => <option key={item.id} value={item.id}>{item.tenant_name} · {item.unit_label}</option>)}</select></label>
      <label className="field"><span>Transaction</span><select name="transaction_type"><option value="RECEIVED">Deposit received</option><option value="DEDUCTION">Deduction</option><option value="REFUND">Refund</option></select></label>
      <Field label="Amount (KSh)" name="amount" type="number" min="0.01" step="0.01" required />
      <Field label="Reason (required)" name="reason" required />
      <div className="form-actions field-full"><button className="button button-dark" disabled={busy}>Add ledger entry</button></div>
      <p className="form-note field-full">Every transaction requires a reason. Deductions and refunds cannot exceed the remaining balance.</p>
    </form>}
    <div className="table-wrap"><table><thead><tr><th>Date</th>{manager && <th>Tenant</th>}<th>Unit</th><th>Type</th><th>Amount</th><th>Reason</th></tr></thead><tbody>
      {items.map(item => <tr key={item.id}><td>{new Date(item.created_at).toLocaleDateString()}</td>{manager && <td>{item.tenant}</td>}<td>{item.unit}</td><td>{item.transaction_type}</td><td>KSh {Number(item.amount).toLocaleString()}</td><td>{item.reason}</td></tr>)}
    </tbody></table></div>{items.length === 0 && <Empty title="No deposit activity" message="Deposit receipts, deductions, and refunds will be recorded here." />}
  </section>
}

function Providers({ items, tenancies, manager, onSubmit, onRequest, busy }) {
  const [selectedProviderId, setSelectedProviderId] = useState('')
  const selectedProvider = items.find(item => String(item.id) === selectedProviderId) || items[0]
  const matchingTenancies = tenancies.filter(item =>
    item.status === 'ACTIVE' && item.landlord_id === selectedProvider?.landlord_id,
  )

  return <section className="page-wrap"><div className="page-heading"><div><p className="eyebrow">LOCAL SUPPORT</p><h1>Service providers</h1><p className="muted">Trusted contacts for property repairs and essential services.</p></div></div>
    {manager && <form className="panel form-grid" onSubmit={event => onSubmit(event, '/api/service-providers/', 'POST')}>
      <h2>Add a service provider</h2><Field label="Provider name" name="name" required />
      <Field label="Service category" name="category" placeholder="Plumber, electrician…" required />
      <Field label="Phone" name="phone" type="tel" required />
      <Field label="Email (required for service requests)" name="email" type="email" required />
      <Field label="Notes" name="notes" />
      <div className="form-actions field-full"><button className="button button-dark" disabled={busy}>Save provider</button></div>
    </form>}
    {!manager && items.length > 0 && <form className="panel form-grid" onSubmit={onRequest}>
      <h2>Request a service</h2>
      <label className="field field-full"><span>Choose a provider</span><select name="service_provider" required value={selectedProvider ? String(selectedProvider.id) : ''} onChange={event => setSelectedProviderId(event.target.value)}>{items.map(item => <option key={item.id} value={item.id}>{item.name} · {item.category}</option>)}</select></label>
      <label className="field field-full"><span>Active tenancy</span><select name="tenancy" required disabled={!matchingTenancies.length}>{matchingTenancies.map(item => <option key={item.id} value={item.id}>{item.unit_label} · {item.start_date}</option>)}</select></label>
      <input type="hidden" name="category" value={selectedProvider?.category || 'Service request'} />
      <label className="field field-full"><span>Describe the service you need</span><textarea name="description" rows="3" required /></label>
      <label className="field"><span>Priority</span><select name="priority"><option value="LOW">Low</option><option value="MEDIUM">Medium</option><option value="HIGH">High</option><option value="URGENT">Urgent</option></select></label>
      <div className="form-actions field-full"><button className="button button-dark" disabled={busy || !matchingTenancies.length}>Send request to provider</button></div>
      {!matchingTenancies.length && <p className="form-note field-full">An active tenancy with this provider’s landlord is required to send a request.</p>}
    </form>}
    <div className="provider-grid">{items.map(item => <article className="provider-card" key={item.id}><span className="provider-icon">✳</span><p className="eyebrow">{item.category}</p><h2>{item.name}</h2><a href={`tel:${item.phone}`} className="provider-phone">{item.phone}</a>{item.email ? <a className="provider-email" href={`mailto:${item.email}`}>{item.email}</a> : <p className="form-note">Add an email address before tenants can request this provider.</p>}{manager && !item.email && <form className="provider-email-form" onSubmit={event => onSubmit(event, `/api/service-providers/${item.id}/`, 'PATCH')}><Field label="Provider email" name="email" type="email" required /><button className="button button-outline button-small" disabled={busy}>Save email</button></form>}{item.notes && <p>{item.notes}</p>}</article>)}</div>
    {items.length === 0 && <Empty title="No providers listed" message={manager ? 'Add provider details to make them available to tenants.' : 'Your landlord has not added provider contacts yet.'} />}
  </section>
}

function App() {
  const [user, setUser] = useState(null)
  const [page, setPage] = useState(() =>
    new URL(window.location.href).searchParams.get('google') === 'success' ? 'dashboard' : 'properties',
  )
  const [properties, setProperties] = useState([])
  const [selectedProperty, setSelectedProperty] = useState(null)
  const [data, setData] = useState([])
  const [tenancies, setTenancies] = useState([])
  const [tenants, setTenants] = useState([])
  const [verificationEmail, setVerificationEmail] = useState('')
  const [loginIdentifier, setLoginIdentifier] = useState('')
  const [charges, setCharges] = useState([])
  const [deposits, setDeposits] = useState([])
  const [summary, setSummary] = useState(null)
  const [reviewData, setReviewData] = useState(null)
  const [search, setSearch] = useState('')
  const [propertyType, setPropertyType] = useState('')
  const [maxRent, setMaxRent] = useState('')
  const [notice, setNotice] = useState(() =>
    new URL(window.location.href).searchParams.get('email_verified') === 'success'
      ? 'Your email is verified. You can now sign in.'
      : '',
  )
  const [error, setError] = useState(() => {
    const url = new URL(window.location.href)
    if (url.searchParams.get('email_verified') === 'invalid') {
      return 'That verification link is invalid or expired. Request a new one and try again.'
    }
    const authError = url.searchParams.get('auth_error')
    return authError ? GOOGLE_AUTH_ERRORS[authError] || GOOGLE_AUTH_ERRORS.google_failed : ''
  })
  const [busy, setBusy] = useState(false)
  const [authMode, setAuthMode] = useState('')
  const [googleRole, setGoogleRole] = useState('TENANT')
  const [editingProperty, setEditingProperty] = useState(null)
  const [showPropertyForm, setShowPropertyForm] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)

  const role = user?.role || 'GUEST'
  const manager = role === 'LANDLORD' || role === 'CARETAKER' || role === 'ADMIN'
  const isAdmin = role === 'ADMIN'

  const loadProperties = useCallback(async () => {
    const result = await api('/api/properties/')
    setProperties(list(result))
  }, [])

  const loadPage = useCallback(async () => {
    if (!user) {
      setData([])
      return
    }
    try {
      let result = []
      if (page === 'dashboard') {
        const [stats, propertiesMine, feedback] = await Promise.all([
          api('/api/dashboard/'),
          manager && !isAdmin ? api('/api/properties/?mine=true') : Promise.resolve([]),
          role !== 'CARETAKER' ? api('/api/reviews/') : Promise.resolve(null),
        ])
        setSummary(stats)
        if (feedback) setReviewData(feedback)
        if (manager && !isAdmin) setProperties(list(propertiesMine))
      } else if (page === 'my-properties') {
        result = await api('/api/properties/?mine=true')
        setProperties(list(result))
        result = list(result)
      } else if (page === 'bookings') {
        result = await api('/api/bookings/')
      } else if (page === 'payments') {
        const [paymentResult, chargeResult, tenancyResult, depositResult] = await Promise.all([
          api('/api/payments/'),
          api('/api/rent-charges/'),
          api('/api/tenancies/'),
          manager || isAdmin ? api('/api/deposits/') : Promise.resolve([]),
        ])
        result = paymentResult
        setCharges(list(chargeResult))
        setTenancies(list(tenancyResult))
        setDeposits(list(depositResult))
        if (manager) {
          const tenantResult = await api('/api/landlord/tenants/')
          setTenants(list(tenantResult))
        }
      } else if (page === 'tenancies') {
        const [tenancyResult, tenantResult, propertyResult] = await Promise.all([
          api('/api/tenancies/'),
          api('/api/landlord/tenants/'),
          api('/api/properties/?mine=true'),
        ])
        result = list(tenancyResult)
        setTenants(list(tenantResult))
        setProperties(list(propertyResult))
      } else if (page === 'maintenance') {
        result = await api('/api/maintenance/')
        const tenancyResult = await api('/api/tenancies/')
        setTenancies(list(tenancyResult))
      } else if (page === 'notifications') {
        result = await api('/api/notifications/')
      } else if (page === 'reviews') {
        setReviewData(await api('/api/reviews/'))
      } else if (page === 'deposits') {
        result = await api('/api/deposits/')
        if (manager) {
          const tenancyResult = await api('/api/tenancies/')
          setTenancies(list(tenancyResult))
        }
      } else if (page === 'providers') {
        if (manager) {
          result = await api('/api/service-providers/')
        } else {
          const [providerResult, tenancyResult] = await Promise.all([
            api('/api/service-providers/'),
            api('/api/tenancies/'),
          ])
          result = providerResult
          setTenancies(list(tenancyResult))
        }
      }
      setData(list(result))
    } catch (requestError) {
      setError(requestError.message)
    }
  }, [isAdmin, manager, page, role, user])

  useEffect(() => {
    let active = true
    const url = new URL(window.location.href)
    if (url.search) window.history.replaceState({}, '', `${url.pathname}${url.hash}`)
    Promise.all([
      fetch(`${API}/api/auth/csrf/`, { credentials: 'include' }),
      api('/api/auth/session/'),
      api('/api/properties/'),
    ]).then(([, session, propertyResult]) => {
      if (!active) return
      setUser(session.user)
      setProperties(list(propertyResult))
    }).catch(requestError => {
      if (active) setError(`Could not connect to the server: ${requestError.message}`)
    })
    return () => { active = false }
  }, [])

  useEffect(() => {
    Promise.resolve().then(loadPage)
  }, [loadPage])

  const filteredProperties = useMemo(() => {
    const query = search.trim().toLowerCase()
    const rentLimit = maxRent ? Number(maxRent) : null
    return properties.filter(property => {
      const locationMatches = !query || [property.name, property.county, property.town, property.location]
        .some(value => value?.toLowerCase().includes(query))
      const unitFiltersActive = Boolean(propertyType || rentLimit !== null)
      const unitMatches = !unitFiltersActive || property.units?.some(unit =>
        !unit.is_occupied
        && (!propertyType || unit.unit_type === propertyType)
        && (rentLimit === null || Number(unit.monthly_rent) <= rentLimit),
      )
      return locationMatches && unitMatches
    })
  }, [maxRent, properties, propertyType, search])

  function notify(message) {
    setNotice(message)
    setError('')
    window.setTimeout(() => setNotice(''), 4500)
  }

  async function submitAuth(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const fields = Object.fromEntries(new FormData(event.currentTarget).entries())
    try {
      if (authMode === 'register') {
        const result = await api('/api/auth/register/', { method: 'POST', body: fields })
        setVerificationEmail(result.email_sent ? fields.email : '')
        setLoginIdentifier(fields.username || fields.email)
        setAuthMode('login')
        notify(result.email_sent
          ? 'Account created. You can sign in now. A verification email was also sent.'
          : 'Account created. You can sign in now.')
        return
      }
      const result = await api('/api/auth/login/', { method: 'POST', body: fields })
      setUser(result.user)
      setLoginIdentifier('')
      setAuthMode('')
      setPage('dashboard')
      notify('You are signed in.')
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy(false)
    }
  }

  async function resendVerification() {
    if (!verificationEmail) return
    setBusy(true)
    setError('')
    try {
      const result = await api('/api/auth/resend-verification/', {
        method: 'POST',
        body: { email: verificationEmail },
      })
      notify(result.detail)
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy(false)
    }
  }

  async function initiateMpesa(event) {
    event.preventDefault()
    const fields = Object.fromEntries(new FormData(event.currentTarget).entries())
    setBusy(true)
    setError('')
    try {
      const result = await api('/api/payments/mpesa/initiate/', {
        method: 'POST',
        body: fields,
      })
      notify(result.customer_message)
      return result.checkout_request_id
    } catch (requestError) {
      setError(requestError.message)
      return ''
    } finally {
      setBusy(false)
    }
  }

  async function signOut() {
    try {
      await api('/api/auth/logout/', { method: 'POST' })
      setUser(null)
      setPage('properties')
      setSummary(null)
      notify('You have signed out.')
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  async function submitForm(event, path, method = 'POST', onSuccess) {
    event.preventDefault()
    const formElement = event.currentTarget
    setBusy(true)
    setError('')
    try {
      const form = Object.fromEntries(new FormData(formElement).entries())
      if (path.startsWith('/api/tenancies/') && form.end_date === '') form.end_date = null
      await api(path, { method, body: form })
      formElement.reset()
      notify('Saved successfully.')
      if (onSuccess) await onSuccess()
      else await loadPage()
      await loadProperties()
      return true
    } catch (requestError) {
      setError(requestError.message)
      return false
    } finally {
      setBusy(false)
    }
  }

  async function submitProperty(event) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.currentTarget).entries())
    values.is_published = values.is_published === 'on'
    setBusy(true)
    try {
      await api(editingProperty ? `/api/properties/${editingProperty.id}/` : '/api/properties/', {
        method: editingProperty ? 'PATCH' : 'POST',
        body: values,
      })
      setShowPropertyForm(false)
      setEditingProperty(null)
      await loadProperties()
      await loadPage()
      notify('Property saved.')
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy(false)
    }
  }

  async function removeProperty(property) {
    if (!window.confirm(`Delete "${property.name}"?`)) return
    try {
      await api(`/api/properties/${property.id}/`, { method: 'DELETE' })
      await loadProperties()
      await loadPage()
      notify('Property deleted.')
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  async function runAction(path, message, body = {}, method = 'POST') {
    try {
      await api(path, { method, ...(method === 'DELETE' ? {} : { body }) })
      await loadPage()
      notify(message)
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  function openProperty(property) {
    setSelectedProperty(property)
    setPage('property-detail')
  }

  function navigate(destination) {
    setPage(destination)
    setSelectedProperty(null)
    setSidebarOpen(false)
  }

  const navigation = user ? (
    isAdmin ? [
      ['dashboard', 'Operations dashboard'],
      ['reviews', 'Review moderation'],
      ['admin-records', 'Manage records'],
    ] : manager ? [
      ['dashboard', 'Dashboard'],
      ['my-properties', 'My properties'],
      ['tenancies', 'Tenancies'],
      ['bookings', 'Bookings'],
      ['payments', 'Payments'],
      ['deposits', 'Deposits'],
      ['maintenance', 'Maintenance'],
      ['providers', 'Service providers'],
    ] : [
      ['dashboard', 'Dashboard'],
      ['properties', 'Find a home'],
      ['bookings', 'My bookings'],
      ['payments', 'Payments'],
      ['maintenance', 'Maintenance'],
      ['providers', 'Service providers'],
      ['notifications', 'Notifications'],
    ]
  ) : [['properties', 'Find a home']]

  return (
    <div className={user ? 'app-shell workspace-shell' : 'app-shell public-shell'}>
      {user && <Sidebar
        user={user}
        role={role}
        navigation={navigation}
        page={page}
        apiUrl={API}
        isOpen={sidebarOpen}
        onNavigate={navigate}
        onSignOut={signOut}
        onClose={() => setSidebarOpen(false)}
      />}

      <div className="app-main">
        <Header
          user={user}
          role={role}
          search={search}
          setSearch={setSearch}
          onNavigate={navigate}
          sidebarOpen={sidebarOpen}
          onToggleSidebar={() => setSidebarOpen(open => !open)}
          onOpenAuth={setAuthMode}
          apiUrl={API}
        />

        <main>
        {notice && <div className="toast success" role="status">{notice}<button onClick={() => setNotice('')} aria-label="Dismiss">×</button></div>}
        {error && <div className="toast error" role="alert">{error}<button onClick={() => setError('')} aria-label="Dismiss">×</button></div>}
        {page === 'properties' && (
          <PropertyBrowser
            properties={filteredProperties}
            search={search}
            setSearch={setSearch}
            propertyType={propertyType}
            setPropertyType={setPropertyType}
            maxRent={maxRent}
            setMaxRent={setMaxRent}
            onOpen={openProperty}
            onOpenAuth={setAuthMode}
          />
        )}
        {page === 'property-detail' && selectedProperty && (
          <PropertyDetail property={selectedProperty} user={user} onBack={() => setPage('properties')} onBook={values => runAction('/api/bookings/', 'Viewing request sent.', values)} onNotify={notify} onError={setError} />
        )}
        {page === 'reviews' && <ReviewsCenter user={user} data={reviewData} onAction={async body => {
          try { await api('/api/reviews/', { method: 'POST', body }); await loadPage(); notify(body.action === 'reply' ? 'Review response saved.' : body.action === 'moderate' ? 'Review moderation updated.' : 'Review saved.') }
          catch (requestError) { setError(requestError.message) }
        }} />}
        {page === 'dashboard' && (
          <Dashboard user={user} summary={summary} properties={properties} reviewData={reviewData} onNavigate={setPage} onOpenProperty={openProperty} />
        )}
        {page === 'profile' && (
          <Profile user={user} onSaved={setUser} onNotify={notify} />
        )}
        {page === 'my-properties' && (
          <PropertyManagement
            properties={properties}
            showForm={showPropertyForm}
            editing={editingProperty}
            onAdd={() => { setEditingProperty(null); setShowPropertyForm(true) }}
            onEdit={property => { setEditingProperty(property); setShowPropertyForm(true) }}
            onDelete={removeProperty}
            onCancel={() => { setEditingProperty(null); setShowPropertyForm(false) }}
            onSubmit={submitProperty}
            onAddUnit={async (event, property) => submitForm(event, '/api/units/', 'POST', async () => { await loadProperties(); notify(`Unit added to ${property.name}.`) })}
            onUploadImage={async event => {
              event.preventDefault()
              const form = new FormData(event.currentTarget)
              const formElement = event.currentTarget
              try {
                await api('/api/property-images/', { method: 'POST', body: form })
                formElement.reset()
                await loadProperties()
                notify('Property photo uploaded.')
              } catch (requestError) { setError(requestError.message) }
            }}
            busy={busy}
          />
        )}
        {page === 'bookings' && <Bookings items={data} manager={manager} onAction={runAction} />}
        {page === 'payments' && <Payments items={data} charges={charges} tenancies={tenancies} deposits={deposits} manager={manager} phone={user?.phone} busy={busy} onMpesaInitiate={initiateMpesa} onPaymentUpdate={loadPage} onSubmit={submitForm} onGenerate={async () => {
          try { const result = await api('/api/rent-charges/', { method: 'POST', body: {} }); await loadPage(); notify(`${result.created} rent charge(s) generated.`) }
          catch (requestError) { setError(requestError.message) }
        }} />}
        {page === 'tenancies' && <Tenancies items={data} properties={properties} tenants={tenants} onSubmit={submitForm} onEnd={id => runAction(`/api/tenancies/${id}/end/`, 'Tenancy ended.')} onUpdate={(event, id) => submitForm(event, `/api/tenancies/${id}/`, 'PATCH')} onDelete={id => runAction(`/api/tenancies/${id}/`, 'Tenancy deleted.', {}, 'DELETE')} busy={busy} />}
        {page === 'deposits' && <Deposits items={data} tenancies={tenancies} manager={manager} onSubmit={submitForm} busy={busy} />}
        {page === 'providers' && <Providers items={data} tenancies={tenancies} manager={manager} onSubmit={submitForm} onRequest={event => submitForm(event, '/api/maintenance/', 'POST', async () => {
          setPage('maintenance')
          notify('Service request sent to the provider and landlord.')
        })} busy={busy} />}
        {page === 'maintenance' && <Maintenance items={data} tenancies={tenancies} manager={manager} onSubmit={submitForm} onUpdate={async (id, statusValue) => {
          try { await api(`/api/maintenance/${id}/`, { method: 'PATCH', body: { status: statusValue } }); await loadPage(); notify('Request updated.') }
          catch (requestError) { setError(requestError.message) }
        }} busy={busy} />}
        {page === 'notifications' && <Notifications items={data} onRead={async id => {
          try { await api(`/api/notifications/${id}/read/`, { method: 'POST', body: {} }); await loadPage() }
          catch (requestError) { setError(requestError.message) }
        }} />}
        </main>
        <Footer />
      </div>

      {authMode && (
        <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setAuthMode('') }}>
          <section className="auth-modal" role="dialog" aria-modal="true" aria-labelledby="auth-title">
            <button className="modal-close" onClick={() => setAuthMode('')} aria-label="Close">×</button>
            <p className="eyebrow">WELCOME TO HAVENRENT</p>
            <h2 id="auth-title">{authMode === 'login' ? 'Sign in to your account' : 'Create your account'}</h2>
            <form onSubmit={submitAuth} className="form-stack">
              {authMode === 'register' && <>
                <Field label="First name" name="first_name" required />
                <Field label="Last name" name="last_name" />
                <Field label="Username" name="username" required />
                <Field label="Email" name="email" type="email" required />
                <Field label="Phone" name="phone" />
                <label className="field"><span>Account type</span><select name="role" value={googleRole} onChange={event => setGoogleRole(event.target.value)}><option value="TENANT">Tenant</option><option value="LANDLORD">Landlord</option></select></label>
              </>}
              {authMode === 'login' && <label className="field"><span>Account type for a new Google account</span><select value={googleRole} onChange={event => setGoogleRole(event.target.value)}><option value="TENANT">Tenant</option><option value="LANDLORD">Landlord</option></select></label>}
              {authMode === 'login' && <Field label="Username or email" name="username" required autoComplete="username" defaultValue={loginIdentifier} />}
              <Field label="Password" name="password" type="password" required autoComplete={authMode === 'login' ? 'current-password' : 'new-password'} />
              <button className="button button-dark button-wide" disabled={busy}>{busy ? 'Please wait…' : authMode === 'login' ? 'Sign in' : 'Create account'}</button>
            </form>
            <div className="google-auth">
              <span>or</span>
              <button className="button button-outline button-wide" type="button" onClick={() => { window.location.assign(`${API}/api/auth/google/start/?role=${googleRole}`) }}>
                <strong className="google-mark" aria-hidden="true">G</strong> Continue with Google
              </button>
            </div>
            {authMode === 'login' && verificationEmail && <button className="button button-outline button-wide verification-resend" type="button" onClick={resendVerification} disabled={busy}>Resend verification email</button>}
            <p className="switch-auth">{authMode === 'login' ? 'New here?' : 'Already registered?'} <button onClick={() => setAuthMode(authMode === 'login' ? 'register' : 'login')}>{authMode === 'login' ? 'Create an account' : 'Sign in'}</button></p>
          </section>
        </div>
      )}
    </div>
  )
}

function PropertyBrowser({
  properties,
  search,
  setSearch,
  propertyType,
  setPropertyType,
  maxRent,
  setMaxRent,
  onOpen,
  onOpenAuth,
}) {
  function scrollToListings(event) {
    event.preventDefault()
    document.getElementById('listings')?.scrollIntoView({ behavior: 'smooth' })
  }

  return (
    <div className="public-home">
      <section className="public-hero" id="home" style={{ '--hero-image': `url("${HERO_IMAGE}")` }}>
        <div className="public-hero-copy">
          <p className="eyebrow">A BETTER WAY TO FIND HOME</p>
          <h1>Find Your <em>Perfect Home</em></h1>
          <p className="hero-description">Discover verified rental homes, book viewings and manage your rent with confidence.</p>
          <a className="button button-gold" href="#listings">Explore Properties <span aria-hidden="true">{"\u2192"}</span></a>
        </div>
        <form className="home-search-bar" onSubmit={scrollToListings}>
          <label className="home-search-field">
            <span className="home-search-label">Location</span>
            <span className="home-search-control"><span aria-hidden="true">{"\u2316"}</span><input value={search} onChange={event => setSearch(event.target.value)} placeholder="Town or neighbourhood" aria-label="Search by location" /></span>
          </label>
          <label className="home-search-field">
            <span className="home-search-label">Property type</span>
            <span className="home-search-control"><span aria-hidden="true">{"\u2302"}</span><select value={propertyType} onChange={event => setPropertyType(event.target.value)} aria-label="Property type">
              <option value="">Any type</option>
              <option value="SINGLE_ROOM">Single room</option>
              <option value="BEDSITTER">Bedsitter</option>
              <option value="ONE_BEDROOM">One bedroom</option>
              <option value="TWO_BEDROOM">Two bedroom</option>
              <option value="OTHER">Other</option>
            </select></span>
          </label>
          <label className="home-search-field">
            <span className="home-search-label">Maximum rent</span>
            <span className="home-search-control"><span aria-hidden="true">{"\u25a3"}</span><input type="number" min="0" step="500" value={maxRent} onChange={event => setMaxRent(event.target.value)} placeholder="Any budget" aria-label="Maximum monthly rent" /></span>
          </label>
          <button type="submit" className="home-search-submit"><span aria-hidden="true">{"\u2315"}</span> Search homes</button>
        </form>
      </section>
      <section className="home-features" aria-label="Rental service features">
        <a className="home-feature-card" href="#listings"><span className="home-feature-icon" aria-hidden="true">{"\u2713"}</span><span className="home-feature-copy"><strong>Verified listings</strong><small>Homes reviewed by our team</small></span></a>
        <button type="button" className="home-feature-card" onClick={() => onOpenAuth('login')}><span className="home-feature-icon" aria-hidden="true">{"\u2b21"}</span><span className="home-feature-copy"><strong>Secure payments</strong><small>Manage rent with confidence</small></span></button>
        <a className="home-feature-card" href="#contact"><span className="home-feature-icon" aria-hidden="true">{"\u260f"}</span><span className="home-feature-copy"><strong>Tenant support</strong><small>Help when you need it</small></span></a>
        <a className="home-feature-card" href="#listings"><span className="home-feature-icon" aria-hidden="true">{"\u25a3"}</span><span className="home-feature-copy"><strong>Easy viewings</strong><small>Book directly from a listing</small></span></a>
      </section>
      <section className="listing-section home-listing-section" id="listings">
        <div className="home-listing-inner">
          <div className="section-heading"><div><p className="eyebrow">HAND-PICKED FOR YOU</p><h2>Featured Properties</h2><p className="home-listing-intro">Explore some of the latest homes available to rent.</p></div><button className="home-view-all" onClick={() => { setSearch(''); setPropertyType(''); setMaxRent('') }}>View all properties <span aria-hidden="true">→</span></button></div>
          <div className="home-property-grid">
            {properties.map(property => <HomePropertyCard key={property.id} property={property} onOpen={onOpen} />)}
            <article className="reference-property-cta">
              <span className="reference-cta-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M7 14a5 5 0 1 1 4.9-6H22v4h-3v3h-3v3h-4.1A5 5 0 0 1 7 14Zm0-2a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z" /></svg></span>
              <h3>Ready to find your next home?</h3>
              <p>Browse available rentals and request a viewing that works for you.</p>
              <a href="#listings" onClick={() => { setSearch(''); setPropertyType(''); setMaxRent('') }}>Explore all homes <span aria-hidden="true">→</span></a>
            </article>
          </div>
          {properties.length === 0 && <p className="home-listing-empty">New homes will appear here as soon as they are listed.</p>}
        </div>
      </section>
      <section className="home-about" id="about">
        <div className="home-about-inner">
          <div><p className="eyebrow">RENTING MADE SIMPLE</p><h2>One place to find a home and manage your rental.</h2></div>
          <p>Compare available homes, arrange viewings, make secure rent payments and keep in touch with your landlord from one trusted workspace.</p>
          <a href="#listings">Start exploring <span aria-hidden="true">→</span></a>
        </div>
      </section>
    </div>
  )
}

function HomePropertyCard({ property, onOpen }) {
  const units = property.units || []
  const availableUnits = property.vacant_units ?? units.filter(unit => !unit.is_occupied).length
  const rents = units.filter(unit => !unit.is_occupied).map(unit => Number(unit.monthly_rent)).filter(Number.isFinite)
  const lowestRent = rents.length ? Math.min(...rents) : null
  const image = property.images?.find(item => item.image_url)?.image_url

  return <article className="reference-property-card">
    <button type="button" className="reference-property-image" onClick={() => onOpen(property)} aria-label={`View ${property.name}`}>
      {image ? <PropertyPhoto src={image} alt={`Photo of ${property.name}`} /> : <span className="reference-property-placeholder" aria-hidden="true">⌂</span>}
      <span className="reference-property-badge">For rent</span>
    </button>
    <div className="reference-property-info">
      <p className="reference-property-location"><span aria-hidden="true">⌖</span> {[property.town, property.county].filter(Boolean).join(', ') || property.location}</p>
      <h3><button type="button" onClick={() => onOpen(property)}>{property.name}</button></h3>
      <div className="reference-property-meta"><span>{availableUnits} available</span><strong>{lowestRent !== null && lowestRent > 0 ? `KSh ${lowestRent.toLocaleString()}` : 'Contact for rent'}{lowestRent !== null && lowestRent > 0 && <small> / month</small>}</strong></div>
    </div>
  </article>
}

function PropertyDetail({ property, user, onBack, onBook, onNotify, onError }) {
  const [reviewData, setReviewData] = useState(null)
  const vacant = property.units?.filter(unit => !unit.is_occupied) || []
  const photos = property.images?.filter(image => image.image_url) || []

  const loadReviews = useCallback(async () => {
    try { setReviewData(await api(`/api/properties/${property.id}/reviews/`)) }
    catch (requestError) { onError(requestError.message) }
  }, [onError, property.id])

  useEffect(() => {
    api(`/api/properties/${property.id}/reviews/`).then(setReviewData).catch(e => onError(e.message))
  }, [property.id, onError])

  async function saveReview(event, kind, tenancy) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.currentTarget).entries())
    try {
      await api(`/api/properties/${property.id}/reviews/`, {
        method: 'POST',
        body: { kind, tenancy, rating: values.rating, review: values.review },
      })
      await loadReviews()
      onNotify(`${kind === 'property' ? 'Property' : 'Service'} review saved.`)
    } catch (requestError) { onError(requestError.message) }
  }

  async function reportReview(kind, reviewId) {
    try {
      await api('/api/reviews/', { method: 'POST', body: { action: 'report', kind, review_id: reviewId } })
      onNotify('Review reported to the admin team.')
    } catch (requestError) { onError(requestError.message) }
  }
  return <section className="page-wrap">
    <button className="back-link" onClick={onBack}>← Back to properties</button>
    <div className="detail-layout"><div>
      <p className="eyebrow">{property.town}, {property.county}</p><h1>{property.name}</h1>
      <div className="detail-gallery">
        {photos.length ? photos.map(image => <PropertyPhoto key={image.id} src={image.image_url} alt={`Photo of ${property.name}`} />) : <div className="detail-gallery-empty"><span aria-hidden="true">⌂</span><strong>Property photos will appear here</strong></div>}
      </div>
      <p className="detail-description">{property.description || 'Well-maintained rental homes, ready for their next residents.'}</p>
      <div className="detail-facts"><span>{property.location}</span><span>{vacant.length} vacant units</span></div>
      <h2 className="subheading">Available units</h2>
      <div className="unit-list">{property.units?.map(unit => <article className="unit-row" key={unit.id}>
        <div><strong>{unit.unit_number}</strong><span>{unit.type_label || unit.unit_type.replaceAll('_', ' ').toLowerCase()}</span></div>
        <div><strong>KSh {Number(unit.monthly_rent).toLocaleString()}</strong><span>per month</span></div>
        <span className={unit.is_occupied ? 'status-pill muted-pill' : 'status-pill'}>{unit.is_occupied ? 'Occupied' : 'Available'}</span>
        {user?.role === 'TENANT' && !unit.is_occupied && <form onSubmit={event => {
          event.preventDefault()
          const values = Object.fromEntries(new FormData(event.currentTarget).entries())
          onBook({ ...values, unit: unit.id })
        }} className="booking-inline">
          <input name="requested_viewing_date" type="date" required aria-label="Requested viewing date" />
          <input name="message" placeholder="Optional note" aria-label="Note to landlord" />
          <button className="button button-dark button-small">Request viewing</button>
        </form>}
      </article>)}</div>
      {!user && <p className="inline-hint">Sign in as a tenant to request a viewing.</p>}
    </div><aside className="detail-aside"><h3>Interested in this property?</h3><p>Choose an available unit and send a viewing request. The property manager will respond to your account.</p><strong>{photos.length} photo{photos.length === 1 ? '' : 's'} available</strong></aside></div>
    <section className="panel reviews-public">
      <div className="widget-heading"><div><p className="eyebrow">TENANT FEEDBACK</p><h2>Property reviews</h2></div><strong>{reviewData?.average_rating ? `${Number(reviewData.average_rating).toFixed(1)} / 5` : 'No ratings yet'} · {reviewData?.review_count || 0} reviews</strong></div>
      {(reviewData?.property_reviews || []).map(review => <article className="review-card" key={`property-${review.id}`}>
        <div><strong>{review.tenant_name}</strong><span className="review-stars" aria-label={`${review.rating} out of 5 stars`}>{'★'.repeat(review.rating)}{'☆'.repeat(5 - review.rating)}</span></div>
        <p>{review.review || 'Rating only'}</p>
        {review.response && <p className="review-response"><strong>Landlord response:</strong> {review.response}</p>}
        {user && review.tenant_id !== user.id && <button className="button button-outline button-small" onClick={() => reportReview('property', review.id)}>Report review</button>}
      </article>)}
      {(reviewData?.property_reviews || []).length === 0 && <p className="widget-empty">No property reviews yet.</p>}
      <div className="widget-heading service-review-heading"><div><p className="eyebrow">RENTAL MANAGEMENT</p><h2>Service reviews</h2></div><strong>{reviewData?.service_average_rating ? `${Number(reviewData.service_average_rating).toFixed(1)} / 5` : 'No ratings yet'} · {reviewData?.service_review_count || 0} reviews</strong></div>
      {(reviewData?.service_reviews || []).map(review => <article className="review-card" key={`service-${review.id}`}>
        <div><strong>{review.tenant_name}</strong><span className="review-stars">{'★'.repeat(review.rating)}{'☆'.repeat(5 - review.rating)}</span></div>
        <p>{review.review || 'Rating only'}</p>
        {review.response && <p className="review-response"><strong>Landlord response:</strong> {review.response}</p>}
        {user && review.tenant_id !== user.id && <button className="button button-outline button-small" onClick={() => reportReview('service', review.id)}>Report review</button>}
      </article>)}
      {(reviewData?.service_reviews || []).length === 0 && <p className="widget-empty">No rental service reviews yet.</p>}
      {user?.role === 'TENANT' && reviewData?.tenancies?.map(tenancy => <div className="review-editors" key={tenancy.id}>
        <h3>Your tenancy: {tenancy.unit_label}</h3>
        <ReviewForm kind="property" tenancy={tenancy.id} initial={tenancy.property_review} onSave={saveReview} />
        <ReviewForm kind="service" tenancy={tenancy.id} initial={tenancy.service_review} onSave={saveReview} />
      </div>)}
      {user?.role === 'TENANT' && !reviewData?.tenancies?.length && <p className="form-note">An assigned tenancy at this property is required to leave a review.</p>}
    </section>
  </section>
}

function ReviewForm({ kind, tenancy, initial, onSave }) {
  const label = kind === 'property' ? 'Property rating and comment' : 'Rental service rating and comment'
  return <form className="review-editor" onSubmit={event => onSave(event, kind, tenancy)}>
    <h4>{label}</h4>
    <label className="field"><span>Rating</span><select name="rating" required defaultValue={initial?.rating || ''}><option value="">Choose stars</option>{[1, 2, 3, 4, 5].map(value => <option value={value} key={value}>{value} star{value === 1 ? '' : 's'}</option>)}</select></label>
    <label className="field"><span>Comment</span><textarea name="review" rows="3" defaultValue={initial?.review || ''} /></label>
    <button className="button button-dark button-small" type="submit">{initial ? 'Update review' : 'Submit review'}</button>
  </form>
}

function ReviewsCenter({ user, data, onAction }) {
  const manager = ['LANDLORD', 'CARETAKER', 'ADMIN'].includes(user?.role)
  if (!data) return <section className="page-wrap"><Empty title="Loading reviews" message="Your reviews are being loaded." /></section>
  if (!manager) return <section className="page-wrap"><div className="page-heading"><div><p className="eyebrow">YOUR FEEDBACK</p><h1>My reviews</h1><p className="muted">Review the property and rental service separately for each tenancy.</p></div></div>
    {(data.tenancies || []).map(tenancy => <article className="panel review-tenancy" key={tenancy.id}><div className="widget-heading"><div><p className="eyebrow">{tenancy.status}</p><h2>{tenancy.property_name}</h2><p className="muted">{tenancy.unit_label}</p></div></div>
      <ReviewForm kind="property" tenancy={tenancy.id} initial={tenancy.property_review} onSave={(event, kind, id) => submitReviewForm(event, kind, id, onAction)} />
      <ReviewForm kind="service" tenancy={tenancy.id} initial={tenancy.service_review} onSave={(event, kind, id) => submitReviewForm(event, kind, id, onAction)} />
      {tenancy.property_review?.response && <p className="review-response"><strong>Landlord response:</strong> {tenancy.property_review.response}</p>}
      {tenancy.service_review?.response && <p className="review-response"><strong>Service response:</strong> {tenancy.service_review.response}</p>}
    </article>)}
    {!data.tenancies?.length && <Empty title="No tenancies yet" message="You can review properties and service after a tenancy is assigned to your account." />}
  </section>

  const reviews = data.reviews || []
  return <section className="page-wrap"><div className="page-heading"><div><p className="eyebrow">TENANT FEEDBACK</p><h1>{user?.role === 'ADMIN' ? 'Review moderation' : 'Property and service reviews'}</h1><p className="muted">{user?.role === 'ADMIN' ? 'Review tenant reports and moderate public review visibility.' : 'Read tenant feedback and respond for your properties.'}</p></div></div>
    {reviews.map(review => <article className="panel review-card" key={`${review.kind}-${review.id}`}><div><strong>{review.property_name}</strong><span className="review-stars">{'★'.repeat(review.rating)}{'☆'.repeat(5 - review.rating)}</span><span className="muted">{review.kind === 'property' ? 'Property' : 'Rental service'} · {review.tenant_name}</span></div>
      <p>{review.review || 'Rating only'}</p>{review.response && <p className="review-response"><strong>Response:</strong> {review.response}</p>}
      {user?.role === 'ADMIN' && review.is_reported && <form className="review-moderation-action" onSubmit={event => { event.preventDefault(); onAction({ action: 'moderate', kind: review.kind, review_id: review.id, is_hidden: !review.is_hidden }) }}><span>{review.is_hidden ? 'Hidden' : 'Reported'}</span><button className="button button-outline button-small">{review.is_hidden ? 'Restore review' : 'Hide review'}</button></form>}
      <form className="review-editor" onSubmit={event => { event.preventDefault(); onAction({ action: 'reply', kind: review.kind, review_id: review.id, response: new FormData(event.currentTarget).get('response') }) }}><label className="field"><span>{user?.role === 'ADMIN' ? 'Admin reply' : 'Reply to tenant'}</span><textarea name="response" rows="2" defaultValue={review.response || ''} required /></label><button className="button button-dark button-small">Save response</button></form>
    </article>)}
    {!reviews.length && <Empty title="No reviews yet" message={user?.role === 'ADMIN' ? 'Reported tenant reviews will appear here.' : 'Tenant reviews for your properties will appear here.'} />}
  </section>
}

function submitReviewForm(event, kind, tenancy, onAction) {
  event.preventDefault()
  const values = Object.fromEntries(new FormData(event.currentTarget).entries())
  onAction({ action: 'submit', kind, tenancy, rating: values.rating, review: values.review })
}

function Dashboard({ user, summary, properties, reviewData, onNavigate, onOpenProperty }) {
  const [bookingsList, setBookingsList] = useState([])
  const [paymentsList, setPaymentsList] = useState([])
  const [maintenanceList, setMaintenanceList] = useState([])
  const [depositList, setDepositList] = useState([])
  const role = user?.role || 'TENANT'
  const isAdmin = role === 'ADMIN'

  useEffect(() => {
    let active = true
    Promise.all([
      api('/api/bookings/').catch(() => []),
      api('/api/payments/').catch(() => []),
      api('/api/maintenance/').catch(() => []),
      isAdmin ? api('/api/deposits/').catch(() => []) : Promise.resolve([]),
    ]).then(([bookings, payments, maintenance, deposits]) => {
      if (!active) return
      setBookingsList(list(bookings))
      setPaymentsList(list(payments))
      setMaintenanceList(list(maintenance))
      setDepositList(list(deposits))
    })
    return () => { active = false }
  }, [isAdmin])

  if (!user) return <section className="page-wrap"><Empty title="Sign in to continue" message="Your personalized dashboard is available after signing in." /></section>
  const isManager = ['LANDLORD', 'CARETAKER', 'ADMIN'].includes(role)
  const collected = Number(summary?.payments_total || 0)
  const outstanding = Number(summary?.outstanding_balance || 0)
  const rentOutstanding = Number(summary?.rent_outstanding_balance || 0)
  const depositOutstanding = Number(summary?.deposit_outstanding_balance || 0)
  const paymentTotal = collected + outstanding
  const paidPercent = paymentTotal ? Math.round(collected / paymentTotal * 100) : 0
  const units = Number(summary?.units || 0)
  const occupied = Number(summary?.occupied || 0)
  const vacant = Number(summary?.vacant || 0)
  const occupancy = units ? Math.round(occupied / units * 100) : 0
  const activeTenancy = summary?.tenancies?.find(tenancy => tenancy.status === 'ACTIVE')
  const bannerImage = properties?.find(property =>
    property.name === summary?.current_property && property.images?.[0]?.image_url,
  )?.images[0]?.image_url || properties?.find(property =>
    property.images?.[0]?.image_url,
  )?.images[0]?.image_url
  const featuredProperties = (properties || [])
    .filter(property => isManager || property.is_published !== false)
    .filter(property => isManager || Number(property.vacant_units || 0) > 0)
    .slice(0, 3)

  const DASHBOARD_ICONS = {
    '⌂': <i className="fa-solid fa-house" />,
    '▤': <i className="fa-solid fa-building" />,
    '♧': <i className="fa-solid fa-user" />,
    '▣': <i className="fa-solid fa-money-bill-wave" />,
    '▦': <i className="fa-regular fa-calendar-check" />,
    '♙': <i className="fa-solid fa-key" />,
    '◷': <i className="fa-regular fa-clock" />,
    '+': <i className="fa-solid fa-plus" />,
    '＋': <i className="fa-solid fa-plus" />,
    '⚒': <i className="fa-solid fa-screwdriver-wrench" />,
    '◇': <i className="fa-solid fa-vault" />,
    '✳': <i className="fa-solid fa-star" />,
    '◔': <i className="fa-regular fa-calendar" />,
  }

  const items = isAdmin ? [
    ['Landlords', summary?.landlords || 0, '♙'],
    ['Tenants', summary?.tenants || 0, '♧'],
    ['Properties', summary?.properties || 0, '⌂'],
    ['Rental Units', summary?.units || 0, '▤'],
    ['Pending Bookings', summary?.bookings_pending || 0, '▦'],
  ] : isManager ? [
    ['Properties', summary?.properties || 0, '⌂'],
    ['Rental units', units, '▤'],
    ['Occupied units', occupied, '▤'],
    ['Active tenants', summary?.tenants || 0, '♧'],
    ['Pending bookings', summary?.bookings_pending || 0, '▦'],
  ] : [
    ['Current property', summary?.current_property || 'Not rented', '⌂'],
    ['Unit number', summary?.current_unit || '—', '▤'],
    ['Rent outstanding', `KSh ${rentOutstanding.toLocaleString()}`, '▣'],
    ['Deposit outstanding', `KSh ${depositOutstanding.toLocaleString()}`, '◇'],
    ['Total due', `KSh ${outstanding.toLocaleString()}`, '◷'],
    ['Next payment date', summary?.next_payment_date ? new Date(`${summary.next_payment_date}T00:00:00`).toLocaleDateString() : 'Not scheduled', '▦'],
  ]

  const openMaintenance = maintenanceList
    .filter(item => !['RESOLVED', 'CLOSED'].includes(item.status)).length
  const actions = isAdmin ? [
    ['my-properties', 'Manage Properties', '⌂'],
    ['tenancies', 'Manage Tenancies', '♙'],
    ['bookings', 'View Bookings', '▦'],
    ['payments', 'Track Payments', '▣'],
    ['maintenance', 'Maintenance', '⚒'],
    ['reviews', 'Moderate Reviews', '✳'],
  ] : isManager ? [
    ['tenancies', 'Manage tenancies', '♙'],
    ['payments', 'Record payment', '▣'],
    ['maintenance', `Maintenance (${openMaintenance})`, '⚒'],
    ['deposits', 'Deposit ledger', '◇'],
    ['my-properties', 'Property feedback', '✳'],
    ['providers', 'Service providers', '♧'],
  ] : [
    ['properties', 'Browse properties', '⌂'],
    ['bookings', 'My bookings', '▦'],
    ['payments', 'Payments', '▣'],
    ['reviews', 'My reviews', '✳'],
    ['maintenance', 'Maintenance', '⚒'],
    ['notifications', 'Notifications', '♧'],
  ]

  const monthlyActivity = summary?.monthly_activity || []
  const STATUS_DISPLAY = {
    PENDING: 'Pending', APPROVED: 'Approved', REJECTED: 'Rejected',
    CANCELLED: 'Cancelled', COMPLETED: 'Completed',
  }
  const recentBookings = [...bookingsList]
    .sort((a, b) => new Date(b.created_at) - new Date(a.created_at)).slice(0, 5)
  const recentPayments = [...paymentsList]
    .sort((a, b) => new Date(b.paid_at || 0) - new Date(a.paid_at || 0)).slice(0, 5)
  const recentMaintenance = [...maintenanceList]
    .sort((a, b) => new Date(b.created_at) - new Date(a.created_at)).slice(0, 5)

  const adminTransactions = isAdmin ? [
    ...paymentsList.map(payment => ({
      type: 'PAYMENT',
      id: payment.id,
      tenant: payment.tenant_name || payment.tenant,
      unit: payment.unit_label,
      amount: payment.amount,
      method: payment.method === 'MPESA' ? 'M-Pesa' : payment.method === 'CASH' ? 'Cash' : 'Bank',
      status: payment.status,
      date: payment.paid_at,
    })),
    ...depositList.map(entry => ({
      type: 'DEPOSIT',
      id: entry.id,
      tenant: entry.tenant,
      unit: entry.unit,
      amount: entry.amount,
      kind: entry.transaction_type === 'RECEIVED' ? 'Received' : entry.transaction_type === 'DEDUCTION' ? 'Deduction' : 'Refund',
      date: entry.created_at,
    })),
  ].sort((a, b) => new Date(b.date || 0) - new Date(a.date || 0)).slice(0, 8) : []
  const adminPaymentCount = monthlyActivity.map(item => Number(item.payment_count || 0))
  const adminBookingCount = monthlyActivity.map(item => Number(item.bookings || 0))
  const collectionTotals = monthlyActivity.map(item => Number(item.payments || 0))
  const chargeTotals = monthlyActivity.map(item => Number(item.charges || 0))
  const trendMaximum = Math.max(
    1,
    ...(isAdmin ? [...adminPaymentCount, ...adminBookingCount] : [...collectionTotals, ...chargeTotals]),
  )

  return <section className={`page-wrap dashboard-page dashboard-${role.toLowerCase()}`}>
    <div className="welcome-banner" style={bannerImage ? { backgroundImage: `linear-gradient(100deg, #0b2347f2, #0b315fbb 58%, #0b315f55), url("${bannerImage}")` } : undefined}>
      <div>
        <p className="eyebrow">{isAdmin ? 'ADMINISTRATION' : isManager ? 'LANDLORD WORKSPACE' : 'TENANT SPACE'}</p>
        <h1>Welcome back, <em>{user.name.split(' ')[0]}!</em></h1>
        <p>{isAdmin ? 'Oversee landlords, tenants, bookings and platform activity from one place.' : isManager ? 'Manage your properties and track your rental activity from your dashboard.' : 'Manage your tenancy, payments, and rental details from one place.'}</p>
        {isManager && !isAdmin && <button className="button button-gold" onClick={() => onNavigate('my-properties')}>＋ Add Property</button>}
        {!isManager && <button className="button button-gold" onClick={() => onNavigate('properties')}>Browse Properties →</button>}
      </div>
      <div className="welcome-art" aria-hidden="true"><span>⌂</span></div>
    </div>

    <div className="stats-grid dashboard-stats">
      {items.map(([label, value, icon], index) => (
        <StatCard key={label} label={label} value={value} icon={icon} index={index} />
      ))}
    </div>

    {!isManager && <section className="panel tenant-review-panel">
      <div className="widget-heading"><div><p className="eyebrow">YOUR FEEDBACK</p><h2>Property and service reviews</h2></div><button className="button button-gold button-small" onClick={() => onNavigate('reviews')}>Add review</button></div>
      <details className="dashboard-review-toggle">
        <summary><span className="show-dashboard-reviews">Show reviews</span><span className="hide-dashboard-reviews">Hide reviews</span></summary>
        <div className="dashboard-review-list">
          {(reviewData?.tenancies || []).map(tenancy => <article className="review-card" key={tenancy.id}>
            <strong>{tenancy.property_name} - {tenancy.unit_label}</strong>
            <div className="dashboard-review-types">
              <p><b>Property:</b> {tenancy.property_review ? `${tenancy.property_review.rating}/5 - ${tenancy.property_review.review || 'Rating only'}` : 'Not reviewed yet'}</p>
              <p><b>Rental service:</b> {tenancy.service_review ? `${tenancy.service_review.rating}/5 - ${tenancy.service_review.review || 'Rating only'}` : 'Not reviewed yet'}</p>
            </div>
            <button className="button button-outline button-small" onClick={() => onNavigate('reviews')}>Add or edit reviews</button>
          </article>)}
          {!(reviewData?.tenancies || []).length && <p className="widget-empty">Reviews will appear here after a tenancy is assigned to your account.</p>}
        </div>
      </details>
    </section>}

    <div className="dashboard-widgets">
      <section className="panel rent-overview">
        <div className="widget-heading"><div><p className="eyebrow">{isAdmin ? 'PLATFORM ACTIVITY' : isManager ? 'FINANCIAL SUMMARY' : 'LAST SIX MONTHS'}</p><h2>{isAdmin ? 'Bookings & payments' : 'Rent overview'}</h2></div></div>
        <div className="dashboard-trend" role="img" aria-label={isAdmin ? 'Monthly payment and booking counts for the last six months' : 'Monthly rent payments and charges for the last six months'}>
          {(monthlyActivity.length ? monthlyActivity : Array.from({ length: 6 }, (_, index) => ({ month: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun'][index], payments: 0, charges: 0, payment_count: 0, bookings: 0 }))).map((item, index) => {
            const primary = isAdmin ? adminPaymentCount[index] || 0 : collectionTotals[index] || 0
            const secondary = isAdmin ? adminBookingCount[index] || 0 : chargeTotals[index] || 0
            return <div className="dashboard-trend-month" key={`${item.month}-${index}`} title={`${item.month}: ${isAdmin ? `${primary} payments, ${secondary} bookings` : `KSh ${primary.toLocaleString()} collected, KSh ${secondary.toLocaleString()} charged`}`}>
              <div className="dashboard-trend-bars">
                <span className="trend-bar-primary" style={{ height: `${Math.max(3, primary / trendMaximum * 100)}%` }} />
                <span className="trend-bar-secondary" style={{ height: `${Math.max(3, secondary / trendMaximum * 100)}%` }} />
              </div>
              <small>{item.month}</small>
            </div>
          })}
        </div>
        <div className="dashboard-trend-legend">
          <span><i className="trend-legend-primary" />{isAdmin ? 'Payments' : isManager ? 'Collected' : 'Payments'}</span>
          <span><i className="trend-legend-secondary" />{isAdmin ? 'Bookings' : isManager ? 'Charges' : 'Rent due'}</span>
        </div>
      </section>

      <section className="panel property-status">
        <div className="widget-heading"><div><p className="eyebrow">{isManager ? 'OCCUPANCY' : 'RENT STATUS'}</p><h2>{isManager ? 'Property status' : 'Payment status'}</h2></div></div>
        {isManager ? (
          <div className="status-chart">
            <div className="occupancy-donut" style={{ '--occupancy': `${occupancy}%` }}><span>{occupancy}%<small>Occupied</small></span></div>
            <ul><li><i className="legend-occupied" />Occupied ({occupied} units)</li><li><i className="legend-vacant" />Vacant ({vacant} units)</li></ul>
          </div>
        ) : (
          <div className="status-chart">
            <div className="occupancy-donut paid-donut" style={{ '--occupancy': `${paidPercent}%` }}><span>{paidPercent}%<small>Paid</small></span></div>
            <ul><li><i className="legend-occupied" />Paid (KSh {collected.toLocaleString()})</li><li><i className="legend-vacant" />Rent (KSh {rentOutstanding.toLocaleString()})</li><li><i className="legend-vacant" />Deposit (KSh {depositOutstanding.toLocaleString()})</li></ul>
          </div>
        )}
        {!isManager && <button className="dashboard-pay-link" onClick={() => onNavigate('payments')}>View payments / pay rent</button>}
        {isManager && <div className="dashboard-rental-list dashboard-occupancy-rows">
          <div className="dashboard-rental-row"><span>Open maintenance</span><strong>{summary?.maintenance_open || 0}</strong></div>
          <div className="dashboard-rental-row"><span>Unpaid rent charges</span><strong>KSh {rentOutstanding.toLocaleString()}</strong></div>
          <div className="dashboard-rental-row"><span>Outstanding deposits</span><strong>KSh {depositOutstanding.toLocaleString()}</strong></div>
          <div className="dashboard-rental-row"><span>Total outstanding</span><strong>KSh {outstanding.toLocaleString()}</strong></div>
          <div className="dashboard-rental-row"><span>Recorded rent payments</span><strong>KSh {collected.toLocaleString()}</strong></div>
        </div>}
      </section>

      <section className="panel recent-activity">
        <div className="widget-heading"><div><p className="eyebrow">LATEST REQUESTS</p><h2>Recent bookings</h2></div><button className="dashboard-view-all" onClick={() => onNavigate('bookings')}>All bookings →</button></div>
        {recentBookings.length ? (
          <ul className="dashboard-activity-list">
            {recentBookings.map(booking => (
              <li className="dashboard-activity-row" key={booking.id}>
                <span><strong>{isManager ? booking.tenant_name : `${booking.unit_label} · ${booking.requested_viewing_date}`}</strong><small>{isManager ? booking.requested_viewing_date : booking.landlord_response ? booking.landlord_response : `Viewing ${booking.requested_viewing_date}`}</small></span>
                <span className={`dashboard-pill${booking.status === 'PENDING' ? ' dashboard-pill-warning' : booking.status !== 'APPROVED' ? ' dashboard-pill-muted' : ''}`}>{STATUS_DISPLAY[booking.status] || booking.status}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="widget-empty">{isManager ? 'New viewing requests will appear here.' : 'You have no bookings yet. Browse available homes to request a viewing.'}</p>
        )}
      </section>
    </div>

    {isManager && role !== 'CARETAKER' && <div className="dashboard-widgets dashboard-secondary-grid">
      <section className="panel">
        <div className="widget-heading"><div><p className="eyebrow">TENANT FEEDBACK</p><h2>Property reviews</h2></div><button className="dashboard-view-all" onClick={() => onNavigate('reviews')}>Reply →</button></div>
        {(reviewData?.reviews || []).filter(review => review.kind === 'property').slice(0, 3).map(review => <article className="review-card" key={`${review.kind}-${review.id}`}><div><strong>{review.property_name} · {review.rating}/5</strong><span className="review-stars">{'★'.repeat(review.rating)}{'☆'.repeat(5 - review.rating)}</span></div><p>{review.tenant_name}{review.review ? ` · ${review.review}` : ''}</p></article>)}
        {!(reviewData?.reviews || []).filter(review => review.kind === 'property').length && <p className="widget-empty">Property reviews will appear here.</p>}
      </section>
      <section className="panel">
        <div className="widget-heading"><div><p className="eyebrow">RENTAL SERVICE</p><h2>Service reviews</h2></div><button className="dashboard-view-all" onClick={() => onNavigate('reviews')}>Reply →</button></div>
        {(reviewData?.reviews || []).filter(review => review.kind === 'service').slice(0, 3).map(review => <article className="review-card" key={`${review.kind}-${review.id}`}><div><strong>{review.property_name} · {review.rating}/5</strong><span className="review-stars">{'★'.repeat(review.rating)}{'☆'.repeat(5 - review.rating)}</span></div><p>{review.tenant_name}{review.review ? ` · ${review.review}` : ''}</p></article>)}
        {!(reviewData?.reviews || []).filter(review => review.kind === 'service').length && <p className="widget-empty">Service reviews will appear here.</p>}
      </section>
    </div>}

    {isAdmin && <div className="dashboard-widgets dashboard-secondary-grid">
      <section className="panel">
        <div className="widget-heading"><div><p className="eyebrow">FINANCIAL ACTIVITY</p><h2>Transactions</h2></div><button className="dashboard-view-all" onClick={() => onNavigate('payments')}>Payment history →</button></div>
        {adminTransactions.length ? (
          <ul className="dashboard-activity-list">
            {adminTransactions.map(item => (
              <li className="dashboard-activity-row" key={`${item.type}-${item.id}`}>
                <span><strong>{item.tenant} · KSh {Number(item.amount).toLocaleString()}</strong><small>{item.unit} · {item.type === 'DEPOSIT' ? `Deposit ${item.kind}` : `${item.method} payment`}</small></span>
                <span className={`dashboard-pill${item.type === 'DEPOSIT' && item.kind !== 'Received' ? ' dashboard-pill-warning' : item.type === 'PAYMENT' && item.status !== 'SUCCESS' ? ' dashboard-pill-muted' : ''}`}>{item.type === 'DEPOSIT' ? item.kind : item.status}</span>
              </li>
            ))}
          </ul>
        ) : <p className="widget-empty">Rent payments and deposit transactions will appear here.</p>}
      </section>
      <section className="panel">
        <div className="widget-heading"><div><p className="eyebrow">LATEST REQUESTS</p><h2>Recent bookings</h2></div><button className="dashboard-view-all" onClick={() => onNavigate('bookings')}>View bookings →</button></div>
        {recentBookings.length ? (
          <ul className="dashboard-activity-list">
            {recentBookings.map(booking => (
              <li className="dashboard-activity-row" key={booking.id}>
                <span><strong>{booking.tenant_name}</strong><small>{booking.unit_label} · {booking.requested_viewing_date}</small></span>
                <span className={`dashboard-pill${booking.status === 'PENDING' ? ' dashboard-pill-warning' : booking.status !== 'APPROVED' ? ' dashboard-pill-muted' : ''}`}>{STATUS_DISPLAY[booking.status] || booking.status}</span>
              </li>
            ))}
          </ul>
        ) : <p className="widget-empty">New viewing requests will appear here.</p>}
      </section>
      <section className="panel">
        <div className="widget-heading"><div><p className="eyebrow">PLATFORM REPORTS</p><h2>Reported reviews</h2></div><button className="dashboard-view-all" onClick={() => onNavigate('reviews')}>Moderate →</button></div>
        <div className="dashboard-rental-list">
          <div className="dashboard-rental-row"><span>Reported reviews awaiting moderation</span><strong>{summary?.reported_reviews || 0}</strong></div>
          <div className="dashboard-rental-row"><span>Unpaid rent charges</span><strong>{summary?.unpaid_charges || 0}</strong></div>
          <div className="dashboard-rental-row"><span>Open maintenance requests</span><strong>{summary?.maintenance_open || 0}</strong></div>
        </div>
      </section>
      <section className="panel">
        <div className="widget-heading"><div><p className="eyebrow">HOME CARE</p><h2>Recent maintenance</h2></div><button className="dashboard-view-all" onClick={() => onNavigate('maintenance')}>Open requests →</button></div>
        {recentMaintenance.length ? (
          <ul className="dashboard-activity-list">
            {recentMaintenance.map(item => (
              <li className="dashboard-activity-row" key={item.id}>
                <span><strong>{item.category}</strong><small>{item.tenant_name} · {item.unit_label}</small></span>
                <span className="dashboard-pill dashboard-pill-muted">{item.status}</span>
              </li>
            ))}
          </ul>
        ) : <p className="widget-empty">Maintenance requests will appear here.</p>}
      </section>
    </div>}

    {isManager && !isAdmin && recentPayments.length > 0 && <section className="panel dashboard-recent-payments">
      <div className="widget-heading"><div><p className="eyebrow">FINANCIAL ACTIVITY</p><h2>Recent payments</h2></div><button className="dashboard-view-all" onClick={() => onNavigate('payments')}>Payment history →</button></div>
      <div className="dashboard-table-wrap"><table className="dashboard-table">
        <thead><tr><th>Tenant</th><th>Property / unit</th><th>Amount</th><th>Method</th><th>Date</th></tr></thead>
        <tbody>
          {recentPayments.map(payment => (
            <tr key={payment.id}>
              <td>{payment.tenant_name}</td>
              <td>{payment.unit_label}</td>
              <td>KSh {Number(payment.amount).toLocaleString()}</td>
              <td>{payment.method}</td>
              <td>{payment.paid_at ? new Date(payment.paid_at).toLocaleDateString() : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </section>}

    {!isManager && <section className="panel current-rental">
      <div className="widget-heading"><div><p className="eyebrow">YOUR RENTAL</p><h2>Current property</h2></div><button className="dashboard-view-all" onClick={() => onNavigate('reviews')}>My reviews</button></div>
      {activeTenancy ? (
        <>
          <div className="current-rental-property"><div><strong>{summary.current_property || activeTenancy.unit_label}</strong><small>Unit {summary.current_unit || activeTenancy.unit_label} - KSh {Number(activeTenancy.monthly_rent).toLocaleString()} / month</small></div><span className="status-pill">Active</span></div>
          <div className="current-rental-details">
            <div><span>Next due date</span><strong>{summary.next_payment_date || 'No unpaid charge'}</strong></div>
            <div><span>Tenancy status</span><strong>{activeTenancy.status}</strong></div>
          </div>
        </>
      ) : (
        <><p className="widget-empty">No active tenancy is assigned to your account yet. Browse properties and contact a landlord to arrange a rental.</p><button className="dashboard-pay-link dashboard-find-home" onClick={() => onNavigate('properties')}>Find a home</button></>
      )}
    </section>}

    {!isManager && <div className="dashboard-widgets dashboard-secondary-grid">
      <section className="panel">
        <div className="widget-heading"><div><p className="eyebrow">PAYMENT HISTORY</p><h2>Recent payments</h2></div><button className="dashboard-view-all" onClick={() => onNavigate('payments')}>View all →</button></div>
        {recentPayments.length ? (
          <ul className="dashboard-activity-list">
            {recentPayments.map(payment => (
              <li className="dashboard-activity-row" key={payment.id}>
                <span><strong>KSh {Number(payment.amount).toLocaleString()} · {payment.status}</strong><small>{payment.method} · {payment.reference || 'No reference'}</small></span>
                <small>{payment.paid_at ? new Date(payment.paid_at).toLocaleDateString() : '—'}</small>
              </li>
            ))}
          </ul>
        ) : <p className="widget-empty">Your recorded payments will appear here.</p>}
      </section>
      <section className="panel">
        <div className="widget-heading"><div><p className="eyebrow">HOME CARE</p><h2>Maintenance updates</h2></div><button className="dashboard-view-all" onClick={() => onNavigate('maintenance')}>Open requests →</button></div>
        {recentMaintenance.length ? (
          <ul className="dashboard-activity-list">
            {recentMaintenance.map(item => (
              <li className="dashboard-activity-row" key={item.id}>
                <span><strong>{item.category} · {item.status}</strong><small>{item.description}</small></span>
                <small>{new Date(item.created_at).toLocaleDateString()}</small>
              </li>
            ))}
          </ul>
        ) : <p className="widget-empty">Maintenance requests and their updates will appear here.</p>}
      </section>
    </div>}

    <section className="dashboard-featured">
      <div className="widget-heading">
        <div><p className="eyebrow">{isManager ? 'PROPERTY PORTFOLIO' : 'FIND YOUR NEXT HOME'}</p><h2>{isManager ? 'Your Properties' : 'Featured Properties'}</h2></div>
        <button className="dashboard-view-all" onClick={() => onNavigate(isManager ? 'my-properties' : 'properties')}>{isManager ? 'Manage properties' : 'View all properties'} →</button>
      </div>
      {featuredProperties.length ? (
        <div className="property-grid dashboard-property-grid">
          {featuredProperties.map(property => (
            <PropertyCard
              key={property.id}
              property={property}
              onOpen={isManager ? () => onNavigate('my-properties') : onOpenProperty}
            />
          ))}
        </div>
      ) : (
        <p className="widget-empty">{isManager ? 'Your property listings and photos will appear here after you add a property.' : 'No available property listings are ready to feature right now.'}</p>
      )}
    </section>



    <section className="quick-action-section">
      <div className="widget-heading"><div><p className="eyebrow">SHORTCUTS</p><h2>Quick Actions</h2></div></div>
      <div className="dashboard-shortcuts">{actions.map(([key, label, icon]) => <button className="dashboard-shortcut" key={key} onClick={() => onNavigate(key)}><span className="dashboard-shortcut-icon" aria-hidden="true">{DASHBOARD_ICONS[icon]}</span><span>{label}</span></button>)}</div>
    </section>

    {isAdmin && <section className="panel admin-links"><h2>Administration</h2><p>Use the staff dashboard and Django admin for platform-wide reports and record management.</p><a className="button button-dark" href={`${API}/staff/dashboard/`} target="_blank" rel="noreferrer">Open Staff Dashboard ↗</a><a className="button button-outline spaced-link" href={`${API}/admin/`} target="_blank" rel="noreferrer">Manage Records</a></section>}
  </section>
}

function PropertyManagement({ properties, showForm, editing, onAdd, onEdit, onDelete, onCancel, onSubmit, onAddUnit, onUploadImage, busy }) {
  return <section className="page-wrap">
    <div className="page-heading"><div><p className="eyebrow">LANDLORD WORKSPACE</p><h1>My properties</h1><p className="muted">Manage listings and the units within them.</p></div><button className="button button-dark" onClick={onAdd}>＋ Add property</button></div>
    {showForm && <form className="panel form-grid" onSubmit={onSubmit}>
      <h2>{editing ? 'Edit property' : 'New property'}</h2>
      <Field label="Property name" name="name" required defaultValue={editing?.name} />
      <Field label="County" name="county" required defaultValue={editing?.county} />
      <Field label="Town" name="town" required defaultValue={editing?.town} />
      <Field label="Specific location" name="location" required defaultValue={editing?.location} />
      <Field label="Map URL" name="map_location" defaultValue={editing?.map_location} />
      <Field label="Caretaker contact" name="caretaker_contact" defaultValue={editing?.caretaker_contact} />
      <label className="field field-full"><span>Directions</span><textarea name="directions" rows="2" defaultValue={editing?.directions} placeholder="Landmarks or directions to the property" /></label>
      <label className="field field-full"><span>Description</span><textarea name="description" rows="3" defaultValue={editing?.description} /></label>
      <label className="check-field"><input type="checkbox" name="is_published" defaultChecked={editing ? editing.is_published : true} /> Publish listing</label>
      <p className="form-note field-full">After saving, add property photos in the photo section on the property card below.</p>
      <div className="form-actions field-full"><button className="button button-dark" disabled={busy}>{busy ? 'Saving…' : 'Save property'}</button><button type="button" className="button button-outline" onClick={onCancel}>Cancel</button></div>
    </form>}
    <div className="managed-list">{properties.map(property => <article className="managed-card" key={property.id}>
      <div className="managed-header"><div><h2>{property.name}</h2><p>{property.town}, {property.county} · {property.vacant_units ?? 0} vacant</p></div><span className={property.is_published ? 'status-pill' : 'status-pill muted-pill'}>{property.is_published ? 'Published' : 'Hidden'}</span></div>
      <div className="managed-units">{property.units?.map(unit => <span key={unit.id}>{unit.unit_number} · KSh {Number(unit.monthly_rent).toLocaleString()} · {unit.is_occupied ? 'Occupied' : 'Vacant'}</span>)}</div>
      <div className="managed-images">
        {property.images?.map(image => image.image_url && <PropertyPhoto key={image.id} src={image.image_url} alt={`${property.name} view`} />)}
        {(!property.images || property.images.length === 0) && <p>No photos yet. Add clear photos to help tenants explore this property.</p>}
      </div>
      <div className="managed-actions"><button onClick={() => onEdit(property)}>Edit</button><button className="danger-text" onClick={() => onDelete(property)}>Delete</button></div>
      <form className="property-photo-upload" onSubmit={onUploadImage} encType="multipart/form-data">
        <input type="hidden" name="property" value={property.id} readOnly />
        <div><strong>Property photos</strong><p>Upload a JPG, PNG, or WebP image for this listing.</p></div>
        <label className="property-photo-picker"><span>Choose photo</span><input name="image" type="file" accept="image/*" required aria-label={`Choose a photo for ${property.name}`} /></label>
        <label className="property-video-picker"><span>Optional video link</span><input name="video" type="url" placeholder="https://…" aria-label={`Optional video link for ${property.name}`} /></label>
        <button className="button button-dark button-small" disabled={busy}>{busy ? 'Uploading…' : 'Upload photo'}</button>
      </form>
      <form className="add-unit-form" onSubmit={event => onAddUnit(event, property)}>
        <strong>Add a unit</strong><input name="property" type="hidden" value={property.id} readOnly />
        <input name="unit_number" placeholder="Unit no." required aria-label="Unit number" />
        <select name="unit_type" aria-label="Unit type"><option value="BEDSITTER">Bedsitter</option><option value="SINGLE_ROOM">Single room</option><option value="ONE_BEDROOM">One-bedroom</option><option value="TWO_BEDROOM">Two-bedroom</option><option value="OTHER">Other</option></select>
        <input name="monthly_rent" type="number" min="0" step="0.01" placeholder="Monthly rent" required aria-label="Monthly rent" />
        <button className="button button-outline button-small" disabled={busy}>Add unit</button>
      </form>
    </article>)}</div>
    {properties.length === 0 && <Empty title="No properties yet" message="Add your first property to start managing rental units." />}
  </section>
}

function Bookings({ items, manager, onAction }) {
  return <section className="page-wrap"><div className="page-heading"><div><p className="eyebrow">{manager ? 'PROPERTY MANAGEMENT' : 'TENANT SPACE'}</p><h1>{manager ? 'Viewing requests' : 'My bookings'}</h1></div></div>
    <div className="record-list">{items.map(item => <article className="record-card" key={item.id}><div><span className="eyebrow">VIEWING · {new Date(item.requested_viewing_date).toLocaleDateString()}</span><h2>{item.unit_label}</h2><p>{manager ? `Requested by ${item.tenant_name || 'tenant'}` : item.landlord_response || 'Your request status will appear here.'}</p></div><span className="status-pill">{item.status}</span>
      {manager && item.status === 'PENDING' && <div className="record-actions"><button className="button button-dark button-small" onClick={() => onAction(`/api/bookings/${item.id}/approve/`, 'Booking approved.')}>Approve</button><button className="button button-outline button-small" onClick={() => onAction(`/api/bookings/${item.id}/reject/`, 'Booking declined.')}>Decline</button></div>}
      {!manager && ['PENDING', 'APPROVED'].includes(item.status) && <button className="button button-outline button-small" onClick={() => onAction(`/api/bookings/${item.id}/cancel/`, 'Booking cancelled.')}>Cancel request</button>}
    </article>)}</div>{items.length === 0 && <Empty title="No bookings yet" message="Viewing requests and their updates will show here." />}
  </section>
}

function Payments({ items, charges, tenancies, deposits = [], manager, phone, onSubmit, onGenerate, onMpesaInitiate, onPaymentUpdate, busy }) {
  const [checkoutId, setCheckoutId] = useState('')
  const [mpesaStatus, setMpesaStatus] = useState('')
  const [mpesaReceipt, setMpesaReceipt] = useState('')
  const [mpesaError, setMpesaError] = useState('')
  const payableTenancies = tenancies.filter(tenancy => tenancy.status === 'ACTIVE')
  const transactions = [
    ...items.map(payment => ({
      type: 'RENT',
      id: payment.id,
      tenant: payment.tenant_name || payment.tenant,
      amount: payment.amount,
      kind: payment.method === 'MPESA' ? 'M-Pesa' : payment.method === 'CASH' ? 'Cash' : 'Bank',
      reference: payment.reference,
      status: payment.status,
      date: payment.paid_at,
    })),
    ...deposits.map(entry => ({
      type: 'DEPOSIT',
      id: entry.id,
      tenant: entry.tenant,
      amount: entry.amount,
      kind: entry.transaction_type === 'RECEIVED' ? 'Deposit received' : entry.transaction_type === 'DEDUCTION' ? 'Deposit deduction' : 'Deposit refund',
      reference: entry.reason,
      status: entry.transaction_type === 'RECEIVED' ? 'Received' : 'Processed',
      date: entry.created_at,
    })),
  ].sort((a, b) => new Date(b.date || 0) - new Date(a.date || 0))

  useEffect(() => {
    if (!checkoutId) return undefined

    let active = true
    let timeoutId
    let attempts = 0
    const pollStatus = async () => {
      try {
        const result = await api(`/api/payments/mpesa/${encodeURIComponent(checkoutId)}/`)
        if (!active) return
        setMpesaStatus(result.status)
        if (result.status === 'SUCCESS') {
          setMpesaReceipt(result.receipt)
          await onPaymentUpdate()
          return
        }
        if (result.status === 'FAILED') return
        attempts += 1
        if (attempts >= 36) {
          setMpesaError('The payment is still pending. You can leave this page and check your payment history later.')
          return
        }
        timeoutId = window.setTimeout(pollStatus, 5000)
      } catch (requestError) {
        if (active) setMpesaError(requestError.message)
      }
    }

    pollStatus()
    return () => {
      active = false
      window.clearTimeout(timeoutId)
    }
  }, [checkoutId, onPaymentUpdate])

  async function submitMpesa(event) {
    const id = await onMpesaInitiate(event)
    if (id) {
      setCheckoutId(id)
      setMpesaStatus('PENDING')
      setMpesaReceipt('')
      setMpesaError('')
    }
  }

  return <section className="page-wrap">  <div className="page-heading"><div><p className="eyebrow">FINANCIAL RECORDS</p><h1>{manager ? 'Payments received' : 'Payment history'}</h1><p className="muted">Only verified or manually recorded payments appear here.</p></div>{manager && <button className="button button-outline" onClick={onGenerate}>Generate this month’s charges</button>}</div>
    {manager && <form className="panel form-grid" onSubmit={event => onSubmit(event, '/api/payments/record/', 'POST')}>
      <h2>Record cash or bank payment</h2>
      <label className="field"><span>Tenancy</span><select name="tenancy" required>{tenancies.map(item => <option key={item.id} value={item.id}>{item.tenant_name} · {item.unit_label}</option>)}</select></label>
      <Field label="Amount (KSh)" name="amount" type="number" min="0.01" step="0.01" required />
      <label className="field"><span>Method</span><select name="method"><option value="CASH">Cash</option><option value="BANK">Bank</option></select></label>
      <Field label="Payment reference" name="reference" required />
      <div className="form-actions field-full"><button className="button button-dark" disabled={busy}>Record payment</button></div>
    </form>}
    {!manager && <form className="panel form-grid" onSubmit={submitMpesa}>
      <h2>Pay rent with M-Pesa</h2>
      <label className="field"><span>Active tenancy</span><select name="tenancy" required disabled={!payableTenancies.length || Boolean(checkoutId && mpesaStatus === 'PENDING')}>{payableTenancies.map(item => <option key={item.id} value={item.id}>{item.unit_label} · KSh {Number(item.monthly_rent).toLocaleString()} / month</option>)}</select></label>
      <Field label="M-Pesa phone number" name="phone" type="tel" placeholder="07XXXXXXXX or 2547XXXXXXXX" defaultValue={phone || ''} required />
      <Field label="Amount (whole KSh)" name="amount" type="number" min="1" step="1" required />
      <div className="form-actions field-full"><button className="button button-dark" disabled={busy || !payableTenancies.length || Boolean(checkoutId && mpesaStatus === 'PENDING' && !mpesaError)}>{busy ? 'Starting payment…' : 'Send STK push'}</button></div>
      <p className="form-note field-full">Approve the prompt on your phone. Rent is updated only after Safaricom confirms the payment.</p>
      {!payableTenancies.length && <p className="form-note field-full">An active tenancy is needed before you can make a rent payment.</p>}
      {mpesaStatus && <p className="form-note field-full" role="status">M-Pesa status: {mpesaStatus}{mpesaReceipt ? ` · Receipt ${mpesaReceipt}` : ''}</p>}
      {mpesaError && <p className="toast error field-full" role="alert">{mpesaError}</p>}
    </form>}
    <section className="panel charge-panel"><h2>Rent charges</h2><div className="table-wrap"><table><thead><tr><th>Month</th>{manager && <th>Tenant</th>}<th>Unit</th><th>Amount</th><th>Due</th><th>Status</th></tr></thead><tbody>
      {charges.map(charge => <tr key={charge.id}><td>{new Date(`${charge.month}T00:00:00`).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}</td>{manager && <td>{charge.tenant}</td>}<td>{charge.unit}</td><td>KSh {Number(charge.amount).toLocaleString()}</td><td>{charge.due_date}</td><td>{charge.is_paid ? 'Paid' : 'Outstanding'}</td></tr>)}
    </tbody></table></div>{charges.length === 0 && <p className="muted">No rent charges generated yet.</p>}</section>
    <div className="table-wrap"><table><thead><tr><th>Date</th>{manager && <th>Tenant</th>}<th>Type</th><th>Amount</th><th>Method / Kind</th><th>Reference</th><th>Status</th></tr></thead><tbody>
      {transactions.map(item => <tr key={`${item.type}-${item.id}`}><td>{item.date ? new Date(item.date).toLocaleDateString() : '—'}</td>{manager && <td>{item.tenant}</td>}<td>{item.type === 'DEPOSIT' ? 'Deposit' : 'Rent'}</td><td>KSh {Number(item.amount).toLocaleString()}</td><td>{item.kind}</td><td>{item.reference || '—'}</td><td><span className="status-pill">{item.status}</span></td></tr>)}
    </tbody></table></div>{items.length === 0 && deposits.length === 0 && <Empty title="No payments recorded" message={manager ? 'Use the form above to record an offline payment.' : 'Your confirmed payments will appear here.'} />}
  </section>
}

function Tenancies({ items, properties, tenants, onSubmit, onEnd, onUpdate, onDelete, busy }) {
  const [editingId, setEditingId] = useState(null)
  const units = properties.flatMap(property => (property.units || []).map(unit => ({ ...unit, property_name: property.name })))
  return <section className="page-wrap"><div className="page-heading"><div><p className="eyebrow">OCCUPANCY</p><h1>Tenancies</h1></div></div>
    <form className="panel form-grid" onSubmit={event => onSubmit(event, '/api/tenancies/', 'POST')}>
      <h2>Assign a tenant to a unit</h2>
      <label className="field"><span>Tenant</span><select name="tenant" required>{tenants.map(tenant => <option key={tenant.id} value={tenant.id}>{tenant.name} (@{tenant.username})</option>)}</select></label>
      <label className="field"><span>Unit</span><select name="unit" required>{units.map(unit => <option key={unit.id} value={unit.id}>{unit.property_name} · {unit.unit_number} · KSh {Number(unit.monthly_rent).toLocaleString()}</option>)}</select></label>
      <Field label="Start date" name="start_date" type="date" required /><Field label="Planned end date (optional)" name="end_date" type="date" />
      <p className="form-note field-full">Leave this blank when the move-out date is unknown. Rent continues while the tenancy is active; end it when the tenant leaves.</p>
      <Field label="Monthly rent (KSh)" name="monthly_rent" type="number" min="0" step="0.01" required />
      <Field label="Deposit paid (KSh)" name="deposit_paid" type="number" min="0" step="0.01" defaultValue="0" />
      <div className="form-actions field-full"><button className="button button-dark" disabled={busy || units.length === 0 || tenants.length === 0}>Create tenancy</button></div>
      {(units.length === 0 || tenants.length === 0) && <p className="form-note field-full">Add a property/unit and register a tenant account before assigning a tenancy.</p>}
    </form>
    <div className="record-list">{items.map(item => <article className="record-card" key={item.id}>
      <div><h2>{item.unit_label}</h2><p>{item.tenant_name} · {item.start_date} — {item.end_date || (item.status === 'ENDED' ? 'End date not recorded' : 'Open-ended')}</p></div>
      <span className="status-pill">{item.status}</span><strong>KSh {Number(item.monthly_rent).toLocaleString()} / mo</strong>
      <div className="record-actions">
        {item.status !== 'ENDED' && <button className="button button-outline button-small" onClick={() => onEnd(item.id)}>End tenancy</button>}
        <button className="button button-outline button-small" onClick={() => setEditingId(editingId === item.id ? null : item.id)}>{editingId === item.id ? 'Cancel edit' : 'Edit'}</button>
        <button className="button button-outline button-small" onClick={() => {
          if (window.confirm(`Delete the tenancy for ${item.tenant_name} at ${item.unit_label}? This cannot be undone.`)) onDelete(item.id)
        }}>Delete</button>
      </div>
      {editingId === item.id && <form className="form-grid field-full" onSubmit={async event => { if (await onUpdate(event, item.id)) setEditingId(null) }}>
        <Field label="Start date" name="start_date" type="date" defaultValue={item.start_date} required />
        <Field label="End date (optional)" name="end_date" type="date" defaultValue={item.end_date || ''} />
        <Field label="Monthly rent (KSh)" name="monthly_rent" type="number" min="0" step="0.01" defaultValue={item.monthly_rent} required />
        <Field label="Deposit paid (KSh)" name="deposit_paid" type="number" min="0" step="0.01" defaultValue={item.deposit_paid} required />
        <div className="form-actions field-full"><button className="button button-dark" disabled={busy}>Save changes</button></div>
        <p className="form-note field-full">Tenant and unit stay attached to the assigned tenancy.</p>
      </form>}
    </article>)}</div>
    {items.length === 0 && <Empty title="No tenancies yet" message="Tenancy records appear here once a tenant is assigned." />}
  </section>
}

function Maintenance({ items, tenancies, manager, onSubmit, onUpdate, busy }) {
  return <section className="page-wrap"><div className="page-heading"><div><p className="eyebrow">PROPERTY CARE</p><h1>Maintenance</h1></div></div>
    {!manager && <form className="panel form-grid" onSubmit={event => onSubmit(event, '/api/maintenance/', 'POST')}>
      <h2>Report an issue</h2>
      <label className="field"><span>Active tenancy</span><select name="tenancy" required>{tenancies.filter(item => item.status === 'ACTIVE').map(item => <option key={item.id} value={item.id}>{item.unit_label}</option>)}</select></label>
      <label className="field"><span>Category</span><select name="category"><option>Plumbing</option><option>Electrical</option><option>Water</option><option>Internet</option><option>Security</option><option>General repair</option></select></label>
      <label className="field"><span>Priority</span><select name="priority"><option value="LOW">Low</option><option value="MEDIUM">Medium</option><option value="HIGH">High</option><option value="URGENT">Urgent</option></select></label>
      <label className="field field-full"><span>Description</span><textarea name="description" rows="3" required /></label>
      <div className="form-actions field-full"><button className="button button-dark" disabled={busy || !tenancies.some(item => item.status === 'ACTIVE')}>Submit request</button></div>
    </form>}
    <div className="record-list">{items.map(item => <article className="record-card" key={item.id}><div><span className="eyebrow">{item.property_name} · UNIT {item.unit_label}{manager && item.tenant_name ? ` · ${item.tenant_name}` : ''}</span><h2>{item.category}</h2><p>{item.description}</p>{item.service_provider_name && <p className="form-note">Provider: {item.service_provider_name}</p>}{item.resolution_notes && <p className="form-note">Resolution: {item.resolution_notes}</p>}</div>
      {manager ? <select aria-label="Update maintenance status" value={item.status} onChange={event => onUpdate(item.id, event.target.value)}>{['PENDING', 'ASSIGNED', 'IN_PROGRESS', 'RESOLVED', 'CLOSED'].map(status => <option key={status} value={status}>{status.replace('_', ' ')}</option>)}</select> : <span className="status-pill">{item.status.replace('_', ' ')}</span>}
    </article>)}</div>{items.length === 0 && <Empty title="All clear" message="Maintenance requests and updates will show here." />}
  </section>
}

function Notifications({ items, onRead }) {
  return <section className="page-wrap"><div className="page-heading"><div><p className="eyebrow">UPDATES</p><h1>Notifications</h1></div></div>
    <div className="record-list">{items.map(item => <article className="record-card" key={item.id}><div><span className="eyebrow">{new Date(item.created_at).toLocaleString()}</span><h2>{item.title}</h2><p>{item.body}</p></div>{!item.is_read && <button className="button button-outline button-small" onClick={() => onRead(item.id)}>Mark read</button>}</article>)}</div>
    {items.length === 0 && <Empty title="No notifications" message="Booking, payment and rent reminders will appear here." />}
  </section>
}

export default App
