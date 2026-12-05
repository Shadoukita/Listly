import { markOnline, markOffline } from './connection'
import { i18n } from '../plugins/i18n'

const BASE = '/api'

export async function api(path, method = 'GET', body = null) {
  const token  = localStorage.getItem('token')
  // The active i18n locale (saved choice or browser-detected), so backend
  // error messages come back in the language the UI is showing.
  const locale = i18n.global.locale.value || localStorage.getItem('locale') || 'en-US'
  const opts = {
    method,
    headers: {
      'Content-Type': 'application/json',
      'Accept-Language': locale,
    },
  }
  if (token) opts.headers['Authorization'] = `Bearer ${token}`
  if (body) opts.body = JSON.stringify(body)
  // Deletes can be committed by an undo toast as the page unloads; keepalive
  // lets the request outlive the page. Only for small, body-less requests.
  if (method === 'DELETE' && !body) opts.keepalive = true

  let res
  try {
    res = await fetch(`${BASE}${path}`, opts)
  } catch (_) {
    markOffline()
    throw new Error(i18n.global.t('connection.networkError'))
  }

  // A 502/503/504 means a proxy can't reach the app server — treat it like a
  // network failure. Other 5xx: the server answered but is unhealthy, so don't
  // flip the connection state either way. Anything below 500 proves it's up.
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    markOffline()
    throw new Error(i18n.global.t('connection.serverUnavailable'))
  }
  if (res.status < 500) markOnline()

  // Error pages (HTML 500s, proxy pages) aren't JSON — don't let the parse
  // error mask the real status.
  let data = null
  const text = await res.text()
  if (text) {
    try { data = JSON.parse(text) } catch (_) { data = null }
  }

  if (!res.ok) {
    const err = new Error(data?.error || res.statusText || `HTTP ${res.status}`)
    err.status = res.status
    throw err
  }
  return data
}
