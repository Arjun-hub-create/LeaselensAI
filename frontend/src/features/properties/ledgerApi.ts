import { api } from '@/lib/api'

export type EntryType = 'charge' | 'payment' | 'adjustment'
export type Direction = 'increase' | 'decrease'

export type LedgerEntry = {
  id: string
  property_id: string
  entry_type: EntryType
  direction: Direction | null
  amount: string // a string such as "42000.00", so no precision is lost
  currency_code: string
  due_date: string | null
  posted_at: string
  reference: string | null
  description: string | null
  is_demo: boolean
}

export type LedgerPageData = {
  items: LedgerEntry[]
  total: number
  limit: number
  offset: number
}

export type Balance = {
  currency_code: string
  charges: string
  payments: string
  adjustments_increase: string
  adjustments_decrease: string
  balance_owed: string // negative means the tenant is in credit
}

export type BalanceData = {
  property_id: string
  balances: Balance[]
}

export function fetchLedger(
  propertyId: string,
  params: { limit: number; offset: number },
): Promise<LedgerPageData> {
  const search = new URLSearchParams({
    limit: String(params.limit),
    offset: String(params.offset),
  })
  return api<LedgerPageData>(`/properties/${propertyId}/ledger?${search.toString()}`)
}

export function fetchBalance(propertyId: string): Promise<BalanceData> {
  return api<BalanceData>(`/properties/${propertyId}/ledger/balance`)
}


export type LedgerEntryInput = {
  entry_type: EntryType
  direction?: Direction // only for an adjustment
  amount: string // kept as text, so no precision is lost
  currency_code: string
  due_date?: string // YYYY-MM-DD
  reference?: string
  description?: string
}

export function addLedgerEntry(propertyId: string, input: LedgerEntryInput): Promise<LedgerEntry> {
  return api<LedgerEntry>(`/properties/${propertyId}/ledger`, { method: 'POST', body: input })
}


export type OverdueCharge = {
  charge_id: string
  due_date: string
  original_amount: string
  unsettled_amount: string
  days_overdue: number
}

export type CurrencyOverdue = {
  currency_code: string
  overdue_amount: string
  not_yet_due_amount: string
  max_days_overdue: number
  oldest_due_date: string | null
  overdue_charges: OverdueCharge[]
}

export type OverdueData = {
  property_id: string
  as_of: string
  rule: string
  currencies: CurrencyOverdue[]
}

export function fetchOverdue(propertyId: string): Promise<OverdueData> {
  return api<OverdueData>(`/properties/${propertyId}/ledger/overdue`)
}