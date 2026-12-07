const defaultApi = import.meta.env.DEV
  ? `http://${window.location.hostname}:8000`
  : window.location.origin

export const API = (import.meta.env.VITE_API_URL || defaultApi).replace(/\/$/, '')

let csrfTokenValue = ''

function csrfCookieToken() {
  return document.cookie.split('; ').find(item => item.startsWith('csrftoken='))?.split('=')[1] || ''
}

async function refreshCsrfToken() {
  const response = await fetch(`${API}/api/auth/csrf/`, { credentials: 'include' })
  const payload = await response.json().catch(() => null)
  if (!response.ok || !payload?.csrfToken) throw new Error('Could not prepare a secure sign-in request. Check the API URL and CORS settings.')
  csrfTokenValue = payload.csrfToken
}

export async function api(path, options = {}) {
  const method = (options.method || 'GET').toUpperCase()
  const headers = { Accept: 'application/json', ...options.headers }
  if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json'
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    await refreshCsrfToken()
    headers['X-CSRFToken'] = decodeURIComponent(csrfTokenValue || csrfCookieToken())
  }
  const response = await fetch(`${API}${path}`, {
    ...options,
    method,
    headers,
    credentials: 'include',
    body: options.body && typeof options.body !== 'string' && !(options.body instanceof FormData)
      ? JSON.stringify(options.body)
      : options.body,
  })
  const payload = response.status === 204 ? null : await response.json().catch(() => null)
  if (payload?.csrfToken) csrfTokenValue = payload.csrfToken
  if (!response.ok) {
    const detail = payload?.detail || Object.entries(payload || {}).map(([key, value]) => `${key}: ${Array.isArray(value) ? value.join(', ') : value}`).join(' · ')
    throw new Error(detail || `Request failed (${response.status})`)
  }
  return payload
}

export function list(data) {
  return Array.isArray(data) ? data : data?.results || []
}
