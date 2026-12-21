import { Link } from 'react-router-dom'

import { formatDuration, summaryPairs } from '@/features/workflows/workflowsText'
import { cn } from '@/lib/utils'

import type { AgentToolCall } from './agentsApi'
import {
  argumentsText,
  CALL_STATUS_CLASS,
  CALL_STATUS_TEXT,
  errorText,
  resultPairs,
  toolLabel,
} from './agentsText'

export function ToolTrail({ calls }: { calls: AgentToolCall[] }) {
  if (calls.length === 0) {
    return <p className="text-sm text-muted-foreground">No tools were used for this answer.</p>
  }
  return (
    <ol className="space-y-2">
      {calls.map((call, index) => {
        const args = argumentsText(call)
        const pairs = summaryPairs(resultPairs(call))
        return (
          <li key={call.id} className="rounded-lg border border-border bg-secondary/30 p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">
                {index + 1}. {toolLabel(call.tool_name)}
              </span>
              <span
                className={cn(
                  'rounded-full px-2.5 py-0.5 text-xs font-medium',
                  CALL_STATUS_CLASS[call.status],
                )}
              >
                {CALL_STATUS_TEXT[call.status]}
              </span>
              <span className="text-xs text-muted-foreground">{formatDuration(call.duration_ms)}</span>
            </div>
            {args ? <p className="mt-1 break-words text-muted-foreground">{args}</p> : null}
            {call.error_code ? <p className="mt-1 text-[#FFA552]">{errorText(call.error_code)}</p> : null}
            {pairs.length > 0 ? (
              <dl className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-muted-foreground">
                {pairs.map(([label, value]) => (
                  <div key={label} className="flex gap-1">
                    <dt>{label}:</dt>
                    <dd className="text-foreground">{value}</dd>
                  </div>
                ))}
              </dl>
            ) : null}
            {call.approval_request_id ? (
              <p className="mt-1">
                <Link to="/approvals" className="text-xs font-medium text-[#5385F7] hover:underline">
                  See the draft on the Approvals page
                </Link>
              </p>
            ) : null}
          </li>
        )
      })}
    </ol>
  )
}