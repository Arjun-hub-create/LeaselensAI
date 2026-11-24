import { ApiError } from '@/lib/api'

const PROBLEM_TEXT: Record<string, string> = {
  NOT_FOUND: 'The model did not find this in the document.',
  EVIDENCE_REJECTED: "The model's answer could not be matched to the document, so it was discarded.",
  QUOTE_MISSING: 'The model gave no supporting quote.',
  QUOTE_TOO_SHORT: 'The supporting quote was too short to check.',
  QUOTE_NOT_IN_DOCUMENT: 'The quote the model gave does not appear in the document.',
  QUOTE_ON_SEVERAL_PAGES: 'The quote appears on several pages, so its page could not be confirmed.',
  VALUE_MISSING: 'The model gave no value.',
  VALUE_NOT_IN_QUOTE: 'The value the model gave is not inside its own quote.',
  NORMALISATION_FAILED:
    'The value could not be read as one clear date, amount or number. Please check it.',
  PAGE_CORRECTED: 'The model named the wrong page. It was corrected to match the quote.',
  MODEL_OUTPUT_INVALID: 'The model did not give a usable answer. Enter the value by hand.',
}

const NOTE_TEXT: Record<string, string> = {
  TEXT_TRUNCATED:
    'The document was longer than the model could read at once. Only the first pages were read, so check the rest by hand.',
  CONTEXT_LIMIT_HIT:
    "The model's reading window was full, so some of the document may have been missed.",
  CLASSIFICATION_FAILED: 'The model could not tell what kind of document this is.',
  MODEL_OUTPUT_INVALID:
    'The model did not give a usable answer, so the fields are empty. Please enter them by hand.',
  NO_TEXT: 'No readable text was found in this document.',
  NO_FIELDS_FOR_TYPE: 'This type of document has no fields to extract in this build.',
}

export function problemText(code: string): string {
  return PROBLEM_TEXT[code] ?? 'This field needs checking.'
}

export function noteText(code: string): string {
  return NOTE_TEXT[code] ?? 'The model reported something unusual about this reading.'
}

/** A banner for document statuses where the review buttons do not apply. */
export function statusMessage(status: string): string | null {
  switch (status) {
    case 'queued':
      return 'This document is waiting to be processed. Reload the page in a moment.'
    case 'processing':
      return 'This document is being processed. Reload the page in a moment.'
    case 'ocr_required':
      return 'No readable text was found. Scanned documents are not supported in this build.'
    case 'failed':
      return 'Processing failed. You can upload the file again.'
    case 'approved':
      return 'This document was approved. Its fields are locked.'
    case 'rejected':
      return 'This document was rejected. Its fields are locked.'
    default:
      return null
  }
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Could not reach the server. Check that the backend is running.'
}