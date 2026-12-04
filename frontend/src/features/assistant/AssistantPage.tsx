import { useMutation, useQuery } from '@tanstack/react-query'
import { Info, LoaderCircle, Sparkles, TriangleAlert } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { GlassCard } from '@/components/GlassCard'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { useMe } from '@/features/auth/auth'
import { fetchProperties } from '@/features/properties/propertiesApi'

import { askQuestion, MAX_QUESTION_CHARS, MIN_QUESTION_CHARS } from './assistantApi'
import type { KnowledgeAnswer } from './assistantApi'
import {
  askErrorMessage,
  EXAMPLE_QUESTIONS,
  formatSeconds,
  noteText,
  pagesText,
  sourceLink,
} from './assistantText'

const PROPERTY_LIMIT = 100 // the API's largest page

type Turn = {
  id: number
  question: string
  scope: string
  state: 'pending' | 'done' | 'failed'
  answer: KnowledgeAnswer | null
  error: string | null
}

/** A real timer, not a made-up progress bar. It only exists while a question is being answered. */
function Elapsed() {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => setSeconds((value) => value + 1), 1000)
    return () => clearInterval(timer)
  }, [])
  return <>{seconds} s</>
}

function Pending() {
  return (
    <GlassCard className="p-5">
      <div className="flex items-start gap-3">
        <LoaderCircle
          aria-hidden="true"
          className="mt-0.5 size-5 shrink-0 animate-spin text-[#A948F6] motion-reduce:animate-none"
        />
        <div>
          <p role="status" className="font-medium">
            Searching the approved documents and asking the local model...
          </p>
          <p className="mt-1 text-sm text-muted-foreground">
            This can take a minute or more, because the model runs on this computer&apos;s processor.
            Time so far: <Elapsed />
          </p>
        </div>
      </div>
    </GlassCard>
  )
}

function AnswerView({ answer }: { answer: KnowledgeAnswer }) {
  const answered = answer.status === 'answered' && answer.answer !== null

  return (
    <GlassCard className="space-y-5 p-5">
      {answered ? (
        <div>
          <h3 className="flex items-center gap-2 text-sm font-medium text-[#A948F6]">
            <Sparkles className="size-4" />
            Answer
          </h3>
          <p className="mt-2 whitespace-pre-wrap break-words text-base">{answer.answer}</p>
        </div>
      ) : (
        <div>
          <h3 className="flex items-center gap-2 text-base font-semibold">
            <Info className="size-5 text-[#5385F7]" />
            Not enough evidence found
          </h3>
          <p className="mt-2 text-sm text-muted-foreground">{answer.message}</p>
        </div>
      )}

      {answer.notes.length > 0 ? (
        <div className="rounded-lg bg-[#F97D0B]/10 p-3 text-sm text-[#FFA552]">
          <p className="flex items-center gap-2 font-medium">
            <TriangleAlert className="size-4" />
            About this answer
          </p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            {answer.notes.map((code) => (
              <li key={code}>{noteText(code)}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {answered && answer.citations.length > 0 ? (
        <div>
          <h4 className="text-sm font-medium">Quotes backing this answer</h4>
          <p className="mt-1 text-xs text-muted-foreground">
            Each quote was checked against the document text. A quote that exists does not prove it
            supports the answer, so please read it.
          </p>
          <ul className="mt-3 space-y-3">
            {answer.citations.map((citation) => (
              <li
                key={`${citation.chunk_id}-${citation.quote}`}
                className="rounded-xl border border-border bg-secondary/30 p-4"
              >
                <blockquote className="break-words text-sm italic">“{citation.quote}”</blockquote>
                <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                  <span className="break-words">
                    {citation.document_name}, {pagesText(citation.page_start, citation.page_end)}
                  </span>
                  <Link
                    to={sourceLink(citation.document_id, citation.page_start, citation.quote)}
                    className="font-medium text-[#5385F7] hover:underline"
                  >
                    Open the page
                  </Link>
                </p>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {answer.sources.length > 0 ? (
        <details className="text-sm">
          <summary className="cursor-pointer font-medium">
            Passages the model was shown ({answer.sources.length})
          </summary>
          <p className="mt-2 text-xs text-muted-foreground">
            Similarity shows how close a passage&apos;s wording is to the question, from about 0 to 1. It
            is not the chance that the passage is right.
          </p>
          <ul className="mt-3 space-y-2">
            {answer.sources.map((source) => (
              <li
                key={source.chunk_id}
                className="rounded-xl border border-border bg-secondary/30 p-3"
              >
                <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                  <span className="break-words">
                    {source.document_name}, {pagesText(source.page_start, source.page_end)}
                  </span>
                  <span>similarity {source.score.toFixed(2)}</span>
                  {source.cited ? (
                    <span className="rounded-full bg-[#0DBD9E]/15 px-2 py-0.5 font-medium text-[#3FE0C2]">
                      Cited
                    </span>
                  ) : null}
                </p>
                <p className="mt-1 break-words text-sm">{source.snippet}</p>
                <Link
                  to={sourceLink(source.document_id, source.page_start, null)}
                  className="mt-1 inline-block text-xs font-medium text-[#5385F7] hover:underline"
                >
                  Open the page
                </Link>
              </li>
            ))}
          </ul>
        </details>
      ) : null}

      <details className="text-sm">
        <summary className="cursor-pointer font-medium">Technical details</summary>
        <dl className="mt-3 grid gap-2 text-muted-foreground sm:grid-cols-2">
          <div>
            <dt className="text-xs uppercase tracking-wide">Answering model</dt>
            <dd className="text-foreground">{answer.chat_model}</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide">Search model</dt>
            <dd className="text-foreground">{answer.embed_model}</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide">Prompt version</dt>
            <dd className="text-foreground">{answer.prompt_version}</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide">Time taken</dt>
            <dd className="text-foreground">{formatSeconds(answer.latency_ms)}</dd>
          </div>
        </dl>
        <p className="mt-3 text-xs text-muted-foreground">
          Both models run on this computer. A small local model can be wrong, which is why every answer
          shows quotes that were checked against the documents.
        </p>
      </details>
    </GlassCard>
  )
}

function TurnView({ turn }: { turn: Turn }) {
  return (
    <li className="space-y-3">
      <div className="flex justify-end">
        <div className="max-w-xl rounded-2xl bg-secondary px-4 py-3 text-sm">
          <p className="whitespace-pre-wrap break-words">{turn.question}</p>
          <p className="mt-1 text-xs text-muted-foreground">Searched in: {turn.scope}</p>
        </div>
      </div>
      {turn.state === 'pending' ? <Pending /> : null}
      {turn.state === 'failed' ? (
        <GlassCard className="p-5">
          <p role="alert" className="flex items-start gap-2 text-sm text-[#FF8A8A]">
            <TriangleAlert className="mt-0.5 size-4 shrink-0" />
            {turn.error}
          </p>
        </GlassCard>
      ) : null}
      {turn.state === 'done' && turn.answer ? <AnswerView answer={turn.answer} /> : null}
    </li>
  )
}

export function AssistantPage() {
  const me = useMe()
  const [question, setQuestion] = useState('')
  const [propertyId, setPropertyId] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const nextId = useRef(1)

  const properties = useQuery({
    queryKey: ['properties', 'picker'],
    queryFn: () => fetchProperties({ q: '', limit: PROPERTY_LIMIT, offset: 0 }),
    retry: false,
  })
  const ask = useMutation({ mutationFn: askQuestion })

  const items = properties.data?.items ?? []
  const trimmed = question.trim()
  const canSend = trimmed.length >= MIN_QUESTION_CHARS && !ask.isPending
  const scopeName =
    propertyId === ''
      ? 'All approved documents'
      : (items.find((item) => item.id === propertyId)?.name ?? 'One property')

  async function submit() {
    if (!canSend) return
    const id = nextId.current
    nextId.current += 1
    const scope = scopeName
    const sentProperty = propertyId === '' ? null : propertyId

    setTurns((current) => [
      ...current,
      { id, question: trimmed, scope, state: 'pending', answer: null, error: null },
    ])
    setQuestion('')

    try {
      const answer = await ask.mutateAsync({ question: trimmed, propertyId: sentProperty })
      setTurns((current) =>
        current.map((turn) => (turn.id === id ? { ...turn, state: 'done', answer } : turn)),
      )
    } catch (error) {
      setTurns((current) =>
        current.map((turn) =>
          turn.id === id ? { ...turn, state: 'failed', error: askErrorMessage(error) } : turn,
        ),
      )
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="AI Assistant"
        description="Ask a question and get an answer from your approved documents, with quotes you can check."
        demo={me.data?.workspace.is_demo ?? false}
      />

      <div className="flex items-start gap-2 rounded-xl border border-border bg-secondary/40 p-4 text-sm">
        <Info className="mt-0.5 size-4 shrink-0 text-[#5385F7]" />
        <p>
          Answers come only from <strong>approved</strong> documents in your workspace, written by a small
          model running on this computer. Every answer shows quotes that were checked against the document
          text, and if the documents do not contain the answer it says so. Each question is answered on its
          own: it does not remember earlier ones.
        </p>
      </div>

      <GlassCard className="p-5">
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault()
            void submit()
          }}
        >
          <label htmlFor="assistant-question" className="text-sm font-medium">
            Your question
          </label>
          <textarea
            id="assistant-question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault()
                void submit()
              }
            }}
            maxLength={MAX_QUESTION_CHARS}
            rows={3}
            placeholder="For example: When does the insurance policy for Greenwood Residency expire?"
            className="w-full rounded-xl border border-border bg-secondary px-3 py-2 text-sm outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring"
          />
          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="assistant-scope" className="text-sm text-muted-foreground">
              Search in
            </label>
            <select
              id="assistant-scope"
              value={propertyId}
              onChange={(event) => setPropertyId(event.target.value)}
              disabled={properties.isPending || properties.isError}
              className="h-10 min-w-56 rounded-xl border border-border bg-secondary px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <option value="">All approved documents</option>
              {items.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} ({item.property_code})
                </option>
              ))}
            </select>
            <span className="ml-auto text-xs text-muted-foreground">
              {question.length} / {MAX_QUESTION_CHARS}
            </span>
            <Button type="submit" disabled={!canSend}>
              {ask.isPending ? 'Working...' : 'Ask'}
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            Press Enter to ask, or Shift+Enter for a new line.
            {properties.isError ? ' The list of properties could not be loaded.' : ''}
          </p>
        </form>

        {turns.length === 0 ? (
          <div className="mt-5 border-t border-border pt-4">
            <p className="text-sm font-medium">Examples of what you can ask</p>
            <p className="mt-1 text-xs text-muted-foreground">
              These only work if you have approved documents that contain the answer.
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              {EXAMPLE_QUESTIONS.map((example) => (
                <Button
                  key={example}
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setQuestion(example)}
                >
                  {example}
                </Button>
              ))}
            </div>
          </div>
        ) : null}
      </GlassCard>

      {turns.length > 0 ? (
        <section aria-label="Conversation" className="space-y-4">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-lg font-semibold">Conversation (newest first)</h2>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setTurns([])}
              disabled={ask.isPending}
            >
              Clear
            </Button>
          </div>
          <ul className="space-y-8" aria-live="polite">
            {[...turns].reverse().map((turn) => (
              <TurnView key={turn.id} turn={turn} />
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  )
}