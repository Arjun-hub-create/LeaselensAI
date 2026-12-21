import { describe, expect, it } from 'vitest'

import { emptyLedgerValues, ledgerFormSchema, toLedgerInput } from './ledgerForm'
import type { LedgerFormValues } from './ledgerForm'

const charge: LedgerFormValues = { ...emptyLedgerValues('INR'), amount: '25000' }

function problems(values: LedgerFormValues): string[] {
  const result = ledgerFormSchema.safeParse(values)
  return result.success ? [] : result.error.issues.map((issue) => issue.path.join('.'))
}

describe('ledgerFormSchema', () => {
  it('accepts a simple charge', () => {
    expect(problems(charge)).toEqual([])
  })

  it.each(['42000', '42000.5', '42000.50', '0.01', '999999999999.99'])('accepts the amount %s', (amount) => {
    expect(problems({ ...charge, amount })).toEqual([])
  })

  it.each(['', 'abc', '0', '0.00', '-5', '10.999', '1,000', '1234567890123', '12.', '.5', ' '])(
    'rejects the amount %j',
    (amount) => {
      expect(problems({ ...charge, amount })).toContain('amount')
    },
  )

  it.each(['IN', 'RUPEES', '', '12A'])('rejects the currency %j', (currency_code) => {
    expect(problems({ ...charge, currency_code })).toContain('currency_code')
  })

  it('accepts a currency in lower case', () => {
    expect(problems({ ...charge, currency_code: 'inr' })).toEqual([])
  })

  it('needs a direction for an adjustment, and the problem is shown on the direction field', () => {
    expect(problems({ ...charge, entry_type: 'adjustment', direction: '' })).toEqual(['direction'])
    expect(problems({ ...charge, entry_type: 'adjustment', direction: 'increase' })).toEqual([])
  })

  it('does not need a direction for a charge or a payment', () => {
    expect(problems({ ...charge, entry_type: 'payment', direction: '' })).toEqual([])
  })

  it('limits the reference and description lengths', () => {
    expect(problems({ ...charge, reference: 'x'.repeat(81) })).toContain('reference')
    expect(problems({ ...charge, description: 'x'.repeat(2001) })).toContain('description')
  })
})

describe('toLedgerInput', () => {
  it('sends a charge with its due date, an upper-case currency and the amount as text', () => {
    const input = toLedgerInput({ ...charge, currency_code: 'inr', due_date: '2026-12-01', reference: 'RENT-DEC' })

    expect(input).toEqual({
      entry_type: 'charge',
      amount: '25000',
      currency_code: 'INR',
      due_date: '2026-12-01',
      reference: 'RENT-DEC',
    })
  })

  it('sends the direction only for an adjustment, and no due date', () => {
    const input = toLedgerInput({
      ...charge,
      entry_type: 'adjustment',
      direction: 'decrease',
      due_date: '2026-12-01',
    })

    expect(input.direction).toBe('decrease')
    expect('due_date' in input).toBe(false)
  })

  it('forgets a direction left over from an earlier choice when the type is not an adjustment', () => {
    const input = toLedgerInput({ ...charge, entry_type: 'payment', direction: 'increase' })

    expect('direction' in input).toBe(false)
  })

  it('leaves out blank optional fields', () => {
    const input = toLedgerInput(charge)

    expect(Object.keys(input).sort()).toEqual(['amount', 'currency_code', 'entry_type'])
  })

  it('keeps the amount exactly as typed, never turning it into a number', () => {
    expect(toLedgerInput({ ...charge, amount: '0.10' }).amount).toBe('0.10')
  })
})
