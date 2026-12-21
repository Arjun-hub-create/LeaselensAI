import { api } from '@/lib/api'

export type ApprovalStatus = 'pending' | 'approved' | 'rejected' | 'expired' | 'cancelled'

export type ApprovalItem = {
  id: string
  action_type: string
  target_type: string
  target_id: string
  status: ApprovalStatus
  requested_by_name: string | null
  decision_by_name: string | null
  decision_note: string | null
  decision_at: string | null
  created_at: string
  workflow_run_id: string | null
  payload: Record<string, unknown>
}

export type ApprovalList = {
  items: ApprovalItem[]
  total: number
  limit: number
  offset: number
}

export type DecisionInput = {
  decision: 'approve' | 'reject'
  note?: string
}

export function fetchApprovals(params: {
  status: 'pending' | 'all'
  limit: number
  offset: number
}): Promise<ApprovalList> {
  const search = new URLSearchParams({
    status: params.status,
    limit: String(params.limit),
    offset: String(params.offset),
  })
  return api<ApprovalList>(`/approvals?${search.toString()}`)
}

export function decideApproval(approvalId: string, input: DecisionInput): Promise<ApprovalItem> {
  return api<ApprovalItem>(`/approvals/${approvalId}/decision`, { method: 'POST', body: input })
}