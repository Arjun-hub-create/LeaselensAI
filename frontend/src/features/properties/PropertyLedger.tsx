import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, Plus, ReceiptText } from 'lucide-react'
import { useState } from 'react'

import { GlassCard } from '@/components/GlassCard'
import { EmptyState, ErrorState, Skeleton } from '@/components/states'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { AddLedgerEntry } from './AddLedgerEntry'
import { OverdueNotice } from './OverdueNotice'
import { balanceNote, entryLabel, formatDateTime, formatMoney, raisesBalance } from './detailText'
import { fetchBalance, fetchLedger } from './ledgerApi'

const PAGE_SIZE = 25

export function BalanceCards({ propertyId }: { propertyId: string }) {
  const query = useQuery({
    queryKey: ['ledger', propertyId, 'balance'],
    queryFn: () => fetchBalance(propertyId),
    retry: false,
  })

  if (query.isPending) {
    return <Skeleton className="h-28 w-full" />
  }
  if (query.isError) {
    return (
      <ErrorState
        title="Could not load the balance"
        description="Something went wrong while loading. You can try again."
        onRetry={() => query.refetch()}
      />
    )
  }
  if (query.data.balances.length === 0) {
    return <p className="text-sm text-muted-foreground">No ledger entries yet, so there is no balance.</p>
  }

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {query.data.balances.map((b) => {
        const owed = Number(b.balance_owed) > 0
        return (
          <GlassCard key={b.currency_code} className="p-5">
            <p className="text-sm text-muted-foreground">Balance ({b.currency_code})</p>
            <p className={cn('mt-2 text-2xl font-semibold', owed && 'text-[#FFA552]')}>
              {formatMoney(b.balance_owed, b.currency_code)}
            </p>
            <p className="mt-1 text-sm text-muted-foreground">{balanceNote(b.balance_owed)}</p>
            <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <dt>Charges</dt>
              <dd className="text-right">{formatMoney(b.charges, b.currency_code)}</dd>
              <dt>Payments</dt>
              <dd className="text-right">{formatMoney(b.payments, b.currency_code)}</dd>
              <dt>Adjustments up</dt>
              <dd className="text-right">{formatMoney(b.adjustments_increase, b.currency_code)}</dd>
              <dt>Adjustments down</dt>
              <dd className="text-right">{formatMoney(b.adjustments_decrease, b.currency_code)}</dd>
            </dl>
          </GlassCard>
        )
      })}
    </div>
  )
}

export function PropertyLedger({ propertyId, canWrite }: { propertyId: string; canWrite: boolean }) {
  const [offset, setOffset] = useState(0)
  const [adding, setAdding] = useState(false)
  const query = useQuery({
    queryKey: ['ledger', propertyId, 'entries', offset],
    queryFn: () => fetchLedger(propertyId, { limit: PAGE_SIZE, offset }),
    placeholderData: keepPreviousData,
    retry: false,
  })
  const data = query.data

  let entries
  if (query.isError && !data) {
    entries = (
      <ErrorState
        title="Could not load the ledger"
        description="Something went wrong while loading. You can try again."
        onRetry={() => query.refetch()}
      />
    )
  } else if (!data) {
    entries = (
      <div className="space-y-3 p-4" role="status" aria-label="Loading ledger">
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-12 w-full" />
      </div>
    )
  } else if (data.total === 0) {
    entries = (
      <EmptyState
        icon={ReceiptText}
        title="No ledger entries"
        description="Charges, payments and adjustments for this property will appear here."
      />
    )
  } else {
    const from = data.offset + 1
    const to = data.offset + data.items.length
    entries = (
      <>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-sm">
            <caption className="sr-only">Ledger entries, newest first</caption>
            <thead>
              <tr className="border-b border-border text-xs uppercase tracking-wide text-muted-foreground">
                <th scope="col" className="px-4 py-3 text-left font-medium">Posted</th>
                <th scope="col" className="px-4 py-3 text-left font-medium">Entry</th>
                <th scope="col" className="px-4 py-3 text-left font-medium">Details</th>
                <th scope="col" className="px-4 py-3 text-right font-medium">Amount</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((entry) => (
                <tr key={entry.id} className="border-b border-border/60 align-top last:border-0">
                  <td className="whitespace-nowrap px-4 py-3 text-muted-foreground">
                    {formatDateTime(entry.posted_at)}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3">{entryLabel(entry)}</td>
                  <td className="px-4 py-3">
                    <p className="break-words">{entry.description ?? '—'}</p>
                    {entry.reference ? (
                      <p className="break-words text-xs text-muted-foreground">{entry.reference}</p>
                    ) : null}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-right font-medium">
                    {raisesBalance(entry) ? '+ ' : '− '}
                    {formatMoney(entry.amount, entry.currency_code)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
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
    <div className="space-y-4">
                  <BalanceCards propertyId={propertyId} />
      <OverdueNotice propertyId={propertyId} />
      {canWrite ? (
        adding ? (
          <AddLedgerEntry
            propertyId={propertyId}
            defaultCurrency={data?.items[0]?.currency_code ?? 'INR'}
            onDone={() => {
              setAdding(false)
              setOffset(0)
            }}
            onCancel={() => setAdding(false)}
          />
        ) : (
          <div>
            <Button onClick={() => setAdding(true)}>
              <Plus className="size-4" />
              Add entry
            </Button>
          </div>
        )
      ) : null}
      <GlassCard>
        <div className="border-b border-border p-4">
          <h3 className="text-lg font-semibold">Entries</h3>
          <p className="text-sm text-muted-foreground">
            The ledger is append-only: a mistake is corrected with an adjustment, never by editing an entry.
            The balance is worked out by the server from exact decimals.
          </p>
        </div>
        {entries}
      </GlassCard>
    </div>
  )
}