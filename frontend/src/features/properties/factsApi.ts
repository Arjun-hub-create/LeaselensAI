import { api } from '@/lib/api'

type Approval = {
  source_document_id: string
  days_remaining: number // negative means it has already ended
  approved_at: string
  approved_by_name: string | null
}

export type LeaseFact = Approval & {
  id: string
  lease_reference: string
  start_date: string
  end_date: string
  notice_period_days: number | null
  rent_amount: string // a string such as "42000.00", so no precision is lost
  currency_code: string
}

export type InsuranceFact = Approval & {
  id: string
  policy_number: string
  provider_name: string
  coverage_start_date: string
  coverage_end_date: string
  coverage_summary: string | null
}

export type ComplianceFact = Approval & {
  id: string
  record_type: string
  reference_number: string
  issued_at: string
  expires_at: string
}

export type PropertyFacts = {
  as_of: string
  leases: LeaseFact[]
  insurance_policies: InsuranceFact[]
  compliance_records: ComplianceFact[]
}

export function fetchFacts(propertyId: string): Promise<PropertyFacts> {
  return api<PropertyFacts>(`/properties/${propertyId}/facts`)
}