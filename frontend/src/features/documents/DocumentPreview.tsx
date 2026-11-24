import { ChevronLeft, ChevronRight } from 'lucide-react'

import { GlassCard } from '@/components/GlassCard'
import { Button } from '@/components/ui/button'

import type { PageData } from './reviewApi'

type DocumentPreviewProps = {
  pages: PageData[]
  page: number // a page number, not an index
  onPageChange: (pageNumber: number) => void
  highlight: string | null
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** Highlights the quote even if the page text spaces or capitalises it differently. */
function renderWithHighlight(text: string, highlight: string | null) {
  if (!highlight) return text
  const tokens = highlight.trim().split(/\s+/).filter(Boolean).map(escapeRegExp)
  if (tokens.length === 0) return text
  const match = new RegExp(tokens.join('\\s+'), 'i').exec(text)
  if (!match) return text
  const start = match.index
  const end = start + match[0].length
  return (
    <>
      {text.slice(0, start)}
      <mark className="rounded bg-[#F9D84A] px-0.5 text-[#1a1a1a]">{text.slice(start, end)}</mark>
      {text.slice(end)}
    </>
  )
}

export function DocumentPreview({ pages, page, onPageChange, highlight }: DocumentPreviewProps) {
  const found = pages.findIndex((p) => p.page_number === page)
  const index = found === -1 ? 0 : found
  const current: PageData | undefined = pages[index]
  const previous = index > 0 ? pages[index - 1] : undefined
  const next = index < pages.length - 1 ? pages[index + 1] : undefined

  return (
    <GlassCard className="p-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-semibold">Document</h2>
        {current ? (
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => previous && onPageChange(previous.page_number)}
              disabled={!previous}
              aria-label="Previous page"
            >
              <ChevronLeft className="size-4" />
            </Button>
            <span className="min-w-20 text-center text-sm text-muted-foreground" aria-live="polite">
              Page {index + 1} of {pages.length}
            </span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => next && onPageChange(next.page_number)}
              disabled={!next}
              aria-label="Next page"
            >
              <ChevronRight className="size-4" />
            </Button>
          </div>
        ) : null}
      </div>

      <div className="mt-4 min-h-96 rounded-lg bg-white p-8 text-sm leading-relaxed text-slate-800 shadow-inner">
        {current === undefined ? (
          <p className="text-slate-500">No page text is available for this document yet.</p>
        ) : current.has_text ? (
          <p className="whitespace-pre-wrap font-serif">
            {renderWithHighlight(current.text, highlight)}
          </p>
        ) : (
          <p className="text-slate-500">This page has no readable text. It may be a scan.</p>
        )}
      </div>

      <p className="mt-3 text-xs text-muted-foreground">
        This is the text extracted from the PDF. Viewing the original PDF comes in a later step.
      </p>
    </GlassCard>
  )
}