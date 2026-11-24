import { useQuery } from '@tanstack/react-query'
import { CalendarClock } from 'lucide-react'
import { Link } from 'react-router-dom'

import { GlassCard } from '@/components/GlassCard'
import { EmptyState, ErrorState, Skeleton } from '@/components/states'
import { cn } from '@/lib/utils'

import { EXPIRY_WINDOW_DAYS, fetchExpiries } from '../dashboard/expiriesApi'

const SHOWN = 5

function daysLabel(days: number): string {
  if (days === 0) return 'Today'
  if (days === 1) return 'Tomorrow'
  return `In ${days} days`
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  })
}

export function UpcomingExpiries() {
  const query = useQuery({
    queryKey: ['expiries', EXPIRY_WINDOW_DAYS],
    queryFn: () => fetchExpiries(EXPIRY_WINDOW_DAYS),
    retry: false,
  })

  const items = query.data?.items ?? []
  const shown = items.slice(0, SHOWN)

  return (
    <GlassCard className="p-5">
      <h2 className="flex items-center gap-3 text-lg font-semibold">
        <CalendarClock className="size-6 text-[#F97D0B]" />
        Upcoming expiries
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        Approved records ending in the next {EXPIRY_WINDOW_DAYS} days. This panel uses real data.
      </p>

      {query.isPending ? (
        <div className="mt-4 space-y-2" role="status" aria-label="Loading expiries">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-14 w-full" />
          ))}
        </div>
      ) : query.isError ? (
        <ErrorState
          title="Could not load expiries"
          description="Something went wrong while loading. You can try again."
          onRetry={() => query.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          icon={CalendarClock}
          title="Nothing expiring soon"
          description="Only approved records are counted. Approve a reviewed document and it will appear here."
        />
      ) : (
        <>
          <ul className="mt-4 space-y-2">
            {shown.map((item) => (
              <li key={`${item.kind}-${item.record_id}`}>
                <Link
                  to={`/documents/${item.document_id}/review`}
                  className="flex items-center justify-between gap-4 rounded-xl border border-border bg-secondary/40 px-4 py-3 transition-colors hover:bg-secondary"
                >
                  <span className="min-w-0">
                    <span className="block text-sm font-medium">
                      {item.title} · {item.reference}
                    </span>
                    <span className="block text-xs text-muted-foreground">
                      {item.property_name ?? 'No property assigned'} · ends {formatDate(item.expires_on)}
                    </span>
                  </span>
                  <span
                    className={cn(
                      'shrink-0 rounded-full px-3 py-1 text-xs font-medium',
                      item.days_remaining <= 14
                        ? 'bg-[#F97D0B]/20 text-[#FFA552]'
                        : 'bg-[#0866F8]/20 text-[#7FA8FF]',
                    )}
                  >
                    {daysLabel(item.days_remaining)}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          {items.length > shown.length ? (
            <p className="mt-3 text-xs text-muted-foreground">
              Showing {shown.length} of {items.length}.
            </p>
          ) : null}
        </>
      )}
    </GlassCard>
  )
}