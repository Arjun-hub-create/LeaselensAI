import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Info, LoaderCircle, Plus, TriangleAlert } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { GlassCard } from '@/components/GlassCard'
import { PageHeader } from '@/components/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/states'
import { Button } from '@/components/ui/button'
import { useMe } from '@/features/auth/auth'
import { formatDateTime } from '@/features/properties/detailText'
import { formatDuration } from '@/features/workflows/workflowsText'
import { cn } from '@/lib/utils'

import {
  createAgentSession,
  fetchAgentSession,
  fetchAgentSessions,
  MAX_MESSAGE_CHARS,
  MIN_MESSAGE_CHARS,
  sendAgentMessage,
} from './agentsApi'
import type { AgentChatMessage } from './agentsApi'
import { EXAMPLE_PROMPTS, sendErrorText, STOP_LABEL } from './agentsText'
import { ToolTrail } from './ToolTrail'

const SESSION_LIMIT = 25
const POLL_MS = 5000

/** A real timer, not a made-up progress bar. It only exists while the agent is working. */
function Elapsed() {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => setSeconds((value) => value + 1), 1000)
    return () => clearInterval(timer)
  }, [])
  const minutes = Math.floor(seconds / 60)
  return <>{minutes > 0 ? `${minutes} min ${seconds % 60} s` : `${seconds} s`}</>
}

function Working() {
  return (
    <GlassCard className="p-4">
      <div className="flex items-start gap-3">
        <LoaderCircle
          aria-hidden="true"
          className="mt-0.5 size-5 shrink-0 animate-spin text-[#A948F6] motion-reduce:animate-none"
        />
        <div>
          <p role="status" className="font-medium">
            The agent is working...
          </p>
          <p className="mt-1 text-sm text-muted-foreground">
            This can take several minutes, because the model runs on this computer&apos;s processor and may
            look several things up. Time so far: <Elapsed />. You can leave this page: the conversation
            updates when the agent finishes.
          </p>
        </div>
      </div>
    </GlassCard>
  )
}

function UserBubble({ text }: { text: string }) {
  return (
    <li className="flex justify-end">
      <div className="max-w-xl rounded-2xl bg-secondary px-4 py-3 text-sm">
        <p className="whitespace-pre-wrap break-words">{text}</p>
      </div>
    </li>
  )
}

function AssistantMessage({ message }: { message: AgentChatMessage }) {
  const stopLabel = message.stop_reason ? STOP_LABEL[message.stop_reason] : null
  const madeDraft = message.tool_calls.some((call) => call.approval_request_id !== null)
  return (
    <li>
      <GlassCard className="space-y-4 p-5">
        {stopLabel ? (
          <p className="flex items-center gap-2 text-sm font-medium text-[#FFA552]">
            <TriangleAlert className="size-4" aria-hidden="true" />
            {stopLabel}
          </p>
        ) : null}
        <p className="whitespace-pre-wrap break-words text-base">{message.content}</p>

        {madeDraft ? (
          <p className="rounded-lg bg-[#0DBD9E]/10 p-3 text-sm">
            A reminder draft is waiting for a decision. Nothing was sent.{' '}
            <Link to="/approvals" className="font-medium text-[#5385F7] hover:underline">
              Go to Approvals
            </Link>
          </p>
        ) : null}

        <details className="text-sm">
          <summary className="cursor-pointer font-medium">
            Steps the agent took ({message.tool_call_count ?? message.tool_calls.length})
          </summary>
          <div className="mt-3">
            <ToolTrail calls={message.tool_calls} />
          </div>
        </details>

        <p className="text-xs text-muted-foreground">
          {formatDateTime(message.created_at)}
          {message.chat_model ? ` · ${message.chat_model}` : ''}
          {message.model_calls !== null ? ` · ${message.model_calls} model calls` : ''}
          {message.latency_ms !== null ? ` · ${formatDuration(message.latency_ms)}` : ''}
        </p>
      </GlassCard>
    </li>
  )
}

export function AgentsPage() {
  const me = useMe()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const sessionId = searchParams.get('session')
  const [text, setText] = useState('')
  const [pendingText, setPendingText] = useState<string | null>(null)
  const [sendError, setSendError] = useState<string | null>(null)
  const endRef = useRef<HTMLDivElement | null>(null)

  const role = me.data?.role
  const allowed = role === 'admin' || role === 'property_manager' || role === 'reviewer'

  const sessions = useQuery({
    queryKey: ['agents', 'sessions'],
    queryFn: () => fetchAgentSessions(SESSION_LIMIT),
    enabled: allowed,
    retry: false,
  })
  const detail = useQuery({
    queryKey: ['agents', 'session', sessionId],
    queryFn: () => fetchAgentSession(sessionId ?? ''),
    enabled: allowed && sessionId !== null,
    retry: false,
    // While the server says the agent is working, keep checking so a late answer appears by itself.
    refetchInterval: (query) => (query.state.data?.session.status === 'working' ? POLL_MS : false),
  })

  const send = useMutation({
    mutationFn: async (input: { sessionId: string | null; content: string }) => {
      let id = input.sessionId
      if (id === null) {
        id = (await createAgentSession()).id
        setSearchParams({ session: id }, { replace: true })
      }
      return sendAgentMessage(id, input.content)
    },
    onError: (error, variables) => {
      setSendError(sendErrorText(error))
      setText((current) => (current === '' ? variables.content : current))
    },
    onSettled: async () => {
      setPendingText(null)
      // Covers this conversation, the list of conversations, and the approvals a draft may have added.
      await queryClient.invalidateQueries({ queryKey: ['agents'] })
      await queryClient.invalidateQueries({ queryKey: ['approvals'] })
    },
  })

  const messages = detail.data?.messages ?? []
  const lastStored = messages.at(-1)
  const showPending =
    pendingText !== null && !(lastStored?.role === 'user' && lastStored.content === pendingText)
  const working = send.isPending || detail.data?.session.status === 'working'
  const trimmed = text.trim()
  const canSend = allowed && trimmed.length >= MIN_MESSAGE_CHARS && !working

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, showPending])

  function submit() {
    if (!canSend) return
    setSendError(null)
    setPendingText(trimmed)
    setText('')
    send.mutate({ sessionId, content: trimmed })
  }

  function startNew() {
    setSearchParams({}, { replace: true })
    setSendError(null)
  }

  const header = (
    <PageHeader
      title="Agent Workspace"
      description="Ask the agent to look things up or prepare a reminder draft. Every step it takes is shown."
      demo={me.data?.workspace.is_demo ?? false}
    />
  )

  if (me.isPending) {
    return (
      <div className="space-y-6">
        {header}
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }
  if (!allowed) {
    return (
      <div className="space-y-6">
        {header}
        <GlassCard>
          <EmptyState
            icon={Bot}
            title="The agent is not available for your role"
            description="Administrators, property managers and reviewers can use the agent."
          />
        </GlassCard>
      </div>
    )
  }

  const sessionItems = sessions.data?.items ?? []

  return (
    <div className="space-y-6">
      {header}

      <div className="flex items-start gap-2 rounded-xl border border-border bg-secondary/40 p-4 text-sm">
        <Info className="mt-0.5 size-4 shrink-0 text-[#5385F7]" />
        <p>
          The agent can look up properties, approved facts, overdue rent and approved documents, and can
          prepare a reminder <strong>draft</strong> that waits on the Approvals page. It cannot send
          anything, approve anything, change records or take payments. It runs on a small model on this
          computer, which can misread a number: check the steps shown with each answer. Your conversations
          are private to you.
        </p>
      </div>

      <div className="grid gap-4 lg:grid-cols-[18rem_minmax(0,1fr)]">
        <aside aria-label="Your conversations" className="space-y-3">
          <Button type="button" variant="outline" className="w-full" onClick={startNew}>
            <Plus className="size-4" />
            New conversation
          </Button>
          {sessions.isPending ? (
            <Skeleton className="h-24 w-full" />
          ) : sessions.isError ? (
            <ErrorState
              title="Could not load conversations"
              description="Something went wrong while loading. You can try again."
              onRetry={() => sessions.refetch()}
            />
          ) : sessionItems.length === 0 ? (
            <p className="text-sm text-muted-foreground">No conversations yet.</p>
          ) : (
            <ul className="space-y-1">
              {sessionItems.map((item) => (
                <li key={item.id}>
                  <Link
                    to={`?session=${item.id}`}
                    replace
                    aria-current={item.id === sessionId ? 'true' : undefined}
                    className={cn(
                      'block rounded-lg px-3 py-2 text-sm hover:bg-secondary',
                      item.id === sessionId && 'bg-secondary',
                    )}
                  >
                    <span className="block break-words font-medium">{item.title ?? 'New conversation'}</span>
                    <span className="block text-xs text-muted-foreground">
                      {formatDateTime(item.updated_at)}
                      {item.status === 'working' ? ' · working' : ''}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section aria-label="Conversation" className="min-w-0 space-y-4">
          {sessionId !== null && detail.isPending ? (
            <Skeleton className="h-48 w-full" />
          ) : sessionId !== null && detail.isError ? (
            <GlassCard>
              <ErrorState
                title="Could not load this conversation"
                description="It may belong to someone else, or something went wrong while loading."
                onRetry={() => detail.refetch()}
              />
            </GlassCard>
          ) : (
            <ul className="space-y-4" aria-live="polite">
              {messages.map((message) =>
                message.role === 'user' ? (
                  <UserBubble key={message.id} text={message.content} />
                ) : (
                  <AssistantMessage key={message.id} message={message} />
                ),
              )}
              {showPending ? <UserBubble text={pendingText} /> : null}
            </ul>
          )}

          {messages.length === 0 && !showPending && sessionId === null ? (
            <GlassCard>
              <EmptyState
                icon={Bot}
                title="Start a conversation"
                description="Ask about a property by its code, for example PROP-002. Try one of these:"
                action={
                  <div className="flex flex-wrap justify-center gap-2">
                    {EXAMPLE_PROMPTS.map((example) => (
                      <Button
                        key={example}
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => setText(example)}
                      >
                        {example}
                      </Button>
                    ))}
                  </div>
                }
              />
            </GlassCard>
          ) : null}

          {working ? <Working /> : null}
          {sendError ? (
            <p role="alert" className="rounded-lg bg-[#FF8A8A]/10 p-3 text-sm text-[#FF8A8A]">
              {sendError}
            </p>
          ) : null}

          <GlassCard className="p-4">
            <form
              className="space-y-3"
              onSubmit={(event) => {
                event.preventDefault()
                submit()
              }}
            >
              <label htmlFor="agent-message" className="text-sm font-medium">
                Your message
              </label>
              <textarea
                id="agent-message"
                value={text}
                onChange={(event) => setText(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault()
                    submit()
                  }
                }}
                maxLength={MAX_MESSAGE_CHARS}
                rows={3}
                disabled={working}
                placeholder="For example: How much rent is overdue on PROP-002?"
                className="w-full rounded-xl border border-border bg-secondary px-3 py-2 text-sm outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
              />
              <div className="flex flex-wrap items-center gap-3">
                <span className="text-xs text-muted-foreground">
                  Enter to send, Shift+Enter for a new line · {text.length} / {MAX_MESSAGE_CHARS}
                </span>
                <Button type="submit" className="ml-auto" disabled={!canSend}>
                  {working ? 'Working...' : 'Send'}
                </Button>
              </div>
            </form>
          </GlassCard>
          <div ref={endRef} />
        </section>
      </div>
    </div>
  )
}