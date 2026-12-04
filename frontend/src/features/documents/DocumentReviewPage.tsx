import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, FileSearch, Info, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'

import { DemoBadge } from '@/components/DemoBadge'
import { DocumentStatusBadge } from '@/components/DocumentStatusBadge'
import { GlassCard } from '@/components/GlassCard'
import { EmptyState, ErrorState, Skeleton } from '@/components/states'
import { Button } from '@/components/ui/button'
import { useMe } from '@/features/auth/auth'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'

import { documentTypeLabels } from './demoDocuments'
import type { DocumentRow } from './documentsApi'
import { DocumentPreview } from './DocumentPreview'
import { PropertyPicker } from './PropertyPicker'
import {
  approveDocument,
  decideField,
  fetchDocument,
  fetchExtraction,
  fetchPages,
  rejectDocument,
} from './reviewApi'
import type { ExtractionData, FieldDecisionBody, PageData } from './reviewApi'
import { ReviewFieldRow } from './ReviewFieldRow'
import { errorMessage, noteText, statusMessage } from './reviewText'

type ReviewScreenProps = {
  doc: DocumentRow
  extraction: ExtractionData
  pages: PageData[]
}

function ReviewScreen({ doc, extraction, pages }: ReviewScreenProps) {
  const me = useMe()
  const queryClient = useQueryClient()
    // A link from the assistant can name a page and a quote to show (?page=2&quote=...).
  const [searchParams] = useSearchParams()
  const linkedPage = Number(searchParams.get('page'))
  const linkedQuote = searchParams.get('quote')
  const hasLinkedPage =
    Number.isInteger(linkedPage) && pages.some((p) => p.page_number === linkedPage)
  const [page, setPage] = useState(hasLinkedPage ? linkedPage : (pages[0]?.page_number ?? 1))
  const [highlight, setHighlight] = useState<string | null>(
    hasLinkedPage && linkedQuote ? linkedQuote.slice(0, 300) : null,
  )
  const [activeId, setActiveId] = useState<string | null>(null)
    const [panel, setPanel] = useState<'document' | 'fields'>(hasLinkedPage ? 'document' : 'fields')
  const [fieldError, setFieldError] = useState<{ fieldId: string; message: string } | null>(null)
  const [docError, setDocError] = useState<string | null>(null)
  const [rejecting, setRejecting] = useState(false)
  const [rejectReason, setRejectReason] = useState('')

    const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ['documents'] }),
      queryClient.invalidateQueries({ queryKey: ['expiries'] }),
    ])

  const decide = useMutation({
    mutationFn: (input: { fieldId: string; body: FieldDecisionBody }) =>
      decideField(doc.id, input.fieldId, input.body),
  })

  async function runDecision(fieldId: string, body: FieldDecisionBody): Promise<boolean> {
    setFieldError(null)
    try {
      await decide.mutateAsync({ fieldId, body })
      await refresh()
      return true
    } catch (error) {
      setFieldError({ fieldId, message: errorMessage(error) })
      return false
    }
  }

  const approve = useMutation({
    mutationFn: () => approveDocument(doc.id),
    onSuccess: () => {
      setDocError(null)
      void refresh()
    },
    onError: (error) => setDocError(errorMessage(error)),
  })

  const reject = useMutation({
    mutationFn: (reason: string) => rejectDocument(doc.id, reason),
    onSuccess: () => {
      setDocError(null)
      setRejecting(false)
      setRejectReason('')
      void refresh()
    },
    onError: (error) => setDocError(errorMessage(error)),
  })

  function showEvidence(fieldId: string, evidencePage: number, quote: string) {
    setPage(evidencePage)
    setHighlight(quote)
    setActiveId(fieldId)
    setPanel('document') // on narrow screens, jump to the document pane
  }

  const awaiting = extraction.document_status === 'needs_review'
  const canReview = me.data?.role === 'admin' || me.data?.role === 'reviewer'
  const canDecide = awaiting && canReview
    const canAssignProperty =
    extraction.document_status !== 'approved' &&
    (me.data?.role === 'admin' ||
      me.data?.role === 'property_manager' ||
      me.data?.role === 'reviewer')
  const unresolved = extraction.fields.filter(
    (field) =>
      field.required &&
      !(
        (field.review_status === 'approved' || field.review_status === 'corrected') &&
        field.normalised_value !== null
      ),
  )
  const notes = extraction.run?.notes ?? []
  const banner =
    awaiting && !canReview
      ? 'Your role can read this document but not review it. Reviewers and admins can approve fields.'
      : statusMessage(extraction.document_status)

  return (
    <div className="space-y-6">
      <section className="pt-2">
        <Link
          to="/documents"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[#5385F7] hover:underline"
        >
          <ArrowLeft className="size-4" />
          Back to documents
        </Link>
        <h1 className="mt-3 break-words text-2xl font-semibold">{doc.original_filename}</h1>
        <div className="mt-2 flex flex-wrap items-center gap-3 text-muted-foreground">
          <span>{documentTypeLabels[doc.document_type]} (proposed by the model)</span>
          <DocumentStatusBadge status={doc.status} />
        </div>
        {me.data?.workspace.is_demo ? (
          <div className="mt-4">
            <DemoBadge />
          </div>
        ) : null}
      </section>

      {banner ? (
        <div className="flex items-start gap-2 rounded-xl border border-border bg-secondary/40 p-4 text-sm">
          <Info className="mt-0.5 size-4 shrink-0 text-[#5385F7]" />
          <p>{banner}</p>
        </div>
      ) : null}
      <PropertyPicker
        documentId={doc.id}
        propertyId={doc.property_id}
        canEdit={canAssignProperty}
      />
      {/* Pane switcher, visible only on narrow screens */}
      <div className="flex gap-2 lg:hidden">
        <Button
          variant={panel === 'document' ? 'default' : 'outline'}
          aria-pressed={panel === 'document'}
          onClick={() => setPanel('document')}
        >
          Document
        </Button>
        <Button
          variant={panel === 'fields' ? 'default' : 'outline'}
          aria-pressed={panel === 'fields'}
          onClick={() => setPanel('fields')}
        >
          Fields
        </Button>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className={cn(panel === 'document' ? 'block' : 'hidden', 'lg:block')}>
          <DocumentPreview pages={pages} page={page} onPageChange={setPage} highlight={highlight} />
        </div>

        <div className={cn(panel === 'fields' ? 'block' : 'hidden', 'space-y-4 lg:block')}>
          <GlassCard className="p-4">
            <h2 className="text-base font-semibold">Extracted fields</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Check each value against the document. Only approved or corrected values are trusted.
            </p>

            {notes.length > 0 ? (
              <div className="mt-4 rounded-lg bg-[#F97D0B]/10 p-3 text-sm text-[#FFA552]">
                <p className="flex items-center gap-2 font-medium">
                  <TriangleAlert className="size-4" />
                  About this reading
                </p>
                <ul className="mt-2 list-disc space-y-1 pl-5">
                  {notes.map((code) => (
                    <li key={code}>{noteText(code)}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            {extraction.fields.length > 0 ? (
              <ul className="mt-4 space-y-3">
                {extraction.fields.map((field) => (
                  <ReviewFieldRow
                    key={field.id}
                    field={field}
                    isActive={activeId === field.id}
                    canDecide={canDecide}
                    busy={decide.isPending}
                    error={fieldError?.fieldId === field.id ? fieldError.message : null}
                    onApprove={() => runDecision(field.id, { action: 'approve' })}
                    onCorrect={(value) => runDecision(field.id, { action: 'correct', value })}
                    onReject={(reason) => runDecision(field.id, { action: 'reject', reason })}
                    onReset={() => runDecision(field.id, { action: 'reset' })}
                    onShowEvidence={(evidencePage, quote) =>
                      showEvidence(field.id, evidencePage, quote)
                    }
                  />
                ))}
              </ul>
            ) : (
              <p className="mt-4 text-sm text-muted-foreground">
                There are no extracted fields to show.
              </p>
            )}
          </GlassCard>

          {canDecide ? (
            <GlassCard className="p-4">
              <div className="flex flex-wrap gap-2">
                <Button
                  onClick={() => approve.mutate()}
                  disabled={unresolved.length > 0 || approve.isPending || reject.isPending}
                >
                  Approve document
                </Button>
                {!rejecting ? (
                  <Button variant="outline" onClick={() => setRejecting(true)}>
                    Reject document
                  </Button>
                ) : null}
              </div>

              {unresolved.length > 0 ? (
                <p className="mt-2 text-sm text-muted-foreground" aria-live="polite">
                  {unresolved.length} required {unresolved.length === 1 ? 'field still needs' : 'fields still need'}{' '}
                  an approved or corrected value.
                </p>
              ) : null}

              {rejecting ? (
                <form
                  className="mt-4 flex flex-wrap items-center gap-2"
                  onSubmit={(event) => {
                    event.preventDefault()
                    if (rejectReason.trim() !== '') reject.mutate(rejectReason.trim())
                  }}
                >
                  <input
                    value={rejectReason}
                    onChange={(event) => setRejectReason(event.target.value)}
                    aria-label="Reason for rejecting this document"
                    placeholder="Reason for rejecting this document"
                    className="h-9 min-w-0 flex-1 rounded-lg border border-border bg-secondary px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  />
                  <Button
                    type="submit"
                    disabled={rejectReason.trim() === '' || reject.isPending}
                  >
                    Confirm rejection
                  </Button>
                  <Button type="button" variant="outline" onClick={() => setRejecting(false)}>
                    Cancel
                  </Button>
                </form>
              ) : null}

              {docError ? (
                <p role="alert" className="mt-3 text-sm text-[#FF8A8A]">
                  {docError}
                </p>
              ) : null}
            </GlassCard>
          ) : null}

          <details className="rounded-2xl border border-border bg-card/80 p-4 text-sm">
            <summary className="cursor-pointer font-medium">Technical details</summary>
            {extraction.run ? (
              <dl className="mt-3 grid gap-2 text-muted-foreground sm:grid-cols-2">
                <div>
                  <dt className="text-xs uppercase tracking-wide">Model</dt>
                  <dd className="text-foreground">{extraction.run.model_name}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide">Prompt version</dt>
                  <dd className="text-foreground">{extraction.run.prompt_version}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide">Run status</dt>
                  <dd className="text-foreground">{extraction.run.status}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide">Finished</dt>
                  <dd className="text-foreground">
                    {extraction.run.finished_at
                      ? new Date(extraction.run.finished_at).toLocaleString('en-IN')
                      : 'Not finished'}
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="mt-3 text-muted-foreground">No extraction run exists for this document yet.</p>
            )}
          </details>
        </div>
      </div>
    </div>
  )
}

function ReviewLoader({ documentId }: { documentId: string }) {
  const documentQuery = useQuery({
    queryKey: ['documents', 'detail', documentId],
    queryFn: () => fetchDocument(documentId),
    retry: false,
  })
  const extractionQuery = useQuery({
    queryKey: ['documents', 'extraction', documentId],
    queryFn: () => fetchExtraction(documentId),
    retry: false,
  })
  const pagesQuery = useQuery({
    queryKey: ['documents', 'pages', documentId],
    queryFn: () => fetchPages(documentId),
    retry: false,
  })

  const notFound =
    documentQuery.error instanceof ApiError &&
    (documentQuery.error.status === 404 || documentQuery.error.status === 422)
  if (notFound) {
    return (
      <GlassCard className="mt-2">
        <EmptyState
          icon={FileSearch}
          title="Document not found"
          description="This document does not exist, or it is not in your workspace."
          action={
            <Link to="/documents" className="text-sm font-medium text-[#5385F7] hover:underline">
              Back to documents
            </Link>
          }
        />
      </GlassCard>
    )
  }

  if (documentQuery.isError || extractionQuery.isError || pagesQuery.isError) {
    return (
      <GlassCard className="mt-2">
        <ErrorState
          title="Could not load this document"
          description="Something went wrong while loading it. You can try again."
          onRetry={() => {
            void documentQuery.refetch()
            void extractionQuery.refetch()
            void pagesQuery.refetch()
          }}
        />
      </GlassCard>
    )
  }

  if (
    documentQuery.data === undefined ||
    extractionQuery.data === undefined ||
    pagesQuery.data === undefined
  ) {
    return (
      <div className="space-y-3 pt-2" role="status" aria-label="Loading document">
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-96 w-full" />
      </div>
    )
  }

  return (
    <ReviewScreen
      doc={documentQuery.data}
      extraction={extractionQuery.data}
      pages={pagesQuery.data}
    />
  )
}

export function DocumentReviewPage() {
  const { documentId = '' } = useParams()
  // The key resets all local state when you move to a different document.
  return <ReviewLoader key={documentId} documentId={documentId} />
}