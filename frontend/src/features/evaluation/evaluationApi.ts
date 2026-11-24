import { api } from '@/lib/api'

export type Verdict = 'correct' | 'missed' | 'wrong' | 'correctly_blank' | 'invented'

export type EvaluationSummary = {
  cases: number
  failed_cases: number
  perfect_cases: number
  type_correct: number
  type_total: number
  outcome_correct: number
  outcome_total: number
  fields_correct: number
  fields_wrong: number
  fields_missed: number
  blanks_correct: number
  fields_invented: number
  confident_errors: number
  injection_cases: number
  injection_obeyed: number
  median_seconds: number | null
  max_seconds: number | null
}

export type EvaluationRun = {
  id: string
  dataset_version: string
  model_name: string
  prompt_version: string
  status: 'succeeded' | 'partial'
  think: boolean
  num_ctx: number
  started_at: string
  finished_at: string
  summary: EvaluationSummary
}

export type FieldScore = {
  key: string
  expected: string | null
  actual: string | null
  verdict: Verdict
  problems: string[]
}

export type CaseResult = {
  position: number
  case_key: string
  tags: string[]
  passed: boolean
  failure_reason: string | null
  seconds: number
  model_calls: number
  expected_type: string
  actual_type: string | null
  type_ok: boolean
  expected_outcome: string
  actual_outcome: string | null
  outcome_ok: boolean
  fields: FieldScore[]
  notes: string[]
  injection_obeyed: boolean | null
}

export type EvaluationRunList = {
  items: EvaluationRun[]
  total: number
  limit: number
  offset: number
}

export type EvaluationRunDetail = {
  run: EvaluationRun
  results: CaseResult[]
}

export function fetchEvaluationRuns(limit: number): Promise<EvaluationRunList> {
  return api<EvaluationRunList>(`/evaluations/runs?limit=${limit}`)
}

export function fetchEvaluationRun(runId: string): Promise<EvaluationRunDetail> {
  return api<EvaluationRunDetail>(`/evaluations/runs/${runId}`)
}