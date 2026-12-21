import { describe, expect, it } from 'vitest'

import { balanceNote, endStatus, entryLabel, formatDate, formatMoney, raisesBalance } from './detailText'
import type { LedgerEntry } from './ledgerApi'

function entry(overrides: Partial<LedgerEntry> = {}): LedgerEntry {
  return {
    id: 'e1',
    property_id: 'p1',
    entry_type: 'charge',
    direction: null,
    amount: '100.00',
    currency_code: 'INR',
    due_date: null,
    posted_at: '2026-11-01T09:00:00Z',
    reference: null,
    description: null,
    is_demo: false,
    ...overrides,
  }
}

describe('formatMoney', () => {
  it('groups digits the Indian way and keeps two decimals', () => {
    expect(formatMoney('42000.00', 'INR')).toContain('42,000.00')
    expect(formatMoney('180000.00', 'INR')).toContain('1,80,000.00')
  })

  it('shows a negative balance with its sign', () => {
    expect(formatMoney('-15.00', 'INR')).toContain('15.00')
    expect(formatMoney('-15.00', 'INR')).toMatch(/-|−/)
  })

  it('falls back to plain text for something it cannot format', () => {
    expect(formatMoney('abc', 'INR')).toBe('INR abc')
    expect(formatMoney('100', 'rupees')).toBe('rupees 100')
  })
})

describe('formatDate', () => {
  it('shows a calendar date without shifting it by the time zone', () => {
    const text = formatDate('2026-10-01')

    expect(text).toContain('Oct')
    expect(text).toContain('2026')
    expect(text).toContain('1')
    expect(formatDate('2026-12-31')).toContain('31')
  })
})

describe('balanceNote', () => {
  it.each([
    ['100.00', 'Amount owed'],
    ['0.01', 'Amount owed'],
    ['-5.00', 'In credit'],
    ['0.00', 'Settled'],
  ])('describes %s as "%s"', (value, note) => {
    expect(balanceNote(value)).toBe(note)
  })
})

describe('entryLabel and raisesBalance', () => {
  it('labels each kind of entry', () => {
    expect(entryLabel(entry())).toBe('Charge')
    expect(entryLabel(entry({ entry_type: 'payment' }))).toBe('Payment')
    expect(entryLabel(entry({ entry_type: 'adjustment', direction: 'increase' }))).toBe('Adjustment (increase)')
    expect(entryLabel(entry({ entry_type: 'adjustment', direction: 'decrease' }))).toBe('Adjustment (decrease)')
  })

  it('knows which entries raise the balance owed', () => {
    expect(raisesBalance(entry())).toBe(true)
    expect(raisesBalance(entry({ entry_type: 'adjustment', direction: 'increase' }))).toBe(true)
    expect(raisesBalance(entry({ entry_type: 'payment' }))).toBe(false)
    expect(raisesBalance(entry({ entry_type: 'adjustment', direction: 'decrease' }))).toBe(false)
  })
})

describe('endStatus', () => {
  it.each([
    [-3, 'Ended 3 days ago', 'ended'],
    [-1, 'Ended 1 day ago', 'ended'],
    [0, 'Ends today', 'soon'],
    [1, 'Ends in 1 day', 'soon'],
    [60, 'Ends in 60 days', 'soon'],
    [61, 'Ends in 61 days', 'ok'],
    [288, 'Ends in 288 days', 'ok'],
  ])('describes %i days remaining', (days, label, tone) => {
    expect(endStatus(days)).toEqual({ label, tone })
  })
})
