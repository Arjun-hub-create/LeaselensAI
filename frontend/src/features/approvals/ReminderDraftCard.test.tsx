import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { formatMoney } from '@/features/properties/detailText'
import { makeApiError } from '@/test/apiError'
import { renderWithProviders } from '@/test/render'

import { decideApproval } from './approvalsApi'
import type { ApprovalItem } from './approvalsApi'
import { ReminderDraftCard } from './ReminderDraftCard'

vi.mock('./approvalsApi', () => ({ decideApproval: vi.fn() }))

function payload(overrides: Record<string, unknown> = {}): Record<string, unknown> {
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

function show(overrides: Partial<ApprovalItem> = {}, canDecide = true) {
  const user = userEvent.setup()
  renderWithProviders(
    <ul>
      <ReminderDraftCard item={item(overrides)} canDecide={canDecide} />
    </ul>,
  )
  return user
}

describe('ReminderDraftCard', () => {
  it('shows the property, the amount, the status and where the text came from', () => {
    show()

    expect(screen.getByRole('link', { name: 'Riverside Court' })).toHaveAttribute(
      'href',
      '/properties/prop-1?tab=ledger',
    )
    expect(screen.getByText(formatMoney('77000.00', 'INR'))).toBeInTheDocument()
    expect(screen.getByText('Waiting for a decision')).toBeInTheDocument()
    expect(screen.getByText(/plain code, not by the AI model/)).toBeInTheDocument()
    expect(screen.getByText(/Dear tenant/)).toBeInTheDocument()
  })

  it('says it is an agent draft when an agent wrote it', () => {
    show({ payload: payload({ generated_by: 'agent' }) })

    expect(screen.getByText(/Drafted by the AI agent/)).toBeInTheDocument()
  })

  it('offers no decision to someone who may not decide', () => {
    show({}, false)

    expect(screen.queryByRole('button', { name: /approve draft/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /reject/i })).not.toBeInTheDocument()
    expect(screen.getByText('Only administrators and reviewers can approve or reject a draft.')).toBeInTheDocument()
  })

  it('approves with one click and says that nothing is sent', async () => {
    vi.mocked(decideApproval).mockResolvedValue({} as ApprovalItem)
    const user = show()

    expect(screen.getByText(/does not send anything/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Approve draft' }))

    expect(decideApproval).toHaveBeenCalledWith('approval-1', { decision: 'approve' })
  })

  it('needs a typed reason before a rejection can be confirmed, and sends it trimmed', async () => {
    vi.mocked(decideApproval).mockResolvedValue({} as ApprovalItem)
    const user = show()

    await user.click(screen.getByRole('button', { name: 'Reject' }))
    const confirm = screen.getByRole('button', { name: 'Confirm rejection' })
    expect(confirm).toBeDisabled()

    await user.type(screen.getByLabelText('Why are you rejecting this draft?'), '   ')
    expect(confirm).toBeDisabled()
    await user.type(screen.getByLabelText('Why are you rejecting this draft?'), '  Already paid.  ')
    expect(confirm).toBeEnabled()
    await user.click(confirm)

    expect(decideApproval).toHaveBeenCalledWith('approval-1', { decision: 'reject', note: 'Already paid.' })
  })

  it('lets a rejection be cancelled without sending anything', async () => {
    const user = show()

    await user.click(screen.getByRole('button', { name: 'Reject' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(screen.queryByLabelText('Why are you rejecting this draft?')).not.toBeInTheDocument()
    expect(decideApproval).not.toHaveBeenCalled()
  })

  it('shows the server message when a decision is refused', async () => {
    vi.mocked(decideApproval).mockRejectedValue(await makeApiError(409, 'This request has already been decided.'))
    const user = show()

    await user.click(screen.getByRole('button', { name: 'Approve draft' }))

    expect(await screen.findByText('This request has already been decided.')).toBeInTheDocument()
  })

  it('shows a decided draft with who decided, when and why, and no buttons', () => {
    show({
      status: 'rejected',
      decision_by_name: 'Dev',
      decision_note: 'Already paid.',
      decision_at: '2026-11-17T10:00:00Z',
    })

    expect(screen.getByText(/Rejected by Dev/)).toBeInTheDocument()
    expect(screen.getByText(/Note: Already paid\./)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /approve draft/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reject' })).not.toBeInTheDocument()
  })

  it('cannot approve a draft it cannot read, but can still reject it', () => {
    show({ payload: { subject: 'only a subject' } })

    expect(screen.getByText(/could not be read/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve draft' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reject' })).toBeInTheDocument()
  })

  it('shows the message as plain text, never as HTML', () => {
    const { container } = renderWithProviders(
      <ul>
        <ReminderDraftCard
          item={item({ payload: payload({ body: 'Hello <img src=x onerror=alert(1)>' }) })}
          canDecide
        />
      </ul>,
    )

    expect(screen.getByText(/Hello <img src=x onerror=alert\(1\)>/)).toBeInTheDocument()
    expect(container.querySelector('img')).toBeNull()
  })
})
