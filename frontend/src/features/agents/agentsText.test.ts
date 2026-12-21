import { describe, expect, it } from 'vitest'

import { makeApiError } from '@/test/apiError'

import type { AgentToolCall } from './agentsApi'
import { argumentsText, errorText, resultPairs, sendErrorText, STOP_LABEL, toolLabel } from './agentsText'

function call(overrides: Partial<AgentToolCall> = {}): AgentToolCall {
  return {
    id: 'c1',
    tool_name: 'get_overdue_status',
    status: 'ok',
    error_code: null,
    arguments: { property_code: 'PROP-002' },
    result_summary: { code: 'ok', any_overdue: true, currencies: 1 },
    approval_request_id: null,
    started_at: '2026-12-01T09:00:00Z',
    finished_at: '2026-12-01T09:00:01Z',
    duration_ms: 1000,
    ...overrides,
  }
}

describe('toolLabel and errorText', () => {
  it('names each known tool in plain words', () => {
    expect(toolLabel('get_overdue_status')).toBe('Checked overdue rent')
    expect(toolLabel('prepare_reminder_draft')).toBe('Prepared a reminder draft')
  })

  it('shows an unknown tool name as it is, marked as a tool', () => {
    expect(toolLabel('send_email')).toBe('Tool: send_email')
  })

  it('explains known problem codes and mentions unknown ones by code', () => {
    expect(errorText('UNKNOWN_TOOL')).toContain('does not exist')
    expect(errorText('NOT_FOUND')).toContain('No property')
    expect(errorText('SOMETHING_NEW')).toContain('SOMETHING_NEW')
  })
})

describe('argumentsText', () => {
  it('describes a property lookup and a document search', () => {
    expect(argumentsText(call())).toBe('Property PROP-002')
    expect(argumentsText(call({ arguments: { query: 'insurance expiry', property_code: 'PROP-001' } }))).toBe(
      'Question: “insurance expiry” · Property PROP-001',
    )
  })

  it('cuts a very long question short', () => {
    const text = argumentsText(call({ arguments: { query: 'x'.repeat(500) } }))

    expect(text.length).toBeLessThan(200)
    expect(text).toContain('…')
  })

  it('skips arguments that are not plain text or numbers', () => {
    expect(argumentsText(call({ arguments: { nested: { a: 1 }, flag: true, list: [1] } }))).toBe('')
    expect(argumentsText(call({ arguments: { limit: 5 } }))).toBe('limit: 5')
  })
})

describe('resultPairs', () => {
  it('drops the code and keeps the counts', () => {
    expect(resultPairs(call())).toEqual({ any_overdue: true, currencies: 1 })
  })
})

describe('STOP_LABEL', () => {
  it('has no label for an ordinary answer and one for every early stop', () => {
    expect(STOP_LABEL.answered).toBeNull()
    for (const reason of ['step_limit', 'time_limit', 'context_limit', 'model_error', 'empty_answer'] as const) {
      expect(STOP_LABEL[reason]).toBeTruthy()
    }
  })
})

describe('sendErrorText', () => {
  it('shows the server message for a server error', async () => {
    const error = await makeApiError(409, 'The agent is still working on your previous message.')

    expect(sendErrorText(error)).toBe('The agent is still working on your previous message.')
  })

  it('says the connection ended, and the agent may still be working, for anything else', () => {
    const text = sendErrorText(new TypeError('Failed to fetch'))

    expect(text).toContain('connection ended')
    expect(text).toContain('may still be working')
  })
})
