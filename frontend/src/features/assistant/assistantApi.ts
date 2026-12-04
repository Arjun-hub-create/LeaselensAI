import { api } from '@/lib/api'

export type AskInput = {
  question: string
  propertyId: string | null
}

export type Citation = {
  chunk_id: string
  document_id: string
  document_name: string
  page_start: number
  page_end: number
  quote: string
}

export type Source = {
  chunk_id: string
  document_id: string
  document_name: string
  page_start: number
  page_end: number
  score: number // cosine similarity. It is not a probability.
  cited: boolean
  snippet: string
}

export type KnowledgeAnswer = {
  query_id: string
  status: 'answered' | 'insufficient_evidence'
  answer: string | null
  message: string | null
  citations: Citation[]
  sources: Source[]
  notes: string[]
  chat_model: string
  embed_model: string
  prompt_version: string
  latency_ms: number
}

// The same limits the server enforces. The server repeats them and decides.
export const MIN_QUESTION_CHARS = 3
export const MAX_QUESTION_CHARS = 500

export function askQuestion(input: AskInput): Promise<KnowledgeAnswer> {
  return api<KnowledgeAnswer>('/knowledge/query', {
    method: 'POST',
    body: {
      question: input.question,
      ...(input.propertyId !== null ? { property_id: input.propertyId } : {}),
    },
  })
}