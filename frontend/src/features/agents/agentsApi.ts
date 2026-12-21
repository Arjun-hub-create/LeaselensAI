import { api } from '@/lib/api'

export type SessionStatus = 'active' | 'working' | 'closed'
export type ToolCallStatus = 'ok' | 'denied' | 'invalid' | 'error'
export type StopReason =
  | 'answered'
  | 'step_limit'
  | 'time_limit'
  | 'context_limit'
  | 'model_error'
  | 'empty_answer'

export type AgentSessionItem = {
  id: string
  title: string | null
  status: SessionStatus
  created_at: string
  updated_at: string
}

export type AgentSessionList = {
  items: AgentSessionItem[]
  total: number
  limit: number
  offset: number
}

export type AgentToolCall = {
  id: string
  tool_name: string
  status: ToolCallStatus
  error_code: string | null
  arguments: Record<string, unknown>
  result_summary: Record<string, unknown>
  approval_request_id: string | null
  started_at: string
  finished_at: string
  duration_ms: number
}

export type AgentChatMessage = {
  id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
  stop_reason: StopReason | null
  model_calls: number | null
  tool_call_count: number | null
  latency_ms: number | null
  chat_model: string | null
  tool_calls: AgentToolCall[] // on the agent's reply: the calls made to produce it
}

export type AgentSessionDetail = {
  session: AgentSessionItem
  messages: AgentChatMessage[]
}

export type AgentTurn = {
  user_message: AgentChatMessage
  assistant_message: AgentChatMessage
}

// The same limits the server enforces. The server repeats them and decides.
export const MIN_MESSAGE_CHARS = 3
export const MAX_MESSAGE_CHARS = 2000

export function createAgentSession(): Promise<AgentSessionItem> {
  return api<AgentSessionItem>('/agents/sessions', { method: 'POST' })
}

export function fetchAgentSessions(limit: number): Promise<AgentSessionList> {
  return api<AgentSessionList>(`/agents/sessions?limit=${limit}`)
}

export function fetchAgentSession(sessionId: string): Promise<AgentSessionDetail> {
  return api<AgentSessionDetail>(`/agents/sessions/${sessionId}`)
}

export function sendAgentMessage(sessionId: string, content: string): Promise<AgentTurn> {
  return api<AgentTurn>(`/agents/sessions/${sessionId}/messages`, {
    method: 'POST',
    body: { content },
  })
}