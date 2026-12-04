import { z } from 'zod'

import type { LedgerEntryInput } from './ledgerApi'

export const ENTRY_TYPES = [
  ['charge', 'Charge'],
  ['payment', 'Payment'],
  ['adjustment', 'Adjustment'],
] as const

// These mirror the server's limits. The server repeats every check and has the final say.
export const ledgerFormSchema = z
  .object({
    entry_type: z.enum(['charge', 'payment', 'adjustment']),
    direction: z.enum(['', 'increase', 'decrease']),
    amount: z
      .string()
      .trim()
      .regex(/^\d{1,12}(\.\d{1,2})?$/, 'Enter digits only, like 42000 or 42000.50 (at most two decimals).')
      .refine((value) => Number(value) > 0, 'The amount must be above zero.'),
    currency_code: z
      .string()
      .trim()
      .regex(/^[A-Za-z]{3}$/, 'Use a three-letter currency code, for example INR.'),
    due_date: z.string().trim(),
    reference: z.string().trim().max(80, 'Use at most 80 characters.'),
    description: z.string().trim().max(2000, 'Use at most 2000 characters.'),
  })
  .refine((values) => values.entry_type !== 'adjustment' || values.direction !== '', {
    message: 'Choose whether the adjustment increases or decreases the balance.',
    path: ['direction'],
  })

export type LedgerFormValues = z.infer<typeof ledgerFormSchema>

export function emptyLedgerValues(currency: string): LedgerFormValues {
  return {
    entry_type: 'charge',
    direction: '',
    amount: '',
    currency_code: currency,
    due_date: '',
    reference: '',
    description: '',
  }
}

/** Only what the chosen entry type uses. A hidden field's leftover value is never sent. */
export function toLedgerInput(values: LedgerFormValues): LedgerEntryInput {
  const input: LedgerEntryInput = {
    entry_type: values.entry_type,
    amount: values.amount,
    currency_code: values.currency_code.toUpperCase(),
  }
  if (values.entry_type === 'adjustment' && values.direction !== '') {
    input.direction = values.direction
  }
  if (values.entry_type === 'charge' && values.due_date !== '') {
    input.due_date = values.due_date
  }
  if (values.reference !== '') input.reference = values.reference
  if (values.description !== '') input.description = values.description
  return input
}