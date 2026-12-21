import { describe, expect, it } from 'vitest'

import { authorText, readReminderDraft } from './approvalsText'

function payload(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    subject: 'Payment reminder: Riverside Court',
    body: 'Dear tenant,\n\nA friendly reminder.',
    property_id: 'prop-1',
    property_name: 'Riverside Court',
    as_of: '2026-11-16',
    overdue: [
      {
        currency_code: 'INR',
        overdue_amount: '77000.00',
        oldest_due_date: '2026-10-01',
        max_days_overdue: 46,
        charges: [
          { ledger_entry_id: 'c1', due_date: '2026-10-01', unsettled_amount: '38500.00', days_overdue: 46 },
          { ledger_entry_id: 'c2', due_date: '2026-11-01', unsettled_amount: '38500.00', days_overdue: 15 },
        ],
      },
    ],
    source_ledger_entry_ids: ['c1', 'c2'],
    source_document_ids: ['doc-1'],
    generated_by: 'workflow',
    model: null,
    prompt_version: null,
    ...overrides,
  }
}

describe('readReminderDraft', () => {
  it('reads a well-formed draft', () => {
    const draft = readReminderDraft(payload())

    expect(draft).not.toBeNull()
    expect(draft?.propertyName).toBe('Riverside Court')
    expect(draft?.propertyId).toBe('prop-1')
    expect(draft?.asOf).toBe('2026-11-16')
    expect(draft?.ledgerEntryCount).toBe(2)
    expect(draft?.documentIds).toEqual(['doc-1'])
    expect(draft?.generatedBy).toBe('workflow')
    expect(draft?.currencies[0]?.overdue_amount).toBe('77000.00')
    expect(draft?.currencies[0]?.charges).toHaveLength(2)
  })

  it('ignores document ids that are not text', () => {
    expect(readReminderDraft(payload({ source_document_ids: ['doc-1', 5, null] }))?.documentIds).toEqual(['doc-1'])
  })

  it.each([
    ['no subject', { subject: undefined }],
    ['a number for the body', { body: 5 }],
    ['no property id', { property_id: undefined }],
    ['overdue that is not a list', { overdue: 'none' }],
    ['ledger ids that are not a list', { source_ledger_entry_ids: 'c1' }],
    ['no author', { generated_by: undefined }],
    ['a currency with no amount', { overdue: [{ currency_code: 'INR', charges: [] }] }],
    [
      'a charge with no due date',
      {
        overdue: [
          {
            currency_code: 'INR',
            overdue_amount: '1.00',
            oldest_due_date: '2026-10-01',
            max_days_overdue: 1,
            charges: [{ unsettled_amount: '1.00', days_overdue: 1 }],
          },
        ],
      },
    ],
  ])('refuses a draft with %s', (_name, overrides) => {
    expect(readReminderDraft(payload(overrides))).toBeNull()
  })

  it('refuses an empty payload', () => {
    expect(readReminderDraft({})).toBeNull()
  })
})

describe('authorText', () => {
  it('says plainly who wrote a draft', () => {
    expect(authorText('workflow')).toContain('plain code, not by the AI model')
    expect(authorText('agent')).toContain('AI agent')
    expect(authorText('something else')).toBe('Source of this draft unknown.')
  })
})
