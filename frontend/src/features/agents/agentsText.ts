import { errorMessage } from '@/features/documents/reviewText'
import { ApiError } from '@/lib/api'

import type { AgentToolCall, StopReason, ToolCallStatus } from './agentsApi'

export const EXAMPLE_PROMPTS = [
  'How much rent is overdue on PROP-002?',
  'What approved documents does PROP-001 have, and when do they end?',
  'Prepare a payment reminder draft for PROP-002.',
]

const TOOL_LABELS: Record<string, string> = {
  get_property_details: 'Looked up property details',
  get_approved_facts: 'Read approved facts',
  get_overdue_status: 'Checked overdue rent',
  search_documents: 'Searched the documents',
  prepare_reminder_draft: 'Prepared a reminder draft',
}

const ERROR_TEXT: Record<string, string> = {
  UNKNOWN_TOOL: 'The agent asked for a tool that does not exist. It was refused.',
  FORBIDDEN: 'Your role is not allowed to use this tool. It was refused.',
  BAD_ARGUMENTS: 'The agent sent arguments the tool could not accept. It was refused.',
  NOT_FOUND: 'No property with that code exists in your workspace.',
  NOTHING_OVERDUE: 'Nothing is overdue on this property, so no reminder was needed.',
  PROPERTY_NOT_ACTIVE: 'Only active properties can have a reminder draft.',
  WRITE_LIMIT: 'The limit on drafts for one message was reached.',
  SEARCH_UNAVAILABLE: 'Document search was not available.',
  OLLAMA_UNAVAILABLE: 'The local AI service could not be reached.',
  OLLAMA_TIMEOUT: 'The local AI service took too long.',
  UNEXPECTED: 'The tool failed unexpectedly.',
}

export const CALL_STATUS_TEXT: Record<ToolCallStatus, string> = {
  ok: 'OK',
  denied: 'Refused',
  invalid: 'Refused',
  error: 'Failed',
}

export const CALL_STATUS_CLASS: Record<ToolCallStatus, string> = {
  ok: 'bg-[#0DBD9E]/15 text-[#3FE0C2]',
  denied: 'bg-[#F97D0B]/20 text-[#FFA552]',
  invalid: 'bg-[#F97D0B]/20 text-[#FFA552]',
  error: 'bg-[#FF8A8A]/15 text-[#FF8A8A]',
}

// What to say about a reply that did not end with an ordinary answer.
export const STOP_LABEL: Record<StopReason, string | null> = {
  answered: null,
  step_limit: 'Stopped early: step limit reached',
  time_limit: 'Stopped early: time limit reached',
  context_limit: 'Stopped early: too much text to read at once',
  model_error: 'The AI model had a problem',
  empty_answer: 'The AI model gave no answer',
}

const MAX_ARGUMENT_CHARS = 120
const CONNECTION_ENDED =
  'The connection ended before the agent replied. It may still be working: this conversation will update when it finishes.'

export function toolLabel(name: string): string {
  return TOOL_LABELS[name] ?? `Tool: ${name}`
}

export function errorText(code: string): string {
  return ERROR_TEXT[code] ?? `The tool reported a problem (${code}).`
}

/** A short line describing what the agent asked the tool for. */
export function argumentsText(call: AgentToolCall): string {
  const parts: string[] = []
  for (const [key, value] of Object.entries(call.arguments)) {
    if (typeof value !== 'string' && typeof value !== 'number') continue
    const text = String(value)
    const shown = text.length > MAX_ARGUMENT_CHARS ? `${text.slice(0, MAX_ARGUMENT_CHARS)}…` : text
    if (key === 'property_code') parts.push(`Property ${shown}`)
    else if (key === 'query') parts.push(`Question: “${shown}”`)
    else parts.push(`${key}: ${shown}`)
  }
  return parts.join(' · ')
}

/** The recorded result minus its code: counts and flags only, never document text. */
export function resultPairs(call: AgentToolCall): Record<string, unknown> {
  return Object.fromEntries(Object.entries(call.result_summary).filter(([key]) => key !== 'code'))
}

export function sendErrorText(error: unknown): string {
  return error instanceof ApiError ? errorMessage(error) : CONNECTION_ENDED
}