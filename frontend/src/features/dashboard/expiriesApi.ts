import { api } from '@/lib/api'

export const EXPIRY_WINDOW_DAYS = 60

export type ExpiryItem = {
  kind: 'lease' | 'insurance_policy' | 'compliance_certificate'
  record_id: string
  document_id: string
  property_id: string | null
  property_name: string | null
  title: string
  reference: string
  expires_on: string // YYYY-MM-DD
  days_remaining: number
}

export type ExpiryList = {
  as_of: string
  within_days: number
  items: ExpiryItem[]
}

export function fetchExpiries(withinDays: number): Promise<ExpiryList> {
  return api<ExpiryList>(`/expiries?within_days=${withinDays}`)
}