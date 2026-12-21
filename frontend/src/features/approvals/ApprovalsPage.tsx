import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, ClipboardCheck, FileSearch } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { DocumentStatusBadge } from '@/components/DocumentStatusBadge'
import { GlassCard } from '@/components/GlassCard'
import { PageHeader } from '@/components/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/states'
import { Button } from '@/components/ui/button'
import { useMe } from '@/features/auth/auth'
import { documentTypeLabels } from '@/features/documents/demoDocuments'
import { fetchDocuments } from '@/features/documents/documentsApi'

import { fetchApprovals } from './approvalsApi'
import { ReminderDraftCard } from './ReminderDraftCard'

const REVIEW_LIMIT = 50
const PAGE_SIZE = 10

type View = 'pending' | 'all'

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })
}

function Proposals({ canDecide }: { canDecide: boolean }) {
  const [view, setView] = useState<View>('pending')
  const [offset, setOffset] = useState(0)

  const query = useQuery({
    queryKey: ['approvals', view, offset],
    queryFn: () => fetchApprovals({ status: view, limit: PAGE_SIZE, offset }),
    placeholderData: keepPreviousData,
    retry: false,
  })
  const data = query.data

  function choose(next: View) {
    setView(next)
    setOffset(0)
  }

  let body
  if (query.isError && !data) {
    body = (
      <ErrorState
        title="Could not load proposals"
        description="Something went wrong while loading. You can try again."
        onRetry={() => query.refetch()}
      />
    )
  } else if (!data) {
    body = (
      <div className="space-y-3 p-4" role="status" aria-label="Loading proposals">
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    )
  } else if (data.total === 0) {
    body =
      view === 'pending' ? (
        <EmptyState
          icon={ClipboardCheck}
          title="Nothing is waiting for a decision"
          description="Run the Overdue payment reminder drafts workflow on the Workflows page. Each draft it prepares waits here."
        />
      ) : (
        <EmptyState
          icon={ClipboardCheck}
          title="No requests yet"
          description="Requests from workflows will appear here, with their decisions."
        />
      )
  } else {
    const from = data.offset + 1
    const to = data.offset + data.items.length
    body = (
      <>
        <ul className="divide-y divide-border/60">
          {data.items.map((item) => (
            <ReminderDraftCard key={item.id} item={item} canDecide={canDecide} />
          ))}
        </ul>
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
    <GlassCard>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border p-4">
        <div>
          <h2 className="text-lg font-semibold">Workflow proposals</h2>
          <p className="text-sm text-muted-foreground">
            Drafts prepared by workflows (and, later, the agent). Nothing happens until a person decides, and
            even then nothing is sent.
          </p>
        </div>
        <div className="flex gap-2" role="group" aria-label="Which requests to show">
          <Button
            size="sm"
            variant={view === 'pending' ? 'default' : 'outline'}
            aria-pressed={view === 'pending'}
            onClick={() => choose('pending')}
          >
            Waiting for a decision
          </Button>
          <Button
            size="sm"
            variant={view === 'all' ? 'default' : 'outline'}
            aria-pressed={view === 'all'}
            onClick={() => choose('all')}
          >
            All requests
          </Button>
        </div>
      </div>
      {body}
    </GlassCard>
  )
}

export function ApprovalsPage() {
  const me = useMe()
  const canDecide = me.data?.role === 'admin' || me.data?.role === 'reviewer'
  const reviews = useQuery({
    queryKey: ['documents', 'approvals'],
    queryFn: () => fetchDocuments({ q: '', status: 'needs_review', limit: REVIEW_LIMIT, offset: 0 }),
    retry: false,
  })

  const items = reviews.data?.items ?? []
  const total = reviews.data?.total ?? 0

  return (
    <div className="space-y-6">
      <PageHeader
        title="Approvals"
        description="Items waiting for a human decision."
        demo={me.data?.workspace.is_demo ?? false}
      />

      <GlassCard>
        <div className="border-b border-border p-4">
          <h2 className="text-lg font-semibold">Extraction reviews</h2>
          <p className="text-sm text-muted-foreground">Documents whose extracted fields need checking.</p>
        </div>

        {reviews.isPending ? (
          <div className="space-y-3 p-4" role="status" aria-label="Loading approvals">
            {Array.from({ length: 3 }, (_, i) => (
              <Skeleton key={i} className="h-12 w-full" />
            ))}
          </div>
        ) : reviews.isError ? (
          <ErrorState
            title="Could not load approvals"
            description="Something went wrong while loading. You can try again."
            onRetry={() => reviews.refetch()}
          />
        ) : total === 0 ? (
          <EmptyState
            icon={ClipboardCheck}
            title="Nothing waiting for review"
            description="Documents that need their fields checked will appear here."
          />
        ) : (
          <>
            <ul>
              {items.map((d) => (
                <li
                  key={d.id}
                  className="flex flex-wrap items-center justify-between gap-3 border-b border-border/60 p-4 last:border-0"
                >
                  <div className="min-w-0">
                    <p className="break-words font-medium">{d.original_filename}</p>
                    <p className="text-sm text-muted-foreground">
                      {documentTypeLabels[d.document_type]} · uploaded {formatDate(d.created_at)}
                    </p>
                  </div>
                  <div className="flex items-center gap-4">
                    <DocumentStatusBadge status={d.status} />
                    <Link
                      to={`/documents/${d.id}/review`}
                      className="inline-flex items-center gap-1.5 text-sm font-medium text-[#5385F7] hover:underline"
                    >
                      <FileSearch className="size-4" />
                      Review
                    </Link>
                  </div>
                </li>
              ))}
            </ul>
            {total > items.length ? (
              <p className="border-t border-border p-4 text-sm text-muted-foreground">
                Showing the first {items.length} of {total}.
              </p>
            ) : null}
          </>
        )}
      </GlassCard>

      <Proposals canDecide={canDecide} />
    </div>
  )
}