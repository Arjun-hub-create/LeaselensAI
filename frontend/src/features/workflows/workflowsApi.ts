import { api } from '@/lib/api'

export type RunStatus = 'running' | 'succeeded' | 'failed'
export type StepStatus = 'succeeded' | 'failed' | 'skipped'

export type WorkflowInfo = {
  code: string
  name: string
  version: number
  description: string
  enabled: boolean
}

export type RunSummary = {
  id: string
  workflow_code: string
  workflow_name: string
  workflow_version: number
  status: RunStatus
  property_id: string | null
  triggered_by_name: string | null
  started_at: string
  finished_at: string | null
  duration_ms: number | null
  error_code: string | null
  error_summary: string | null
  input_summary: Record<string, unknown>
}

export type RunStep = {
  step_key: string
  step_name: string
  step_order: number
  status: StepStatus
  input_summary: Record<string, unknown>
  output_summary: Record<string, unknown>
  error_code: string | null
  error_summary: string | null
  started_at: string
  finished_at: string
  duration_ms: number
}

export type RunDetail = RunSummary & {
  output_summary: Record<string, unknown>
  steps: RunStep[]
}

export type RunList = {
  items: RunSummary[]
  total: number
  limit: number
  offset: number
}

export type StartParams = {
  within_days?: number
  property_id?: string
}

export function fetchWorkflows(): Promise<WorkflowInfo[]> {
  return api<WorkflowInfo[]>('/workflows')
}

export function fetchRuns(params: { limit: number; offset: number }): Promise<RunList> {
  const search = new URLSearchParams({
    limit: String(params.limit),
    offset: String(params.offset),
  })
  return api<RunList>(`/workflow-runs?${search.toString()}`)
}

export function fetchRun(runId: string): Promise<RunDetail> {
  return api<RunDetail>(`/workflow-runs/${runId}`)
}

export function startRun(code: string, params: StartParams): Promise<RunDetail> {
  return api<RunDetail>(`/workflows/${encodeURIComponent(code)}/runs`, {
    method: 'POST',
    body: { params },
  })
}