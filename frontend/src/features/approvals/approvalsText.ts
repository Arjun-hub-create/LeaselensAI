import type { ApprovalStatus } from './approvalsApi'

export const APPROVAL_STATUS_TEXT: Record<ApprovalStatus, string> = {
  pending: 'Waiting for a decision',
  approved: 'Approved',
  rejected: 'Rejected',
  expired: 'Expired',
  cancelled: 'Cancelled',
}

export const APPROVAL_STATUS_CLASS: Record<ApprovalStatus, string> = {
  pending: 'bg-[#0866F8]/20 text-[#7FA8FF]',
  approved: 'bg-[#0DBD9E]/15 text-[#3FE0C2]',
  rejected: 'bg-[#FF8A8A]/15 text-[#FF8A8A]',
  expired: 'bg-secondary text-muted-foreground',
  cancelled: 'bg-secondary text-muted-foreground',
}

export type DraftCharge = {
  due_date: string
  unsettled_amount: string
  days_overdue: number
}

export type DraftCurrency = {
  currency_code: string
  overdue_amount: string
  oldest_due_date: string
  max_days_overdue: number
  charges: DraftCharge[]
}

export type ReminderDraft = {
  subject: string
  body: string
  propertyId: string
  propertyName: string
  asOf: string
  currencies: DraftCurrency[]
  ledgerEntryCount: number
  documentIds: string[]
  generatedBy: string
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** A reminder draft read from a stored payload, or null if anything in it is missing or the wrong type. */
export function readReminderDraft(payload: Record<string, unknown>): ReminderDraft | null {
  const {
    subject,
    body,
    property_id: propertyId,
    property_name: propertyName,
    as_of: asOf,
    overdue,
    source_ledger_entry_ids: ledgerIds,
    source_document_ids: documentIds,
    generated_by: generatedBy,
  } = payload

  if (
    typeof subject !== 'string' ||
    typeof body !== 'string' ||
    typeof propertyId !== 'string' ||
    typeof propertyName !== 'string' ||
    typeof asOf !== 'string' ||
    typeof generatedBy !== 'string' ||
    !Array.isArray(overdue) ||
    !Array.isArray(ledgerIds) ||
    !Array.isArray(documentIds)
  ) {
    return null
  }

  const currencies: DraftCurrency[] = []
  for (const item of overdue) {
    if (
      !isRecord(item) ||
      typeof item.currency_code !== 'string' ||
      typeof item.overdue_amount !== 'string' ||
      typeof item.oldest_due_date !== 'string' ||
      typeof item.max_days_overdue !== 'number' ||
      !Array.isArray(item.charges)
    ) {
      return null
    }
    const charges: DraftCharge[] = []
    for (const charge of item.charges) {
      if (
        !isRecord(charge) ||
        typeof charge.due_date !== 'string' ||
        typeof charge.unsettled_amount !== 'string' ||
        typeof charge.days_overdue !== 'number'
      ) {
        return null
      }
      charges.push({
        due_date: charge.due_date,
        unsettled_amount: charge.unsettled_amount,
        days_overdue: charge.days_overdue,
      })
    }
    currencies.push({
      currency_code: item.currency_code,
      overdue_amount: item.overdue_amount,
      oldest_due_date: item.oldest_due_date,
      max_days_overdue: item.max_days_overdue,
      charges,
    })
  }

  return {
    subject,
    body,
    propertyId,
    propertyName,
    asOf,
    currencies,
    ledgerEntryCount: ledgerIds.length,
    documentIds: documentIds.filter((value): value is string => typeof value === 'string'),
    generatedBy,
  }
}

export function authorText(generatedBy: string): string {
  if (generatedBy === 'workflow') return 'Written from a fixed template by plain code, not by the AI model.'
  if (generatedBy === 'agent') return 'Drafted by the AI agent. Please read it carefully.'
  return 'Source of this draft unknown.'
}