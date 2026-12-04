import { errorMessage } from '@/features/documents/reviewText'
import { ApiError } from '@/lib/api'

const NOTE_TEXT: Record<string, string> = {
  NO_SOURCES: 'No approved document matched this question.',
  SOURCES_TRUNCATED:
    'More passages matched than could be read at once, so only the best matches were shown to the model.',
  ANSWER_UNSUPPORTED:
    'The model proposed an answer, but it could not be backed by a quote from the documents, so it was discarded.',
  CITATION_DROPPED:
    'The model gave a quote that does not appear in the documents. That quote was removed; the others were checked and kept.',
}

export const EXAMPLE_QUESTIONS = [
  'When does the insurance policy expire?',
  'What notice period does the tenant have to give?',
  'Which certificate covers fire safety, and until when is it valid?',
]

export function noteText(code: string): string {
  return NOTE_TEXT[code] ?? 'The assistant reported something unusual about this answer.'
}

export function pagesText(start: number, end: number): string {
  return start === end ? `page ${start}` : `pages ${start} to ${end}`
}

/** A link that opens a document on a page, and highlights a quote if one is given. */
export function sourceLink(documentId: string, pageStart: number, quote: string | null): string {
  const params = new URLSearchParams({ page: String(pageStart) })
  if (quote) params.set('quote', quote)
  return `/documents/${documentId}/review?${params.toString()}`
}

export function askErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Your session has expired. Please sign in again.'
    if (error.status === 403) {
      return 'The server refused this request. Reload the page, and sign in again if it keeps happening.'
    }
  }
  return errorMessage(error)
}

export function formatSeconds(milliseconds: number): string {
  return `${(milliseconds / 1000).toFixed(1)} s`
}