import { describe, expect, it } from 'vitest'

import {
  formatDuration,
  humanise,
  paramsFor,
  readExpiryResult,
  readReminderResult,
  summaryPairs,
} from './workflowsText'

const expiry = {
  as_of: '2026-11-16',
  within_days: 60,
  total: 1,
  by_kind: { lease: 1 },
  truncated: false,
  properties: [],
}

const reminder = {
  as_of: '2026-11-16',
  properties_checked: 3,
  properties_overdue: 1,
  drafts_created: 1,
  already_pending: 0,
  truncated: false,
  drafts: [
    {
      approval_id: 'a1',
      property_id: 'p1',
      property_name: 'Riverside Court',
      currencies: [{ currency_code: 'INR', overdue_amount: '77000.00' }],
    },
  ],
  skipped: [],
}

describe('formatDuration', () => {
  it.each([
    [null, '—'],
    [0, '0 ms'],
    [250, '250 ms'],
    [999, '999 ms'],
    [1000, '1.0 s'],
    [1500, '1.5 s'],
  ])('shows %s as %s', (value, text) => {
    expect(formatDuration(value)).toBe(text)
  })
})

describe('humanise and summaryPairs', () => {
  it('turns a code name into a label', () => {
    expect(humanise('drafts_created')).toBe('Drafts created')
    expect(humanise('found')).toBe('Found')
  })

  it('lists counts, text and yes/no flags, and leaves out empty values', () => {
    expect(
      summaryPairs({ found: 3, truncated: false, window: 'next 60 days', skipped: null, missing: undefined }),
    ).toEqual([
      ['Found', '3'],
      ['Truncated', 'no'],
      ['Window', 'next 60 days'],
    ])
  })

  it('writes anything more complicated as text instead of failing', () => {
    expect(summaryPairs({ nested: { a: 1 } })).toEqual([['Nested', '{"a":1}']])
  })
})

describe('paramsFor', () => {
  it('sends the look-ahead window only to the expiry review', () => {
    expect(paramsFor('expiry_review', 90, '')).toEqual({ within_days: 90 })
    expect(paramsFor('reminder_draft', 90, '')).toEqual({})
  })

  it('adds the property when one was chosen', () => {
    expect(paramsFor('expiry_review', 30, 'p1')).toEqual({ within_days: 30, property_id: 'p1' })
    expect(paramsFor('reminder_draft', 30, 'p1')).toEqual({ property_id: 'p1' })
  })
})

describe('readExpiryResult', () => {
  it('accepts a well-formed result', () => {
    expect(readExpiryResult(expiry)).toEqual(expiry)
  })

  it.each([
    ['no properties list', { ...expiry, properties: undefined }],
    ['a text total', { ...expiry, total: '1' }],
    ['no flag', { ...expiry, truncated: undefined }],
    ['a null breakdown', { ...expiry, by_kind: null }],
    ['an empty object', {}],
  ])('rejects a result with %s', (_name, output) => {
    expect(readExpiryResult(output as Record<string, unknown>)).toBeNull()
  })
})

describe('readReminderResult', () => {
  it('accepts a well-formed result', () => {
    expect(readReminderResult(reminder)?.drafts_created).toBe(1)
  })

  it('rejects a draft that has no currencies list', () => {
    const broken = { ...reminder, drafts: [{ approval_id: 'a1', property_name: 'X' }] }

    expect(readReminderResult(broken)).toBeNull()
  })

  it.each([
    ['no skipped list', { ...reminder, skipped: undefined }],
    ['a text count', { ...reminder, drafts_created: 'one' }],
    ['an empty object', {}],
  ])('rejects a result with %s', (_name, output) => {
    expect(readReminderResult(output as Record<string, unknown>)).toBeNull()
  })
})
