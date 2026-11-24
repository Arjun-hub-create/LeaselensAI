import { useQuery } from '@tanstack/react-query'
import { CircleCheck, FlaskConical, Info, TriangleAlert } from 'lucide-react'
import { useState } from 'react'

import { GlassCard } from '@/components/GlassCard'
import { PageHeader } from '@/components/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/states'
import { cn } from '@/lib/utils'

import { fetchEvaluationRun, fetchEvaluationRuns } from './evaluationApi'
import type { CaseResult, EvaluationRun } from './evaluationApi'
import { buildMetrics, failureText, tagText, verdictText } from './evaluationText'

const RUN_LIMIT = 20

function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function runLabel(run: EvaluationRun): string {
  const partial = run.status === 'partial' ? ' · partial' : ''
  return `${formatWhen(run.started_at)} · ${run.model_name} · dataset ${run.dataset_version}${partial}`
}

function CaseRow({ result }: { result: CaseResult }) {
  const differences = result.fields.filter(
    (field) => field.verdict !== 'correct' && field.verdict !== 'correctly_blank',
  )
  return (
    <tr className="border-b border-border/60 align-top last:border-0">
      <td className="px-4 py-3">
        <p className="font-medium">{result.case_key}</p>
        <p className="text-xs text-muted-foreground">{tagText(result.tags)}</p>
      </td>
      <td className="px-4 py-3">
        {result.passed ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#0DBD9E]/15 px-3 py-1 text-xs font-medium text-[#3FE0C2]">
            <CircleCheck className="size-3.5" />
            Matched
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#F97D0B]/15 px-3 py-1 text-xs font-medium text-[#FFA552]">
            <TriangleAlert className="size-3.5" />
            Needs attention
          </span>
        )}
        {!result.passed ? (
          <div className="mt-2 space-y-1 text-sm">
            <p>{failureText(result.failure_reason)}</p>
            {!result.type_ok ? (
              <p className="text-muted-foreground">
                Type: expected {result.expected_type}, got {result.actual_type ?? 'nothing'}.
              </p>
            ) : null}
            {!result.outcome_ok && result.actual_outcome !== null ? (
              <p className="text-muted-foreground">
                Outcome: expected {result.expected_outcome}, got {result.actual_outcome}.
              </p>
            ) : null}
            {differences.map((field) => (
              <p key={field.key} className="text-muted-foreground">
                {field.key}: {verdictText(field.verdict)}. Expected {field.expected ?? 'nothing'}, got{' '}
                {field.actual ?? 'nothing'}.
              </p>
            ))}
          </div>
        ) : null}
      </td>
      <td className="whitespace-nowrap px-4 py-3 text-muted-foreground">
        {result.model_calls === 0 ? 'no model call' : `${result.seconds.toFixed(1)} s`}
      </td>
    </tr>
  )
}

export function EvaluationPage() {
  const [chosenId, setChosenId] = useState<string | null>(null)

  const runsQuery = useQuery({
    queryKey: ['evaluations', 'runs'],
    queryFn: () => fetchEvaluationRuns(RUN_LIMIT),
    retry: false,
  })
  const runs = runsQuery.data?.items ?? []
  const runId =
    chosenId !== null && runs.some((run) => run.id === chosenId) ? chosenId : (runs[0]?.id ?? null)

  const detailQuery = useQuery({
    queryKey: ['evaluations', 'run', runId],
    queryFn: () => fetchEvaluationRun(runId ?? ''),
    enabled: runId !== null,
    retry: false,
  })

  const header = (
    <PageHeader
      title="Evaluation"
      description="Measured quality results on a named test dataset. Nothing here is a general accuracy claim."
    />
  )

  if (runsQuery.isPending) {
    return (
      <div className="space-y-6">
        {header}
        <div className="space-y-3" role="status" aria-label="Loading evaluation runs">
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      </div>
    )
  }

  if (runsQuery.isError) {
    return (
      <div className="space-y-6">
        {header}
        <GlassCard>
          <ErrorState
            title="Could not load evaluation runs"
            description="Something went wrong while loading. You can try again."
            onRetry={() => runsQuery.refetch()}
          />
        </GlassCard>
      </div>
    )
  }

  if (runs.length === 0) {
    return (
      <div className="space-y-6">
        {header}
        <GlassCard>
          <EmptyState
            icon={FlaskConical}
            title="No evaluation runs yet"
            description="Run the evaluation on your computer with: python -m app.cli.run_evaluation --save. Or save an existing report with: python -m app.cli.import_evaluation."
          />
        </GlassCard>
      </div>
    )
  }

  const detail = detailQuery.data
  const run = detail?.run ?? runs.find((item) => item.id === runId)

  return (
    <div className="space-y-6">
      {header}

      <GlassCard className="p-4">
        <label htmlFor="evaluation-run" className="text-sm font-medium">
          Run
        </label>
        <select
          id="evaluation-run"
          value={runId ?? ''}
          onChange={(event) => setChosenId(event.target.value)}
          className="mt-2 h-10 w-full rounded-xl border border-border bg-secondary px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {runs.map((item) => (
            <option key={item.id} value={item.id}>
              {runLabel(item)}
            </option>
          ))}
        </select>
      </GlassCard>

      {run ? (
        <div className="flex items-start gap-2 rounded-xl border border-border bg-secondary/40 p-4 text-sm">
          <Info className="mt-0.5 size-4 shrink-0 text-[#5385F7]" />
          <p>
            Measured on the named fictional dataset ({run.summary.cases} documents, version{' '}
            {run.dataset_version}). These numbers describe this test set only, not accuracy in general.
            With a sample this small, one different result moves a count a lot.
          </p>
        </div>
      ) : null}

      {run?.status === 'partial' ? (
        <div role="alert" className="flex items-start gap-2 rounded-xl bg-[#F97D0B]/10 p-4 text-sm text-[#FFA552]">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" />
          <p>
            Some documents could not be run in this run, so its counts are incomplete. See the table
            below.
          </p>
        </div>
      ) : null}

      {run ? (
        <>
          <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {buildMetrics(run.summary).map((metric) => (
              <li key={metric.label}>
                <GlassCard className="h-full p-5">
                  <p className="text-sm text-muted-foreground">{metric.label}</p>
                  <p className={cn('mt-2 text-2xl font-semibold', metric.bad && 'text-[#FF8A8A]')}>
                    {metric.value}
                  </p>
                  {metric.detail ? (
                    <p className="mt-1 text-sm text-muted-foreground">{metric.detail}</p>
                  ) : null}
                  <p className="mt-3 text-xs text-muted-foreground">{metric.definition}</p>
                </GlassCard>
              </li>
            ))}
          </ul>

          <GlassCard className="p-5">
            <h2 className="text-lg font-semibold">About this run</h2>
            <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <dt className="text-muted-foreground">Model</dt>
                <dd className="font-medium">{run.model_name}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Prompt version</dt>
                <dd className="font-medium">{run.prompt_version}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Dataset</dt>
                <dd className="font-medium">{run.dataset_version}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Model thinking</dt>
                <dd className="font-medium">{run.think ? 'On' : 'Off'}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Reading window</dt>
                <dd className="font-medium">{run.num_ctx} tokens</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Started</dt>
                <dd className="font-medium">{formatWhen(run.started_at)}</dd>
              </div>
            </dl>
          </GlassCard>
        </>
      ) : null}

      <GlassCard>
        <div className="border-b border-border p-4">
          <h2 className="text-lg font-semibold">Each document</h2>
          <p className="text-sm text-muted-foreground">
            Every test document, whether it matched the written answer, and where it did not.
          </p>
        </div>
        {detailQuery.isPending ? (
          <div className="space-y-3 p-4" role="status" aria-label="Loading results">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-12 w-full" />
            ))}
          </div>
        ) : detailQuery.isError ? (
          <ErrorState
            title="Could not load this run"
            description="Something went wrong while loading. You can try again."
            onRetry={() => detailQuery.refetch()}
          />
        ) : detail ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <caption className="sr-only">Results for each test document</caption>
              <thead>
                <tr className="border-b border-border text-xs uppercase tracking-wide text-muted-foreground">
                  <th scope="col" className="px-4 py-3 text-left font-medium">Document</th>
                  <th scope="col" className="px-4 py-3 text-left font-medium">Result</th>
                  <th scope="col" className="px-4 py-3 text-left font-medium">Time</th>
                </tr>
              </thead>
              <tbody>
                {detail.results.map((result) => (
                  <CaseRow key={result.case_key} result={result} />
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </GlassCard>

      <GlassCard className="p-5">
        <h2 className="text-lg font-semibold">Not measured yet</h2>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          <li>Retrieval recall, citation validity and abstention accuracy: they need document search (Phase 4).</li>
          <li>Workflow and agent task success: they need workflows and the agent (Phases 5 and 6).</li>
          <li>Typical and slow-case timings across repeated runs: each run so far is a single pass.</li>
        </ul>
      </GlassCard>
    </div>
  )
}