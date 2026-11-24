import { api } from '@/lib/api'

import type { DocumentRow } from './documentsApi'

export type FieldStatus = 'pending' | 'approved' | 'rejected' | 'corrected'

export type ReviewFieldData = {
  id: string
  field_key: string
  label: string
  kind: 'text' | 'date' | 'money' | 'integer'
  required: boolean
  raw_value: string | null // exactly what the model copied from the document
  corrected_value: string | null // what a reviewer typed instead, if anything
  normalised_value: string | null // the clean value after plain-code rules
  page_number: number | null
  evidence_quote: string | null
  problems: string[]
  review_status: FieldStatus
  reviewed_by: string | null
  reviewed_at: string | null
  review_note: string | null
}

export type RunData = {
  id: string
  status: string
  model_name: string
  prompt_version: string
  notes: string[]
  started_at: string
  finished_at: string | null
}

export type ExtractionData = {
  document_id: string
  document_type: string
  document_status: string
  run: RunData | null
  fields: ReviewFieldData[]
}

export type PageData = {
  page_number: number
  text: string
  has_text: boolean
}

export type FieldDecisionBody =
  | { action: 'approve' }
  | { action: 'reset' }
  | { action: 'correct'; value: string }
  | { action: 'reject'; reason: string }

export function fetchDocument(documentId: string): Promise<DocumentRow> {
  return api<DocumentRow>(`/documents/${documentId}`)
}

export function fetchExtraction(documentId: string): Promise<ExtractionData> {
  return api<ExtractionData>(`/documents/${documentId}/extractions`)
}

export async function fetchPages(documentId: string): Promise<PageData[]> {
  const data = await api<{ items: PageData[] }>(`/documents/${documentId}/pages`)
  return data.items
}

export function decideField(
  documentId: string,
  fieldId: string,
  body: FieldDecisionBody,
): Promise<ReviewFieldData> {
  return api<ReviewFieldData>(`/documents/${documentId}/fields/${fieldId}`, {
    method: 'PATCH',
    body,
  })
}

export function approveDocument(documentId: string): Promise<DocumentRow> {
  return api<DocumentRow>(`/documents/${documentId}/approve`, { method: 'POST' })
}

export function rejectDocument(documentId: string, reason: string): Promise<DocumentRow> {
  return api<DocumentRow>(`/documents/${documentId}/reject`, {
    method: 'POST',
    body: { reason },
  })
}


export function setDocumentProperty(
  documentId: string,
  propertyId: string | null,
): Promise<DocumentRow> {
  return api<DocumentRow>(`/documents/${documentId}`, {
    method: 'PATCH',
    body: { property_id: propertyId },
  })
}