import { api } from '@/lib/api'

export type AuditOutcome = 'ok' | 'denied' | 'failed'

export type AuditEvent = {
  id: string
  created_at: string
  actor_name: string | null
  actor_role: string | null
  action: string
  resource_type: string | null
  resource_id: string | null
  outcome: AuditOutcome
  status_code: number | null
  details: Record<string, unknown>
}

export type AuditList = {
  items: AuditEvent[]
  total: number
  limit: number
  offset: number
}

export type AuditQuery = {
  outcome: 'all' | AuditOutcome
  action: string
  limit: number
  offset: number
}

export function fetchAuditLogs(params: AuditQuery): Promise<AuditList> {
  const search = new URLSearchParams({
    outcome: params.outcome,
    limit: String(params.limit),
    offset: String(params.offset),
  })
  if (params.action !== '') search.set('action', params.action)
  return api<AuditList>(`/audit-logs?${search.toString()}`)
}
