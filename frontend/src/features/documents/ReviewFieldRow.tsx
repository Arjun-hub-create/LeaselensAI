import type { LucideIcon } from 'lucide-react'
import {
  Check,
  CircleCheck,
  CircleDashed,
  CircleX,
  FileSearch,
  Pencil,
  TriangleAlert,
  X,
} from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

import type { FieldStatus, ReviewFieldData } from './reviewApi'
import { problemText } from './reviewText'

type ReviewFieldRowProps = {
  field: ReviewFieldData
  isActive: boolean
  canDecide: boolean // the right role AND the document is awaiting review
  busy: boolean
  error: string | null
  // Each action resolves to true when the server accepted it.
  onApprove: () => Promise<boolean>
  onCorrect: (value: string) => Promise<boolean>
  onReject: (reason: string) => Promise<boolean>
  onReset: () => Promise<boolean>
  onShowEvidence: (page: number, quote: string) => void
}

const statusStyles: Record<FieldStatus, { label: string; icon: LucideIcon; className: string }> = {
  pending: { label: 'Pending', icon: CircleDashed, className: 'bg-secondary text-muted-foreground' },
  approved: { label: 'Approved', icon: CircleCheck, className: 'bg-[#0DBD9E]/15 text-[#3FE0C2]' },
  corrected: { label: 'Corrected', icon: Pencil, className: 'bg-[#A948F6]/15 text-[#D9A8FF]' },
  rejected: { label: 'Rejected', icon: CircleX, className: 'bg-destructive/15 text-[#FF8A8A]' },
}

const PLACEHOLDERS = {
  text: '',
  date: 'e.g. 30 June 2027',
  money: 'e.g. INR 42,000',
  integer: 'e.g. 60',
} as const

export function ReviewFieldRow({
  field,
  isActive,
  canDecide,
  busy,
  error,
  onApprove,
  onCorrect,
  onReject,
  onReset,
  onShowEvidence,
}: ReviewFieldRowProps) {
  const [mode, setMode] = useState<'view' | 'edit' | 'reject'>('view')
  const [draft, setDraft] = useState('')

  const status = statusStyles[field.review_status]
  const StatusIcon = status.icon
  const pending = field.review_status === 'pending'
  const shownValue = field.corrected_value ?? field.raw_value
  const hasValue = field.raw_value !== null
  const canApprove = hasValue && field.normalised_value !== null
  const showProblems =
    field.problems.length > 0 && (pending || field.review_status === 'rejected')
  const inputClass =
    'h-9 min-w-0 flex-1 rounded-lg border border-border bg-secondary px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring'

  function startEdit() {
    setDraft(field.raw_value ?? '')
    setMode('edit')
  }

  function startReject() {
    setDraft('')
    setMode('reject')
  }

  async function submitEdit() {
    const value = draft.trim()
    if (value === '') return
    if (await onCorrect(value)) setMode('view')
  }

  async function submitReject() {
    const reason = draft.trim()
    if (reason === '') return
    if (await onReject(reason)) setMode('view')
  }

  return (
    <li
      className={cn(
        'rounded-xl border border-border bg-secondary/30 p-4',
        isActive && 'border-[#A948F6] ring-1 ring-[#A948F6]/60',
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-xs uppercase tracking-wide text-muted-foreground">
            {field.label}
            {field.required ? <span className="ml-1 text-[#F97D0B]">Required</span> : null}
          </p>
          {shownValue === null ? (
            <p className="mt-1 text-sm italic text-muted-foreground">Not found in the document</p>
          ) : (
            <p className="mt-1 break-words text-base font-medium">{shownValue}</p>
          )}
          {shownValue !== null &&
          field.normalised_value !== null &&
          field.normalised_value !== shownValue ? (
            <p className="mt-0.5 text-xs text-muted-foreground">Read as: {field.normalised_value}</p>
          ) : null}
          {field.review_status === 'corrected' && field.raw_value !== null ? (
            <p className="mt-0.5 text-xs text-muted-foreground">
              The model found: {field.raw_value}
            </p>
          ) : null}
        </div>
        <span
          className={cn(
            'inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium',
            status.className,
          )}
        >
          <StatusIcon className="size-3.5" />
          {status.label}
        </span>
      </div>

      {field.page_number !== null && field.evidence_quote !== null ? (
        <div className="mt-3">
          <button
            type="button"
            onClick={() => onShowEvidence(field.page_number as number, field.evidence_quote as string)}
            className="inline-flex items-center gap-1.5 text-sm font-medium text-[#5385F7] hover:underline"
          >
            <FileSearch className="size-4" />
            Show evidence on page {field.page_number}
          </button>
          <p className="mt-1 text-xs italic text-muted-foreground">“{field.evidence_quote}”</p>
          {field.review_status === 'corrected' ? (
            <p className="mt-1 text-xs text-muted-foreground">
              This evidence shows what the model originally found, not the correction.
            </p>
          ) : null}
        </div>
      ) : null}

      {showProblems ? (
        <div className="mt-3 rounded-lg bg-[#F97D0B]/10 p-3 text-sm text-[#FFA552]">
          <p className="flex items-center gap-2 font-medium">
            <TriangleAlert className="size-4" />
            Please check
          </p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            {field.problems.map((code) => (
              <li key={code}>{problemText(code)}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {field.review_status === 'rejected' && field.review_note ? (
        <p className="mt-3 text-sm text-[#FF8A8A]">Reason: {field.review_note}</p>
      ) : null}

      {field.reviewed_at ? (
        <p className="mt-2 text-xs text-muted-foreground">
          Decided on {new Date(field.reviewed_at).toLocaleString('en-IN')}
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="mt-3 text-sm text-[#FF8A8A]">
          {error}
        </p>
      ) : null}

      {canDecide && mode === 'view' && pending ? (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button size="sm" onClick={() => void onApprove()} disabled={!canApprove || busy}>
            <Check className="size-4" />
            Approve
          </Button>
          <Button size="sm" variant="outline" onClick={startEdit} disabled={busy}>
            <Pencil className="size-4" />
            {hasValue ? 'Edit' : 'Enter value'}
          </Button>
          <Button size="sm" variant="outline" onClick={startReject} disabled={!hasValue || busy}>
            <X className="size-4" />
            Reject
          </Button>
        </div>
      ) : null}

      {canDecide && mode === 'view' && !pending ? (
        <div className="mt-4">
          <Button size="sm" variant="outline" onClick={() => void onReset()} disabled={busy}>
            Change decision
          </Button>
        </div>
      ) : null}

      {canDecide && mode === 'edit' ? (
        <form
          className="mt-4 flex flex-wrap items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            void submitEdit()
          }}
        >
          <input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            aria-label={`New value for ${field.label}`}
            placeholder={PLACEHOLDERS[field.kind]}
            className={inputClass}
          />
          <Button size="sm" type="submit" disabled={draft.trim() === '' || busy}>
            Save
          </Button>
          <Button size="sm" type="button" variant="outline" onClick={() => setMode('view')}>
            Cancel
          </Button>
        </form>
      ) : null}

      {canDecide && mode === 'reject' ? (
        <form
          className="mt-4 flex flex-wrap items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            void submitReject()
          }}
        >
          <input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            aria-label={`Reason for rejecting ${field.label}`}
            placeholder="Reason for rejecting"
            className={inputClass}
          />
          <Button size="sm" type="submit" disabled={draft.trim() === '' || busy}>
            Confirm
          </Button>
          <Button size="sm" type="button" variant="outline" onClick={() => setMode('view')}>
            Cancel
          </Button>
        </form>
      ) : null}
    </li>
  )
}