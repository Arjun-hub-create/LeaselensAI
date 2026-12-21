import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleCheck, CircleMinus, CircleX, GitBranch, Info, LoaderCircle, Play } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { GlassCard } from '@/components/GlassCard'
import { PageHeader } from '@/components/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/states'
import { Button } from '@/components/ui/button'
import { useMe } from '@/features/auth/auth'
import { errorMessage } from '@/features/documents/reviewText'
import { endStatus, formatDate, formatDateTime, formatMoney } from '@/features/properties/detailText'
import { fetchProperties } from '@/features/properties/propertiesApi'
import { cn } from '@/lib/utils'

import { fetchRun, fetchRuns, fetchWorkflows, startRun } from './workflowsApi'
import type { RunDetail, RunStatus, StepStatus } from './workflowsApi'
import {
  formatDuration,
  KIND_TEXT,
  paramsFor,
  readExpiryResult,
  readReminderResult,
  STATUS_TEXT,
  summaryPairs,
  TONE_CLASS,
  WINDOW_CHOICES,
} from './workflowsText'
import type { ExpiryResult, ReminderResult } from './workflowsText'

const RUN_LIMIT = 25
const PROPERTY_LIMIT = 100 // the API's largest page

const SELECT_CLASS =
  'h-10 rounded-xl border border-border bg-secondary px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring'

const STATUS_STYLE: Record<RunStatus | StepStatus, { className: string; Icon: typeof CircleCheck }> = {
  succeeded: { className: 'bg-[#0DBD9E]/15 text-[#3FE0C2]', Icon: CircleCheck },
  failed: { className: 'bg-[#FF8A8A]/15 text-[#FF8A8A]', Icon: CircleX },
  running: { className: 'bg-[#0866F8]/20 text-[#7FA8FF]', Icon: LoaderCircle },
  skipped: { className: 'bg-secondary text-muted-foreground', Icon: CircleMinus },
}

function StatusPill({ status }: { status: RunStatus | StepStatus }) {
  const { className, Icon } = STATUS_STYLE[status]
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium',
        className,
      )}
    >
      <Icon className="size-3.5" aria-hidden="true" />
      {STATUS_TEXT[status]}
    </span>
  )
}

function ExpiryResults({ result }: { result: ExpiryResult }) {
  if (result.total === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        Nothing ends within {result.within_days} days of {formatDate(result.as_of)}. Only approved
        records are counted.
      </p>
    )
  }
  const kinds = Object.entries(result.by_kind)
    .filter(([, count]) => count > 0)
    .map(([kind, count]) => `${count} ${(KIND_TEXT[kind] ?? kind).toLowerCase()}`)

  return (
    <div className="space-y-4">
      <p className="text-sm">
        <strong>{result.total}</strong> approved {result.total === 1 ? 'record ends' : 'records end'}{' '}
        within {result.within_days} days of {formatDate(result.as_of)}: {kinds.join(', ')}.
      </p>
      {result.truncated ? (
        <p className="rounded-lg bg-[#F97D0B]/10 p-3 text-sm text-[#FFA552]">
          The list was cut off at 500 records of one kind, so it may be incomplete.
        </p>
      ) : null}
      <ul className="space-y-4">
        {result.properties.map((group) => (
          <li key={group.property_id ?? 'none'} className="rounded-xl border border-border bg-secondary/30 p-4">
            <p className="font-medium">
              {group.property_id ? (
                <Link to={`/properties/${group.property_id}`} className="hover:underline">
                  {group.property_name ?? 'Property'}
                </Link>
              ) : (
                'No property assigned'
              )}{' '}
              <span className="text-sm font-normal text-muted-foreground">
                ({group.count} {group.count === 1 ? 'record' : 'records'})
              </span>
            </p>
            <ul className="mt-3 space-y-2">
              {group.items.map((item) => {
                const status = endStatus(item.days_remaining)
                return (
                  <li
                    key={item.record_id}
                    className="flex flex-wrap items-center justify-between gap-2 text-sm"
                  >
                    <span className="min-w-0 break-words">
                      {item.title} · {item.reference} · ends {formatDate(item.expires_on)}{' '}
                      <Link
                        to={`/documents/${item.document_id}/review`}
                        className="font-medium text-[#5385F7] hover:underline"
                      >
                        Source document
                      </Link>
                    </span>
                    <span
                      className={cn(
                        'shrink-0 rounded-full px-3 py-1 text-xs font-medium',
                        TONE_CLASS[status.tone],
                      )}
                    >
                      {status.label}
                    </span>
                  </li>
                )
              })}
            </ul>
          </li>
        ))}
      </ul>
    </div>
  )
}

function ReminderResults({ result }: { result: ReminderResult }) {
  const propertiesText = (count: number) => (count === 1 ? 'property' : 'properties')
  if (result.drafts.length === 0 && result.skipped.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        Nothing is overdue on the {result.properties_checked} active{' '}
        {propertiesText(result.properties_checked)} checked as of {formatDate(result.as_of)}, so no
        draft was prepared.
      </p>
    )
  }
  return (
    <div className="space-y-4">
      <p className="text-sm">
        <strong>{result.drafts_created}</strong> new {result.drafts_created === 1 ? 'draft was' : 'drafts were'}{' '}
        prepared
        {result.already_pending > 0
          ? `, and ${result.already_pending} ${propertiesText(result.already_pending)} already had a draft waiting`
          : ''}
        . Checked {result.properties_checked} active {propertiesText(result.properties_checked)} as of{' '}
        {formatDate(result.as_of)}.
      </p>
      {result.truncated ? (
        <p className="rounded-lg bg-[#F97D0B]/10 p-3 text-sm text-[#FFA552]">
          Only the first 500 properties were checked, so the list may be incomplete.
        </p>
      ) : null}
      <ul className="space-y-2 text-sm">
        {result.drafts.map((draft) => (
          <li key={draft.approval_id}>
            <Link to={`/properties/${draft.property_id}?tab=ledger`} className="font-medium hover:underline">
              {draft.property_name}
            </Link>
            : {draft.currencies.map((c) => formatMoney(c.overdue_amount, c.currency_code)).join(', ')}{' '}
            overdue, draft waiting for a decision
          </li>
        ))}
        {result.skipped.map((skipped) => (
          <li key={skipped.property_id} className="text-muted-foreground">
            <Link to={`/properties/${skipped.property_id}?tab=ledger`} className="hover:underline">
              {skipped.property_name}
            </Link>
            : already has a draft waiting, so no new one was made
          </li>
        ))}
      </ul>
      <p className="text-sm">
        Nothing was sent.{' '}
        <Link to="/approvals" className="font-medium text-[#5385F7] hover:underline">
          Go to Approvals
        </Link>{' '}
        to read the drafts.
      </p>
    </div>
  )
}

function RunView({ runId }: { runId: string }) {
  const query = useQuery({
    queryKey: ['workflows', 'run', runId],
    queryFn: () => fetchRun(runId),
    retry: false,
  })

  if (query.isPending) {
    return (
      <div className="space-y-3" role="status" aria-label="Loading run">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-40 w-full" />
      </div>
    )
  }
  if (query.isError) {
    return (
      <GlassCard>
        <ErrorState
          title="Could not load this run"
          description="Something went wrong while loading. You can try again."
          onRetry={() => query.refetch()}
        />
      </GlassCard>
    )
  }

  const run: RunDetail = query.data
  const succeeded = run.status === 'succeeded'
  const expiry =
    succeeded && run.workflow_code === 'expiry_review' ? readExpiryResult(run.output_summary) : null
  const reminder =
    succeeded && run.workflow_code === 'reminder_draft' ? readReminderResult(run.output_summary) : null
  const windowDays = run.input_summary.within_days

  return (
    <GlassCard className="space-y-6 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-lg font-semibold">
            {run.workflow_name}{' '}
            <span className="text-sm font-normal text-muted-foreground">(version {run.workflow_version})</span>
          </h3>
          <p className="mt-1 text-sm text-muted-foreground">
            Started {formatDateTime(run.started_at)}
            {run.triggered_by_name ? ` by ${run.triggered_by_name}` : ''} · took{' '}
            {formatDuration(run.duration_ms)}
            {typeof windowDays === 'number' ? ` · window ${windowDays} days` : ''}
          </p>
        </div>
        <StatusPill status={run.status} />
      </div>

      {run.status === 'failed' ? (
        <p role="alert" className="rounded-lg bg-[#FF8A8A]/10 p-3 text-sm text-[#FF8A8A]">
          This run failed{run.error_summary ? `: ${run.error_summary}` : '.'}
          {run.error_code ? ` (code ${run.error_code})` : ''}
        </p>
      ) : null}

      <section aria-label="Steps">
        <h4 className="text-sm font-medium">Steps</h4>
        <ol className="mt-3 space-y-0 border-l border-border pl-5">
          {run.steps.map((step) => {
            const pairs = summaryPairs(step.output_summary)
            return (
              <li key={step.step_key} className="relative pb-5 last:pb-0">
                <span
                  aria-hidden="true"
                  className="absolute -left-[26px] top-1.5 size-2.5 rounded-full bg-border"
                />
                <div className="flex flex-wrap items-center gap-3">
                  <p className="font-medium">
                    {step.step_order}. {step.step_name}
                  </p>
                  <StatusPill status={step.status} />
                  {step.status !== 'skipped' ? (
                    <span className="text-xs text-muted-foreground">
                      {formatDuration(step.duration_ms)}
                    </span>
                  ) : null}
                </div>
                {pairs.length > 0 ? (
                  <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-xs text-muted-foreground">
                    {pairs.map(([label, value]) => (
                      <div key={label} className="flex gap-1">
                        <dt>{label}:</dt>
                        <dd className="text-foreground">{value}</dd>
                      </div>
                    ))}
                  </dl>
                ) : null}
                {step.error_summary ? (
                  <p className="mt-2 text-sm text-[#FF8A8A]">{step.error_summary}</p>
                ) : null}
              </li>
            )
          })}
        </ol>
      </section>

      {succeeded ? (
        <section aria-label="Result">
          <h4 className="text-sm font-medium">Result</h4>
          <div className="mt-3">
            {expiry ? (
              <ExpiryResults result={expiry} />
            ) : reminder ? (
              <ReminderResults result={reminder} />
            ) : (
              <p className="text-sm text-muted-foreground">This run has no readable result.</p>
            )}
          </div>
        </section>
      ) : null}
    </GlassCard>
  )
}

export function WorkflowsPage() {
  const me = useMe()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [withinDays, setWithinDays] = useState<number>(60)
  const [propertyId, setPropertyId] = useState('')
  const [startError, setStartError] = useState<string | null>(null)
  const canRun =
    me.data?.role === 'admin' ||
    me.data?.role === 'property_manager' ||
    me.data?.role === 'reviewer'

  const workflows = useQuery({ queryKey: ['workflows', 'catalogue'], queryFn: fetchWorkflows, retry: false })
  const runs = useQuery({
    queryKey: ['workflows', 'runs'],
    queryFn: () => fetchRuns({ limit: RUN_LIMIT, offset: 0 }),
    retry: false,
  })
  const properties = useQuery({
    queryKey: ['properties', 'picker'],
    queryFn: () => fetchProperties({ q: '', limit: PROPERTY_LIMIT, offset: 0 }),
    retry: false,
  })

  const start = useMutation({
    mutationFn: (code: string) => startRun(code, paramsFor(code, withinDays, propertyId)),
    onSuccess: async (run) => {
      setStartError(null)
      await queryClient.invalidateQueries({ queryKey: ['workflows', 'runs'] })
      await queryClient.invalidateQueries({ queryKey: ['approvals'] })
      setSearchParams({ run: run.id }, { replace: true })
    },
    onError: (error) => setStartError(errorMessage(error)),
  })

  const runItems = runs.data?.items ?? []
  const propertyItems = properties.data?.items ?? []
  const selectedId = searchParams.get('run') ?? runItems[0]?.id ?? null
  const propertyName = (id: string | null) =>
    id === null ? 'All properties' : (propertyItems.find((p) => p.id === id)?.name ?? 'One property')

  return (
    <div className="space-y-6">
      <PageHeader
        title="Workflows"
        description="Fixed, inspectable sequences of steps. Every run records what each step did."
        demo={me.data?.workspace.is_demo ?? false}
      />

      <div className="flex items-start gap-2 rounded-xl border border-border bg-secondary/40 p-4 text-sm">
        <Info className="mt-0.5 size-4 shrink-0 text-[#5385F7]" />
        <p>
          Workflows use plain code, not the AI model, to decide anything. The expiry review only reads
          approved records. The reminder workflow prepares drafts that wait on the{' '}
          <Link to="/approvals" className="font-medium text-[#5385F7] hover:underline">
            Approvals
          </Link>{' '}
          page, and nothing is ever sent.
        </p>
      </div>

      <section aria-label="Available workflows" className="space-y-3">
        <h2 className="text-lg font-semibold">Available workflows</h2>
        {workflows.isPending ? (
          <Skeleton className="h-32 w-full" />
        ) : workflows.isError ? (
          <GlassCard>
            <ErrorState
              title="Could not load workflows"
              description="Something went wrong while loading. You can try again."
              onRetry={() => workflows.refetch()}
            />
          </GlassCard>
        ) : (
          workflows.data.map((workflow) => (
            <GlassCard key={workflow.code} className="p-5">
              <h3 className="flex items-center gap-2 text-base font-semibold">
                <GitBranch className="size-5 text-[#A948F6]" aria-hidden="true" />
                {workflow.name}
                <span className="text-xs font-normal text-muted-foreground">version {workflow.version}</span>
              </h3>
              <p className="mt-2 text-sm text-muted-foreground">{workflow.description}</p>

              {canRun ? (
                <form
                  className="mt-4 flex flex-wrap items-end gap-3"
                  onSubmit={(event) => {
                    event.preventDefault()
                    setStartError(null)
                    start.mutate(workflow.code)
                  }}
                >
                  {workflow.code === 'expiry_review' ? (
                    <div className="space-y-1.5">
                      <label htmlFor={`window-${workflow.code}`} className="text-sm font-medium">
                        Look ahead
                      </label>
                      <select
                        id={`window-${workflow.code}`}
                        value={withinDays}
                        onChange={(event) => setWithinDays(Number(event.target.value))}
                        className={SELECT_CLASS}
                      >
                        {WINDOW_CHOICES.map((days) => (
                          <option key={days} value={days}>
                            {days} days
                          </option>
                        ))}
                      </select>
                    </div>
                  ) : null}
                  <div className="space-y-1.5">
                    <label htmlFor={`property-${workflow.code}`} className="text-sm font-medium">
                      Properties
                    </label>
                    <select
                      id={`property-${workflow.code}`}
                      value={propertyId}
                      onChange={(event) => setPropertyId(event.target.value)}
                      disabled={properties.isPending || properties.isError}
                      className={`${SELECT_CLASS} min-w-56`}
                    >
                      <option value="">All properties</option>
                      {propertyItems.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name} ({item.property_code})
                        </option>
                      ))}
                    </select>
                  </div>
                  <Button type="submit" disabled={start.isPending || !workflow.enabled}>
                    <Play className="size-4" />
                    {start.isPending ? 'Running...' : 'Run workflow'}
                  </Button>
                </form>
              ) : (
                <p className="mt-4 text-sm text-muted-foreground">
                  Your role can read runs but cannot start one.
                </p>
              )}
              {startError ? (
                <p role="alert" className="mt-3 text-sm text-[#FF8A8A]">
                  {startError}
                </p>
              ) : null}
            </GlassCard>
          ))
        )}
      </section>

      <section aria-label="Run history" className="space-y-3">
        <h2 className="text-lg font-semibold">Run history</h2>
        <GlassCard>
          {runs.isPending ? (
            <div className="space-y-3 p-4" role="status" aria-label="Loading runs">
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
            </div>
          ) : runs.isError ? (
            <ErrorState
              title="Could not load runs"
              description="Something went wrong while loading. You can try again."
              onRetry={() => runs.refetch()}
            />
          ) : runItems.length === 0 ? (
            <EmptyState
              icon={GitBranch}
              title="No runs yet"
              description={
                canRun
                  ? 'Start a workflow above and its run will appear here.'
                  : 'Runs started by your team will appear here.'
              }
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-sm">
                <caption className="sr-only">Workflow runs, newest first</caption>
                <thead>
                  <tr className="border-b border-border text-xs uppercase tracking-wide text-muted-foreground">
                    <th scope="col" className="px-4 py-3 text-left font-medium">Started</th>
                    <th scope="col" className="px-4 py-3 text-left font-medium">Workflow</th>
                    <th scope="col" className="px-4 py-3 text-left font-medium">Scope</th>
                    <th scope="col" className="px-4 py-3 text-left font-medium">Status</th>
                    <th scope="col" className="px-4 py-3 text-left font-medium">Took</th>
                    <th scope="col" className="px-4 py-3 text-left font-medium">By</th>
                  </tr>
                </thead>
                <tbody>
                  {runItems.map((item) => (
                    <tr
                      key={item.id}
                      className={cn(
                        'border-b border-border/60 last:border-0 hover:bg-secondary/40',
                        item.id === selectedId && 'bg-secondary/50',
                      )}
                    >
                      <td className="whitespace-nowrap px-4 py-3">
                        <Link
                          to={`?run=${item.id}`}
                          replace
                          aria-current={item.id === selectedId ? 'true' : undefined}
                          className="font-medium text-[#5385F7] hover:underline"
                        >
                          {formatDateTime(item.started_at)}
                        </Link>
                      </td>
                      <td className="px-4 py-3">{item.workflow_name}</td>
                      <td className="px-4 py-3">{propertyName(item.property_id)}</td>
                      <td className="px-4 py-3">
                        <StatusPill status={item.status} />
                      </td>
                      <td className="whitespace-nowrap px-4 py-3">{formatDuration(item.duration_ms)}</td>
                      <td className="px-4 py-3">{item.triggered_by_name ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </GlassCard>
        {runs.data && runs.data.total > runItems.length ? (
          <p className="text-xs text-muted-foreground">
            Showing the newest {runItems.length} of {runs.data.total} runs.
          </p>
        ) : null}
      </section>

      {selectedId !== null ? <RunView runId={selectedId} /> : null}
    </div>
  )
}