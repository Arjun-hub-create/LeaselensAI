import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, Info, RefreshCw, ScrollText } from 'lucide-react'
import type { ReactNode } from 'react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { GlassCard } from '@/components/GlassCard'
import { PageHeader } from '@/components/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/states'
import { Button } from '@/components/ui/button'
import { useMe } from '@/features/auth/auth'
import { formatDateTime } from '@/features/properties/detailText'
import { summaryPairs } from '@/features/workflows/workflowsText'
import { cn } from '@/lib/utils'

import { fetchAuditLogs } from './auditApi'
import type { AuditEvent, AuditOutcome } from './auditApi'
import {
  AREA_CHOICES,
  OUTCOME_CHOICES,
  OUTCOME_CLASS,
  OUTCOME_TEXT,
  otherDetails,
  reasonText,
  resourceLink,
  sentence,
} from './auditText'

const PAGE_SIZE = 25

const SELECT_CLASS =
  'h-10 rounded-xl border border-border bg-secondary px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring'

function EventRow({ event }: { event: AuditEvent }) {
  const link = resourceLink(event.resource_type, event.resource_id)
  const reason = reasonText(event.details)
  const extra = summaryPairs(otherDetails(event.details))
  return (
    <li className="space-y-2 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="min-w-0 break-words">{sentence(event)}</p>
        <span
          className={cn(
            'shrink-0 rounded-full px-3 py-1 text-xs font-medium',
            OUTCOME_CLASS[event.outcome],
          )}
        >
          {OUTCOME_TEXT[event.outcome]}
        </span>
      </div>
      <p className="text-xs text-muted-foreground">
        {formatDateTime(event.created_at)}
        {event.actor_role ? ` · ${event.actor_role.replace(/_/g, ' ')}` : ''}
      </p>
      <details className="text-sm">
        <summary className="cursor-pointer font-medium">Details</summary>
        <dl className="mt-2 grid gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
          <div className="flex gap-1">
            <dt className="text-muted-foreground">Action:</dt>
            <dd className="break-all">{event.action}</dd>
          </div>
          <div className="flex gap-1">
            <dt className="text-muted-foreground">Result:</dt>
            <dd>
              {OUTCOME_TEXT[event.outcome]}
              {event.status_code !== null ? ` (status ${event.status_code})` : ''}
            </dd>
          </div>
          {event.resource_type ? (
            <div className="flex gap-1">
              <dt className="text-muted-foreground">About:</dt>
              <dd className="break-all">
                {event.resource_type}
                {event.resource_id ? ` ${event.resource_id}` : ''}
                {link ? (
                  <>
                    {' '}
                    <Link to={link} className="font-medium text-[#5385F7] hover:underline">
                      Open
                    </Link>
                  </>
                ) : null}
              </dd>
            </div>
          ) : null}
          {reason ? (
            <div className="flex gap-1">
              <dt className="text-muted-foreground">Reason:</dt>
              <dd>{reason}</dd>
            </div>
          ) : null}
          {extra.map(([label, value]) => (
            <div key={label} className="flex gap-1">
              <dt className="text-muted-foreground">{label}:</dt>
              <dd className="break-all">{value}</dd>
            </div>
          ))}
          <div className="flex gap-1">
            <dt className="text-muted-foreground">Event:</dt>
            <dd className="break-all">{event.id}</dd>
          </div>
        </dl>
      </details>
    </li>
  )
}

export function AuditPage() {
  const me = useMe()
  const [outcome, setOutcome] = useState<'all' | AuditOutcome>('all')
  const [area, setArea] = useState('')
  const [offset, setOffset] = useState(0)

  const role = me.data?.role
  const allowed = role === 'admin' || role === 'reviewer'

  const query = useQuery({
    queryKey: ['audit', outcome, area, offset],
    queryFn: () => fetchAuditLogs({ outcome, action: area, limit: PAGE_SIZE, offset }),
    enabled: allowed,
    placeholderData: keepPreviousData,
    retry: false,
  })
  const data = query.data
  const hasFilters = outcome !== 'all' || area !== ''

  const header = (
    <PageHeader
      title="Activity & Audit"
      description="Who changed what, when, and how it went."
      demo={me.data?.workspace.is_demo ?? false}
    />
  )

  if (me.isPending) {
    return (
      <div className="space-y-6">
        {header}
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }
  if (!allowed) {
    return (
      <div className="space-y-6">
        {header}
        <GlassCard>
          <EmptyState
            icon={ScrollText}
            title="The activity log is not available for your role"
            description="Administrators and reviewers can read it."
          />
        </GlassCard>
      </div>
    )
  }

  function clearFilters() {
    setOutcome('all')
    setArea('')
    setOffset(0)
  }

  let body: ReactNode
  if (query.isError && !data) {
    body = (
      <ErrorState
        title="Could not load the activity log"
        description="Something went wrong while loading. You can try again."
        onRetry={() => query.refetch()}
      />
    )
  } else if (!data) {
    body = (
      <div className="space-y-3 p-4" role="status" aria-label="Loading activity">
        {Array.from({ length: 5 }, (_, i) => (
          <Skeleton key={i} className="h-14 w-full" />
        ))}
      </div>
    )
  } else if (data.items.length === 0) {
    body = hasFilters ? (
      <EmptyState
        icon={ScrollText}
        title="No activity matches"
        description="Try a different outcome or area."
        action={
          <Button variant="outline" onClick={clearFilters}>
            Clear filters
          </Button>
        }
      />
    ) : (
      <EmptyState
        icon={ScrollText}
        title="No activity recorded yet"
        description="Changes made in the app will appear here."
      />
    )
  } else {
    const from = data.offset + 1
    const to = data.offset + data.items.length
    body = (
      <>
        <ol className="divide-y divide-border/60" aria-label="Recorded activity, newest first">
          {data.items.map((event) => (
            <EventRow key={event.id} event={event} />
          ))}
        </ol>
        <div className="flex items-center justify-between gap-3 border-t border-border p-4">
          <p className="text-sm text-muted-foreground" aria-live="polite">
            Showing {from}–{to} of {data.total}
          </p>
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              disabled={offset === 0}
              aria-label="Previous page"
            >
              <ChevronLeft className="size-4" />
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setOffset(offset + PAGE_SIZE)}
              disabled={to >= data.total}
              aria-label="Next page"
            >
              <ChevronRight className="size-4" />
            </Button>
          </div>
        </div>
      </>
    )
  }

  return (
    <div className="space-y-6">
      {header}

      <div className="flex items-start gap-2 rounded-xl border border-border bg-secondary/40 p-4 text-sm">
        <Info className="mt-0.5 size-4 shrink-0 text-[#5385F7]" />
        <p>
          This log records changes made through the app: who did what, when, and whether it worked. It never
          stores what was typed or uploaded, passwords or document text. Looking at pages is not recorded,
          nor is work done by the background worker or terminal commands, and a failed sign-in is recorded
          only for an account that exists.
        </p>
      </div>

      <GlassCard>
        <div className="flex flex-wrap items-end gap-3 border-b border-border p-4">
          <div className="space-y-1.5">
            <label htmlFor="audit-area" className="text-sm font-medium">
              Area
            </label>
            <select
              id="audit-area"
              value={area}
              onChange={(event) => {
                setArea(event.target.value)
                setOffset(0)
              }}
              className={SELECT_CLASS}
            >
              {AREA_CHOICES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div className="space-y-1.5">
            <label htmlFor="audit-outcome" className="text-sm font-medium">
              Outcome
            </label>
            <select
              id="audit-outcome"
              value={outcome}
              onChange={(event) => {
                setOutcome(event.target.value as 'all' | AuditOutcome)
                setOffset(0)
              }}
              className={SELECT_CLASS}
            >
              {OUTCOME_CHOICES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <Button
            variant="outline"
            className="ml-auto"
            onClick={() => query.refetch()}
            disabled={query.isFetching}
          >
            <RefreshCw className={cn('size-4', query.isFetching && 'animate-spin motion-reduce:animate-none')} />
            Refresh
          </Button>
        </div>
        {body}
      </GlassCard>
    </div>
  )
}
