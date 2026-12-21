import type { AuditEvent, AuditOutcome } from './auditApi'

type Phrase = { done: string; tried: string }

const PHRASES: Record<string, Phrase> = {
  'auth.login': { done: 'signed in', tried: 'sign in' },
  'auth.logout': { done: 'signed out', tried: 'sign out' },
  'property.create': { done: 'created a property', tried: 'create a property' },
  'property.update': { done: 'changed a property', tried: 'change a property' },
  'ledger.add_entry': { done: 'added a ledger entry', tried: 'add a ledger entry' },
  'document.upload': { done: 'uploaded a document', tried: 'upload a document' },
  'document.set_property': {
    done: 'chose the property for a document',
    tried: 'choose the property for a document',
  },
  'document.field_decision': {
    done: 'decided on an extracted field',
    tried: 'decide on an extracted field',
  },
  'document.approve': { done: 'approved a document', tried: 'approve a document' },
  'document.reject': { done: 'rejected a document', tried: 'reject a document' },
  'knowledge.ask': { done: 'asked the Assistant a question', tried: 'ask the Assistant a question' },
  'workflow.run': { done: 'started a workflow', tried: 'start a workflow' },
  'approval.decide': {
    done: 'decided on an approval request',
    tried: 'decide on an approval request',
  },
  'agent.session_create': {
    done: 'started an agent conversation',
    tried: 'start an agent conversation',
  },
  'agent.message': { done: 'sent a message to the agent', tried: 'send a message to the agent' },
}

export const AREA_CHOICES: [value: string, label: string][] = [
  ['', 'All activity'],
  ['auth.', 'Sign-ins'],
  ['property.', 'Properties'],
  ['ledger.', 'Ledger'],
  ['document.', 'Documents'],
  ['knowledge.', 'Assistant'],
  ['workflow.', 'Workflows'],
  ['approval.', 'Approvals'],
  ['agent.', 'Agent'],
]

export const OUTCOME_CHOICES: [value: 'all' | AuditOutcome, label: string][] = [
  ['all', 'Any outcome'],
  ['ok', 'Succeeded'],
  ['denied', 'Refused'],
  ['failed', 'Failed'],
]

export const OUTCOME_TEXT: Record<AuditOutcome, string> = {
  ok: 'Succeeded',
  denied: 'Refused',
  failed: 'Failed',
}

export const OUTCOME_CLASS: Record<AuditOutcome, string> = {
  ok: 'bg-[#0DBD9E]/15 text-[#3FE0C2]',
  denied: 'bg-[#F97D0B]/20 text-[#FFA552]',
  failed: 'bg-[#FF8A8A]/15 text-[#FF8A8A]',
}

const REASON_TEXT: Record<string, string> = {
  bad_password: 'Wrong password',
  inactive_account: 'The account is switched off',
}

export function actorText(event: AuditEvent): string {
  return event.actor_name ?? 'Someone who was not signed in'
}

export function sentence(event: AuditEvent): string {
  if (event.action === 'auth.login_failed') return 'A sign-in attempt failed'
  const who = actorText(event)
  const phrase = PHRASES[event.action]
  if (phrase === undefined) return `${who}: ${event.action}`
  if (event.outcome === 'ok') return `${who} ${phrase.done}`
  if (event.outcome === 'denied') return `${who} was not allowed to ${phrase.tried}`
  return `${who} tried to ${phrase.tried}, but it did not work`
}

export function resourceLink(type: string | null, id: string | null): string | null {
  if (type === null || id === null) return null
  switch (type) {
    case 'properties':
      return `/properties/${id}`
    case 'documents':
      return `/documents/${id}/review`
    case 'approvals':
      return '/approvals'
    default:
      return null
  }
}

export function reasonText(details: Record<string, unknown>): string | null {
  const reason = details.reason
  if (typeof reason !== 'string') return null
  return REASON_TEXT[reason] ?? reason
}

export function otherDetails(details: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(Object.entries(details).filter(([key]) => key !== 'reason'))
}
