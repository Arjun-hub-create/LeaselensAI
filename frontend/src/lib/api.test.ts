import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError } from './api'

const fetchMock = vi.fn()

function setCookie(value: string) {
  document.cookie = `ll_csrf=${value}; path=/`
}

function clearCookie() {
  document.cookie = 'll_csrf=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT'
}

function jsonResponse(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function lastCall(): { url: string; init: RequestInit; headers: Headers } {
  const [url, init] = fetchMock.mock.calls.at(-1) as [string, RequestInit]
  return { url, init, headers: new Headers(init.headers) }
}

beforeEach(() => {
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
  clearCookie()
})

describe('api', () => {
  it('sends a GET with no body and never sends the CSRF header', async () => {
    setCookie('secret-token')
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }))

    const result = await api<{ ok: boolean }>('/things')

    const { url, init, headers } = lastCall()
    expect(result).toEqual({ ok: true })
    expect(url).toContain('/things')
    expect(init.body).toBeUndefined()
    expect(headers.get('x-csrf-token')).toBeNull()
  })

  it('sends a JSON body with the CSRF header read from the cookie', async () => {
    setCookie('token-123')
    fetchMock.mockResolvedValue(jsonResponse({ id: 1 }))

    await api('/things', { method: 'POST', body: { name: 'x' } })

    const { init, headers } = lastCall()
    expect(init.method).toBe('POST')
    expect(init.body).toBe('{"name":"x"}')
    expect(headers.get('content-type')).toContain('application/json')
    expect(headers.get('x-csrf-token')).toBe('token-123')
  })

  it.each(['PATCH', 'PUT', 'DELETE'])('sends the CSRF header on %s too', async (method) => {
    setCookie('token-abc')
    fetchMock.mockResolvedValue(jsonResponse({}))

    await api('/things/1', { method })

    expect(lastCall().headers.get('x-csrf-token')).toBe('token-abc')
  })

  it('sends no CSRF header when there is no CSRF cookie', async () => {
    fetchMock.mockResolvedValue(jsonResponse({}))

    await api('/things', { method: 'POST', body: {} })

    expect(lastCall().headers.get('x-csrf-token')).toBeNull()
  })

  it('passes a file upload through untouched, without forcing a JSON content type', async () => {
    setCookie('token-123')
    fetchMock.mockResolvedValue(jsonResponse({}, 202))
    const form = new FormData()
    form.append('file', new Blob(['%PDF-']), 'a.pdf')

    await api('/documents', { method: 'POST', body: form })

    const { init, headers } = lastCall()
    expect(init.body).toBe(form)
    expect(headers.get('content-type')).toBeNull()
    expect(headers.get('x-csrf-token')).toBe('token-123')
  })

  it('turns an error with a text detail into an ApiError carrying that message', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ detail: 'This request has already been decided.' }, 409))

    const failure = api('/things')

    await expect(failure).rejects.toBeInstanceOf(ApiError)
    await expect(failure).rejects.toMatchObject({
      status: 409,
      message: 'This request has already been decided.',
    })
  })

  it('does not dump a list of validation problems on the reader', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ detail: [{ loc: ['body', 'name'], msg: 'Field required', type: 'missing' }] }, 422),
    )

    await expect(api('/things', { method: 'POST', body: {} })).rejects.toMatchObject({ status: 422 })
    const error = await api('/things', { method: 'POST', body: {} }).catch((e: unknown) => e)
    expect((error as ApiError).message).not.toContain('loc')
    expect((error as ApiError).message.length).toBeGreaterThan(0)
  })

  it('copes with an error reply that is not JSON', async () => {
    fetchMock.mockResolvedValue(new Response('<html>Bad gateway</html>', { status: 502 }))

    const error = await api('/things').catch((e: unknown) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(502)
    expect((error as ApiError).message).not.toContain('<html>')
  })

  it('returns nothing for a reply with no content', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }))

    await expect(api('/auth/logout', { method: 'POST' })).resolves.toBeUndefined()
  })

  it('fails when the server cannot be reached', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))

    await expect(api('/things')).rejects.toThrow()
  })
})
