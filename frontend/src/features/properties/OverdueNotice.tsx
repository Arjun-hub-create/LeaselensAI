import { useQuery } from '@tanstack/react-query'
import { CircleCheck, TriangleAlert } from 'lucide-react'

import { GlassCard } from '@/components/GlassCard'
import { ErrorState, Skeleton } from '@/components/states'

import { formatDate, formatMoney } from './detailText'
import { fetchOverdue } from './ledgerApi'

const SHOWN = 5

export function OverdueNotice({ propertyId }: { propertyId: string }) {
  const query = useQuery({
    queryKey: ['ledger', propertyId, 'overdue'],
    queryFn: () => fetchOverdue(propertyId),
    retry: false,
  })

  if (query.isPending) {
    return <Skeleton className="h-20 w-full" />
  }
  if (query.isError) {
    return (
      <GlassCard>
        <ErrorState
          title="Could not work out what is overdue"
          description="Something went wrong while loading. You can try again."
          onRetry={() => query.refetch()}
        />
      </GlassCard>
    )
  }

  const { currencies, rule, as_of: asOf } = query.data
  const overdue = currencies.filter((item) => item.overdue_charges.length > 0)

  return (
    <GlassCard className="p-5">
      <h3 className="text-lg font-semibold">Overdue</h3>

      {overdue.length === 0 ? (
        <p className="mt-3 flex items-center gap-2 text-sm">
          <CircleCheck className="size-5 text-[#0DBD9E]" aria-hidden="true" />
          Nothing is overdue as of {formatDate(asOf)}.
        </p>
      ) : (
        <div className="mt-3 space-y-4">
          {overdue.map((item) => (
            <div key={item.currency_code} className="rounded-xl bg-[#F97D0B]/10 p-4">
              <p className="flex items-center gap-2 font-medium text-[#FFA552]">
                <TriangleAlert className="size-5" aria-hidden="true" />
                {formatMoney(item.overdue_amount, item.currency_code)} overdue ({item.currency_code})
              </p>
              <p className="mt-1 text-sm text-muted-foreground">
                Oldest unpaid due date {item.oldest_due_date ? formatDate(item.oldest_due_date) : ''},{' '}
                up to {item.max_days_overdue} {item.max_days_overdue === 1 ? 'day' : 'days'} overdue.
              </p>
              <ul className="mt-3 space-y-1 text-sm">
                {item.overdue_charges.slice(0, SHOWN).map((charge) => (
                  <li key={charge.charge_id}>
                    Due {formatDate(charge.due_date)}:{' '}
                    {formatMoney(charge.unsettled_amount, item.currency_code)} unpaid
                    {charge.unsettled_amount !== charge.original_amount
                      ? ` of ${formatMoney(charge.original_amount, item.currency_code)}`
                      : ''}
                    , {charge.days_overdue} {charge.days_overdue === 1 ? 'day' : 'days'} overdue
                  </li>
                ))}
              </ul>
              {item.overdue_charges.length > SHOWN ? (
                <p className="mt-2 text-xs text-muted-foreground">
                  and {item.overdue_charges.length - SHOWN} more
                </p>
              ) : null}
            </div>
          ))}
        </div>
      )}

      <details className="mt-4 text-sm">
        <summary className="cursor-pointer font-medium">How overdue is worked out</summary>
        <p className="mt-2 text-muted-foreground">{rule}</p>
        <p className="mt-1 text-xs text-muted-foreground">
          Worked out by the server from exact decimals, as of {formatDate(asOf)}.
        </p>
      </details>
    </GlassCard>
  )
}