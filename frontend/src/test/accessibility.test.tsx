import userEvent from '@testing-library/user-event'
import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { AgentToolCall } from '@/features/agents/agentsApi'
import { ToolTrail } from '@/features/agents/ToolTrail'
import { decideApproval } from '@/features/approvals/approvalsApi'
import type { ApprovalItem } from '@/features/approvals/approvalsApi'
import { ReminderDraftCard } from '@/features/approvals/ReminderDraftCard'
import { AddLedgerEntry } from '@/features/properties/AddLedgerEntry'
import { renderWithProviders } from '@/test/render'

import { violations } from './axe'

vi.mock('@/features/approvals/approvalsApi', () => ({ decideApproval: vi.fn() }))
vi.mock('@/features/properties/ledgerApi', () => ({ addLedgerEntry: vi.fn() }))

function call(overrides: Partial<AgentToolCall> = {}): AgentToolCall {
  return {
    id: 'c1',
    tool_name: 'get_overdue_status',
    status: 'ok',
    error_code: null,
    arguments: { property_code: 'PROP-002' },
    result_summary: { code: 'ok', any_overdue: true, currencies: 1 },
    approval_request_id: null,
    started_at: '2026-12-01T09:00:00Z',
    finished_at: '2026-12-01T09:00:01Z',
    duration_ms: 1000,
    ...overrides,
  }
}

function payload(): Record<string, unknown> {
  return {
    subject: 'Payment reminder: Riverside Court',
    body: 'Dear tenant,\n\nA friendly reminder.\n\nKind regards,\nNorthstar',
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
          { ledger_entry_id: 'c1', due_date: '2026-10-01', unsettled_amount: '77000.00', days_overdue: 46 },
        ],
      },
    ],
    source_ledger_entry_ids: ['c1'],
    source_document_ids: ['doc-1'],
    generated_by: 'workflow',
    model: null,
    prompt_version: null,
  }
}

function item(overrides: Partial<ApprovalItem> = {}): ApprovalItem {
  return {
    id: 'approval-1',
    action_type: 'reminder_draft',
    target_type: 'property',
    target_id: 'prop-1',
    status: 'pending',
    requested_by_name: 'Maya',
    decision_by_name: null,
    decision_note: null,
    decision_at: null,
    created_at: '2026-11-16T09:00:00Z',
    workflow_run_id: null,
    payload: payload(),
    ...overrides,
  }
}

function card(overrides: Partial<ApprovalItem> = {}, canDecide = true) {
  return renderWithProviders(
    <ul>
      <ReminderDraftCard item={item(overrides)} canDecide={canDecide} />
    </ul>,
  )
}

function ledgerForm() {
  return renderWithProviders(
    <AddLedgerEntry propertyId="prop-1" defaultCurrency="INR" onDone={vi.fn()} onCancel={vi.fn()} />,
  )
}

describe('accessibility rules that work without a real browser', () => {
  it('the agent step list: ok, refused, failed and a prepared draft', async () => {
    const { container } = renderWithProviders(
      <ToolTrail
        calls={[
          call({ id: 'a' }),
          call({ id: 'b', tool_name: 'send_email', status: 'invalid', error_code: 'UNKNOWN_TOOL', result_summary: {} }),
          call({ id: 'c', status: 'error', error_code: 'NOT_FOUND', result_summary: {} }),
          call({ id: 'd', tool_name: 'prepare_reminder_draft', approval_request_id: 'ap1' }),
        ]}
      />,
    )

    expect(await violations(container)).toEqual([])
  })

  it('the agent step list when empty', async () => {
    const { container } = renderWithProviders(<ToolTrail calls={[]} />)

    expect(await violations(container)).toEqual([])
  })

  it('a draft waiting for a decision, for someone who can decide', async () => {
    const { container } = card()

    expect(await violations(container)).toEqual([])
  })

  it('a draft waiting for a decision, for someone who cannot decide', async () => {
    const { container } = card({}, false)

    expect(await violations(container)).toEqual([])
  })

  it('a draft with the rejection reason box open', async () => {
    const user = userEvent.setup()
    const { container } = card()

    await user.click(screen.getByRole('button', { name: 'Reject' }))

    expect(await violations(container)).toEqual([])
  })

  it('a draft whose decision failed, with the error showing', async () => {
    const user = userEvent.setup()
    vi.mocked(decideApproval).mockRejectedValue(new Error('refused'))
    const { container } = card()

    await user.click(screen.getByRole('button', { name: 'Approve draft' }))
    await screen.findByRole('alert')

    expect(await violations(container)).toEqual([])
  })

  it('a decided draft', async () => {
    const { container } = card({
      status: 'approved',
      decision_by_name: 'Dev',
      decision_at: '2026-11-17T10:00:00Z',
    })

    expect(await violations(container)).toEqual([])
  })

  it('a draft that cannot be read', async () => {
    const { container } = card({ payload: { subject: 'only a subject' } })

    expect(await violations(container)).toEqual([])
  })

  it('the ledger entry form as it opens', async () => {
    const { container } = ledgerForm()

    expect(await violations(container)).toEqual([])
  })

  it('the ledger entry form for an adjustment, with its error messages showing', async () => {
    const user = userEvent.setup()
    const { container } = ledgerForm()

    await user.selectOptions(screen.getByLabelText('Entry type'), 'adjustment')
    await user.click(screen.getByRole('button', { name: 'Add entry' }))
    await screen.findByText('Choose whether the adjustment increases or decreases the balance.')

    expect(await violations(container)).toEqual([])
  })
})

describe('the accessibility checker itself', () => {
  it('does catch a form field with no label, so a clean result means something', async () => {
    const { container } = renderWithProviders(<input type="text" />)

    const found = await violations(container)

    expect(found.some((line) => line.startsWith('label:'))).toBe(true)
  })
})
