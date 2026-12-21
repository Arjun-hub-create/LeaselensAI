import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { Button } from '@/components/ui/button'
import { errorMessage } from '@/features/documents/reviewText'
import { formatDate, formatDateTime, formatMoney } from '@/features/properties/detailText'
import { cn } from '@/lib/utils'

import { decideApproval } from './approvalsApi'
import type { ApprovalItem, DecisionInput } from './approvalsApi'
import { APPROVAL_STATUS_CLASS, APPROVAL_STATUS_TEXT, authorText, readReminderDraft } from './approvalsText'

const MAX_REASON = 1000

type ReminderDraftCardProps = { item: ApprovalItem; canDecide: boolean }

export function ReminderDraftCard({ item, canDecide }: ReminderDraftCardProps) {
  const queryClient = useQueryClient()
  const draft = readReminderDraft(item.payload)
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string | null>(null)

  const decide = useMutation({
    mutationFn: (input: DecisionInput) => decideApproval(item.id, input),
    onSuccess: async () => {
      setError(null)
      setRejecting(false)
      await queryClient.invalidateQueries({ queryKey: ['approvals'] })
    },
    onError: (failure) => setError(errorMessage(failure)),
  })

  const reasonId = `reject-reason-${item.id}`
  const trimmedReason = reason.trim()

  return (
    <li className="space-y-4 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="break-words font-medium">
            Payment reminder draft ·{' '}
            {draft ? (
              <Link to={`/properties/${draft.propertyId}?tab=ledger`} className="hover:underline">
                {draft.propertyName}
              </Link>
            ) : (
              'unreadable draft'
            )}
          </p>
          <p className="mt-1 text-sm text-muted-foreground">
            Prepared {formatDateTime(item.created_at)}
            {item.requested_by_name ? ` by ${item.requested_by_name}` : ''}
            {draft ? ` · ${authorText(draft.generatedBy)}` : ''}
          </p>
        </div>
        <span
          className={cn(
            'shrink-0 rounded-full px-3 py-1 text-xs font-medium',
            APPROVAL_STATUS_CLASS[item.status],
          )}
        >
          {APPROVAL_STATUS_TEXT[item.status]}
        </span>
      </div>

      {draft ? (
        <>
          <ul className="space-y-1 text-sm">
            {draft.currencies.map((currency) => (
              <li key={currency.currency_code}>
                <strong>{formatMoney(currency.overdue_amount, currency.currency_code)}</strong> overdue,
                oldest due {formatDate(currency.oldest_due_date)} (up to {currency.max_days_overdue}{' '}
                {currency.max_days_overdue === 1 ? 'day' : 'days'}), as of {formatDate(draft.asOf)}
              </li>
            ))}
          </ul>

          <details className="text-sm">
            <summary className="cursor-pointer font-medium">Show the full message</summary>
            <p className="mt-3 break-words text-xs uppercase tracking-wide text-muted-foreground">
              Subject
            </p>
            <p className="break-words">{draft.subject}</p>
            <p className="mt-3 text-xs uppercase tracking-wide text-muted-foreground">Message</p>
            <pre className="mt-1 whitespace-pre-wrap break-words rounded-xl border border-border bg-secondary/30 p-4 font-sans text-sm">
              {draft.body}
            </pre>
          </details>

          <details className="text-sm">
            <summary className="cursor-pointer font-medium">
              Evidence: {draft.ledgerEntryCount} ledger{' '}
              {draft.ledgerEntryCount === 1 ? 'entry' : 'entries'}
            </summary>
            <ul className="mt-3 space-y-1 text-muted-foreground">
              {draft.currencies.flatMap((currency) =>
                currency.charges.map((charge) => (
                  <li key={`${currency.currency_code}-${charge.due_date}-${charge.unsettled_amount}`}>
                    Due {formatDate(charge.due_date)}:{' '}
                    {formatMoney(charge.unsettled_amount, currency.currency_code)} unpaid,{' '}
                    {charge.days_overdue} {charge.days_overdue === 1 ? 'day' : 'days'} overdue
                  </li>
                )),
              )}
            </ul>
            <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1">
              <Link
                to={`/properties/${draft.propertyId}?tab=ledger`}
                className="font-medium text-[#5385F7] hover:underline"
              >
                Open the ledger
              </Link>
              {draft.documentIds.map((documentId, index) => (
                <Link
                  key={documentId}
                  to={`/documents/${documentId}/review`}
                  className="font-medium text-[#5385F7] hover:underline"
                >
                  {draft.documentIds.length === 1 ? 'Lease document' : `Source document ${index + 1}`}
                </Link>
              ))}
            </p>
          </details>
        </>
      ) : (
        <p className="text-sm text-[#FFA552]">
          This draft could not be read, so it cannot be approved. It can still be rejected.
        </p>
      )}

      {item.status === 'pending' ? (
        canDecide ? (
          <div className="space-y-3">
            {rejecting ? (
              <div className="space-y-2">
                <label htmlFor={reasonId} className="text-sm font-medium">
                  Why are you rejecting this draft?
                </label>
                <textarea
                  id={reasonId}
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  maxLength={MAX_REASON}
                  rows={2}
                  className="w-full rounded-xl border border-border bg-secondary px-3 py-2 text-sm outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring"
                />
                <div className="flex flex-wrap gap-3">
                  <Button
                    onClick={() => decide.mutate({ decision: 'reject', note: trimmedReason })}
                    disabled={trimmedReason === '' || decide.isPending}
                  >
                    {decide.isPending ? 'Saving...' : 'Confirm rejection'}
                  </Button>
                  <Button
                    variant="outline"
                    onClick={() => setRejecting(false)}
                    disabled={decide.isPending}
                  >
                    Cancel
                  </Button>
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap gap-3">
                {draft ? (
                  <Button
                    onClick={() => decide.mutate({ decision: 'approve' })}
                    disabled={decide.isPending}
                  >
                    {decide.isPending ? 'Saving...' : 'Approve draft'}
                  </Button>
                ) : null}
                <Button variant="outline" onClick={() => setRejecting(true)} disabled={decide.isPending}>
                  Reject
                </Button>
              </div>
            )}
            <p className="text-xs text-muted-foreground">
              Approving records your decision. It does not send anything: there is no sending feature in this
              build.
            </p>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">
            Only administrators and reviewers can approve or reject a draft.
          </p>
        )
      ) : (
        <p className="text-sm text-muted-foreground">
          {APPROVAL_STATUS_TEXT[item.status]}
          {item.decision_by_name ? ` by ${item.decision_by_name}` : ''}
          {item.decision_at ? ` on ${formatDateTime(item.decision_at)}` : ''}
          {item.decision_note ? `. Note: ${item.decision_note}` : '.'}
        </p>
      )}

      {error ? (
        <p role="alert" className="rounded-lg bg-[#FF8A8A]/10 p-3 text-sm text-[#FF8A8A]">
          {error}
        </p>
      ) : null}
    </li>
  )
}