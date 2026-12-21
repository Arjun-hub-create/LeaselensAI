import { describe, expect, it } from 'vitest'

import type { AuditEvent } from './auditApi'
import { otherDetails, reasonText, resourceLink, sentence } from './auditText'

function event(overrides: Partial<AuditEvent> = {}): AuditEvent {
  return {
    id: 'ev1',
    created_at: '2026-12-01T09:00:00Z',
    actor_name: 'Priya',
    actor_role: 'reviewer',
    action: 'approval.decide',
    resource_type: 'approvals',
    resource_id: 'r1',
    outcome: 'ok',
    status_code: 200,
    details: {},
    ...overrides,
  }
}

describe('sentence', () => {
  it('describes success, refusal and failure in plain words', () => {
    expect(sentence(event())).toBe('Priya decided on an approval request')
    expect(sentence(event({ outcome: 'denied' }))).toBe('Priya was not allowed to decide on an approval request')
    expect(sentence(event({ outcome: 'failed' }))).toBe(
      'Priya tried to decide on an approval request, but it did not work',
    )
  })

  it('does not invent a person when nobody was signed in', () => {
    expect(sentence(event({ actor_name: null, outcome: 'denied', action: 'property.create' }))).toBe(
      'Someone who was not signed in was not allowed to create a property',
    )
  })

  it('treats a failed sign-in as an event with no actor', () => {
    expect(sentence(event({ action: 'auth.login_failed', actor_name: null, outcome: 'denied' }))).toBe(
      'A sign-in attempt failed',
    )
  })

  it('shows an unfamiliar action by its name', () => {
    expect(sentence(event({ action: 'weird.thing' }))).toBe('Priya: weird.thing')
  })
})

describe('resourceLink', () => {
  it('links to the pages that exist', () => {
    expect(resourceLink('properties', 'p1')).toBe('/properties/p1')
    expect(resourceLink('documents', 'd1')).toBe('/documents/d1/review')
    expect(resourceLink('approvals', 'a1')).toBe('/approvals')
  })

  it('does not link to private or unknown things, or when there is no id', () => {
    expect(resourceLink('agents', 's1')).toBeNull()
    expect(resourceLink('mystery', 'x')).toBeNull()
    expect(resourceLink(null, 'x')).toBeNull()
    expect(resourceLink('properties', null)).toBeNull()
  })
})

describe('reasonText and otherDetails', () => {
  it('explains known reasons and shows an unknown one as it is', () => {
    expect(reasonText({ reason: 'bad_password' })).toBe('Wrong password')
    expect(reasonText({ reason: 'inactive_account' })).toBe('The account is switched off')
    expect(reasonText({ reason: 'custom' })).toBe('custom')
  })

  it('returns nothing when there is no text reason', () => {
    expect(reasonText({})).toBeNull()
    expect(reasonText({ reason: 5 })).toBeNull()
  })

  it('lists the other details without the reason', () => {
    expect(otherDetails({ reason: 'x', count: 2 })).toEqual({ count: 2 })
  })
})
