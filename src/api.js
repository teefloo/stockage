// Minimal API client. The session token is required on every POST.
let sessionToken = null

export async function initSession() {
  const res = await fetch('/api/session', { headers: { Accept: 'application/json' } })
  if (!res.ok) throw new Error('Session indisponible')
  const data = await res.json()
  sessionToken = data.token
  return sessionToken
}

async function raw(path, opts = {}) {
  const isPost = opts.body !== undefined
  const headers = { Accept: 'application/json' }
  if (isPost) {
    headers['Content-Type'] = 'application/json'
    headers['X-Audit-Token'] = sessionToken || ''
  }
  const res = await fetch(path, {
    method: opts.method || (isPost ? 'POST' : 'GET'),
    headers,
    body: isPost ? JSON.stringify(opts.body) : undefined,
    cache: 'no-store',
  })
  let data = null
  try {
    data = await res.json()
  } catch (e) {
    data = null
  }
  if (!res.ok) {
    const err = new Error((data && data.error) || `Erreur ${res.status}`)
    err.status = res.status
    err.data = data
    throw err
  }
  return data
}

export async function api(path, opts = {}) {
  try {
    return await raw(path, opts)
  } catch (err) {
    if (err.status === 403 && /Jeton de session/i.test(err.message)) {
      await initSession()
      return await raw(path, opts)
    }
    throw err
  }
}

export const get = (path) => api(path)
export const post = (path, body = {}) => api(path, { body })
