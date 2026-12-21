import { describe, expect, it } from 'vitest'

import { makeApiError } from '@/test/apiError'

import { askErrorMessage, formatSeconds, noteText, pagesText, sourceLink } from './assistantText'

describe('sourceLink', () => {
  it('opens a document on the page, with the quote to highlight', () => {
    const link = sourceLink('doc-1', 2, 'Policy expiry date: 30 June 2027 & more')
    const url = new URL(link, 'http://localhost')

    expect(url.pathname).toBe('/documents/doc-1/review')
    expect(url.searchParams.get('page')).toBe('2')
    expect(url.searchParams.get('quote')).toBe('Policy expiry date: 30 June 2027 & more')
  })

  it('leaves the quote out when there is none', () => {
    const url = new URL(sourceLink('doc-1', 1, null), 'http://localhost')

    expect(url.searchParams.has('quote')).toBe(false)
    expect(url.searchParams.get('page')).toBe('1')
  })
})

describe('pagesText, noteText and formatSeconds', () => {
  it('describes one page or a range of pages', () => {
    expect(pagesText(2, 2)).toBe('page 2')
    expect(pagesText(2, 3)).toBe('pages 2 to 3')
  })

  it('explains known notes and gives a safe line for an unknown one', () => {
    expect(noteText('NO_SOURCES')).toBe('No approved document matched this question.')
    expect(noteText('SOMETHING_NEW')).toBe('The assistant reported something unusual about this answer.')
  })

  it('shows milliseconds as seconds', () => {
    expect(formatSeconds(1500)).toBe('1.5 s')
  })
})

describe('askErrorMessage', () => {
  it('asks the person to sign in again when the session has expired', async () => {
    expect(askErrorMessage(await makeApiError(401, 'x'))).toBe('Your session has expired. Please sign in again.')
  })

  it('says the server refused a request and suggests reloading', async () => {
    expect(askErrorMessage(await makeApiError(403, 'x'))).toContain('refused')
  })

  it('passes on any other message from the server', async () => {
    expect(askErrorMessage(await makeApiError(503, 'The local AI model took too long.'))).toBe(
      'The local AI model took too long.',
    )
  })

  it('says the server could not be reached for anything else', () => {
    expect(askErrorMessage(new TypeError('Failed to fetch'))).toContain('Could not reach the server')
  })
})
