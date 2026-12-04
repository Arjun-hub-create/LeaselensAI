import type { LedgerEntry } from './ledgerApi'

const SOON_DAYS = 60 // the same window the dashboard uses for "expiring soon"

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  })
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

/** For display only. The server does the arithmetic on exact decimals. */
export function formatMoney(amount: string, currency: string): string {
  const value = Number(amount)
  if (!Number.isFinite(value)) return `${currency} ${amount}`
  try {
    return new Intl.NumberFormat('en-IN', { style: 'currency', currency }).format(value)
  } catch {
    return `${currency} ${amount}`
  }
}

export function balanceNote(balanceOwed: string): string {
  const value = Number(balanceOwed)
  if (value > 0) return 'Amount owed'
  if (value < 0) return 'In credit'
  return 'Settled'
}

export function entryLabel(entry: LedgerEntry): string {
  if (entry.entry_type === 'adjustment') {
    return entry.direction === 'decrease' ? 'Adjustment (decrease)' : 'Adjustment (increase)'
  }
  return entry.entry_type === 'charge' ? 'Charge' : 'Payment'
}

/** Does this entry raise the balance owed? Charges and increasing adjustments do. */
export function raisesBalance(entry: LedgerEntry): boolean {
  return (
    entry.entry_type === 'charge' ||
    (entry.entry_type === 'adjustment' && entry.direction === 'increase')
  )
}

export type EndTone = 'ended' | 'soon' | 'ok'

export function endStatus(days: number): { label: string; tone: EndTone } {
  const unit = (count: number) => (count === 1 ? 'day' : 'days')
  if (days < 0) return { label: `Ended ${-days} ${unit(-days)} ago`, tone: 'ended' }
  if (days === 0) return { label: 'Ends today', tone: 'soon' }
  return { label: `Ends in ${days} ${unit(days)}`, tone: days <= SOON_DAYS ? 'soon' : 'ok' }
}