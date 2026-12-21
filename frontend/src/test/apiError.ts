import { vi } from 'vitest'

import { api, ApiError } from '@/lib/api'

/** A genuine ApiError, made by sending a request that a pretend server answers with this status. */
export async function makeApiError(status: number, detail: string): Promise<ApiError> {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail }), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
    ),
  )
  try {
    await api('/anything')
  } catch (error) {
    if (error instanceof ApiError) return error
    throw error
  }
  throw new Error('Expected the request to fail.')
}
