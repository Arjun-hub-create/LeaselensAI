import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { renderWithProviders } from '@/test/render'

import type { AgentToolCall } from './agentsApi'
import { ToolTrail } from './ToolTrail'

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
    finished_at: '2026-12-01T09:00:00Z',
    duration_ms: 120,
    ...overrides,
  }
}

describe('ToolTrail', () => {
  it('says so when no tools were used', () => {
    renderWithProviders(<ToolTrail calls={[]} />)

    expect(screen.getByText('No tools were used for this answer.')).toBeInTheDocument()
  })

  it('shows each step with its name, arguments, status, duration and recorded counts', () => {
    renderWithProviders(<ToolTrail calls={[call()]} />)

    expect(screen.getByText('1. Checked overdue rent')).toBeInTheDocument()
    expect(screen.getByText('Property PROP-002')).toBeInTheDocument()
    expect(screen.getByText('OK')).toBeInTheDocument()
    expect(screen.getByText('120 ms')).toBeInTheDocument()
    expect(screen.getByText('Any overdue:')).toBeInTheDocument()
    expect(screen.getByText('yes')).toBeInTheDocument()
    expect(screen.queryByText(/^Code:/)).not.toBeInTheDocument()
  })

  it('numbers the steps in order', () => {
    renderWithProviders(
      <ToolTrail
        calls={[call({ id: 'a' }), call({ id: 'b', tool_name: 'prepare_reminder_draft' })]}
      />,
    )

    expect(screen.getByText('1. Checked overdue rent')).toBeInTheDocument()
    expect(screen.getByText('2. Prepared a reminder draft')).toBeInTheDocument()
  })

  it('shows a refused step with the reason in plain words', () => {
    renderWithProviders(
      <ToolTrail
        calls={[call({ tool_name: 'send_email', status: 'invalid', error_code: 'UNKNOWN_TOOL', result_summary: {} })]}
      />,
    )

    expect(screen.getByText('Refused')).toBeInTheDocument()
    expect(screen.getByText(/asked for a tool that does not exist/)).toBeInTheDocument()
  })

  it('links a prepared draft to the Approvals page', () => {
    renderWithProviders(
      <ToolTrail calls={[call({ tool_name: 'prepare_reminder_draft', approval_request_id: 'ap1' })]} />,
    )

    const link = screen.getByRole('link', { name: 'See the draft on the Approvals page' })
    expect(link).toHaveAttribute('href', '/approvals')
  })

  it('shows a hostile tool name as plain text and never as HTML', () => {
    const { container } = renderWithProviders(
      <ToolTrail calls={[call({ tool_name: '<img src=x onerror=alert(1)>' })]} />,
    )

    expect(screen.getByText('1. Tool: <img src=x onerror=alert(1)>')).toBeInTheDocument()
    expect(container.querySelector('img')).toBeNull()
  })
})
