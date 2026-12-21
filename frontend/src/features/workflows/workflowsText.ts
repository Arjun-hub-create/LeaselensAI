import type { EndTone } from '@/features/properties/detailText'

import type { RunStatus, StartParams, StepStatus } from './workflowsApi'

export const WINDOW_CHOICES = [30, 60, 90, 180, 365] as const

export const TONE_CLASS: Record<EndTone, string> = {
  ended: 'bg-[#FF8A8A]/15 text-[#FF8A8A]',
  soon: 'bg-[#F97D0B]/20 text-[#FFA552]',
  ok: 'bg-[#0DBD9E]/15 text-[#3FE0C2]',
}

export const STATUS_TEXT: Record<RunStatus | StepStatus, string> = {
  running: 'Running',
  succeeded: 'Succeeded',
  failed: 'Failed',
  skipped: 'Skipped',
}

export function formatDuration(milliseconds: number | null): string {
  if (milliseconds === null) return '—'
  if (milliseconds < 1000) return `${milliseconds} ms`
  return `${(milliseconds / 1000).toFixed(1)} s`
}

export function humanise(key: string): string {
  const text = key.replace(/_/g, ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** Label and value pairs for a step's recorded counts. Empty values are left out. */
export function summaryPairs(summary: Record<string, unknown>): [string, string][] {
  const pairs: [string, string][] = []
  for (const [key, value] of Object.entries(summary)) {
    if (value === null || value === undefined) continue
    let text: string
    if (typeof value === 'boolean') text = value ? 'yes' : 'no'
    else if (typeof value === 'string' || typeof value === 'number') text = String(value)
    else text = JSON.stringify(value)
    pairs.push([humanise(key), text])
  }
  return pairs
}

export type ExpiryItem = {
  kind: string
  record_id: string
  document_id: string
  title: string
  reference: string
  expires_on: string
  days_remaining: number
}

export type ExpiryGroup = {
  property_id: string | null
  property_name: string | null
  count: number
  soonest_expires_on: string
  items: ExpiryItem[]
}

export type ExpiryResult = {
  as_of: string
  within_days: number
  total: number
  by_kind: Record<string, number>
  truncated: boolean
  properties: ExpiryGroup[]
}

/** The expiry review's result, or null if the output does not look like one. */
export function readExpiryResult(output: Record<string, unknown>): ExpiryResult | null {
  if (
    typeof output.as_of !== 'string' ||
    typeof output.within_days !== 'number' ||
    typeof output.total !== 'number' ||
    typeof output.truncated !== 'boolean' ||
    typeof output.by_kind !== 'object' ||
    output.by_kind === null ||
    !Array.isArray(output.properties)
  ) {
    return null
  }
  return output as unknown as ExpiryResult
}

export const KIND_TEXT: Record<string, string> = {
  lease: 'Leases',
  insurance_policy: 'Insurance policies',
  compliance_certificate: 'Compliance certificates',
}

/** The settings to send for a workflow. Each one accepts different settings. */
export function paramsFor(code: string, withinDays: number, propertyId: string): StartParams {
  const property = propertyId !== '' ? { property_id: propertyId } : {}
  return code === 'expiry_review' ? { within_days: withinDays, ...property } : property
}

export type ReminderDraftSummary = {
  approval_id: string
  property_id: string
  property_name: string
  currencies: { currency_code: string; overdue_amount: string }[]
}

export type ReminderSkipped = {
  property_id: string
  property_name: string
  reason: string
}

export type ReminderResult = {
  as_of: string
  properties_checked: number
  properties_overdue: number
  drafts_created: number
  already_pending: number
  truncated: boolean
  drafts: ReminderDraftSummary[]
  skipped: ReminderSkipped[]
}

/** The reminder workflow's result, or null if the output does not look like one. */
export function readReminderResult(output: Record<string, unknown>): ReminderResult | null {
  if (
    typeof output.as_of !== 'string' ||
    typeof output.properties_checked !== 'number' ||
    typeof output.drafts_created !== 'number' ||
    typeof output.already_pending !== 'number' ||
    typeof output.truncated !== 'boolean' ||
    !Array.isArray(output.drafts) ||
    !Array.isArray(output.skipped)
  ) {
    return null
  }
  const wellFormed = output.drafts.every(
    (draft) =>
      typeof draft === 'object' &&
      draft !== null &&
      typeof (draft as Record<string, unknown>).property_name === 'string' &&
      Array.isArray((draft as Record<string, unknown>).currencies),
  )
  return wellFormed ? (output as unknown as ReminderResult) : null
}