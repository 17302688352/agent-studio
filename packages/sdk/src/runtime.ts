import type { components } from './openapi'
import { ApiError, requestJSON } from './http'
import { readFrames } from './sse'

type Schema = components['schemas']
export type Session = Schema['SessionSummary']
export type Turn = Schema['TurnHistoryItem']
export type RunStep = Schema['RunStep']
export type TurnEvent =
  | { id: number; type: 'step'; step: RunStep }
  | { id: number; type: 'delta'; content: string }
  | { id: number; type: 'terminal'; status: string; error_code: string | null; result: Turn['result'] }

const sessions = (agent: string) => '/api/agents/' + encodeURIComponent(agent) + '/sessions'
const turns = (agent: string, session: string) => sessions(agent) + '/' + encodeURIComponent(session) + '/turns'
const turnPath = (agent: string, turn: Schema['TurnRead']) => turns(agent, turn.session_id) + '/' + encodeURIComponent(turn.id)

export function listSessions(agent: string, page: number, signal?: AbortSignal) {
  return requestJSON<Schema['SessionPage']>(sessions(agent) + '?page_size=20&page=' + page, { signal })
}

export function createSession(agent: string, revision: number, signal: AbortSignal) {
  const body: Schema['SessionCreate'] = { revision }
  return requestJSON<Schema['SessionRead']>(sessions(agent), { method: 'POST', body, signal })
}

export async function readTurns(agent: string, session: string, signal: AbortSignal) {
  const items: Turn[] = []
  for (let page = 1; ; page++) {
    const data = await requestJSON<Schema['TurnPage']>(turns(agent, session) + '?page_size=100&page=' + page, { signal })
    items.push(...data.items)
    if (items.length >= data.total || !data.items.length) return items
  }
}

export function createTurn(agent: string, session: string, body: Schema['TurnCreate'], signal: AbortSignal) {
  return requestJSON<Schema['TurnRead']>(turns(agent, session), { method: 'POST', body, signal })
}

export function cancelTurn(agent: string, turn: Turn, signal: AbortSignal) {
  return requestJSON<Schema['TurnRead']>(turnPath(agent, turn) + '/cancel', { method: 'POST', signal })
}

function parseEvent(frame: string): TurnEvent | undefined {
  const fields = frame.split(/\r?\n/)
  const field = (name: string) => fields.find(line => line.startsWith(name + ':'))?.slice(name.length + 1).trim()
  const type = field('event')
  if (type !== 'terminal' && type !== 'delta' && type !== 'step') return
  const id = Number(field('id'))
  if (!Number.isSafeInteger(id) || id < 1) throw new Error('事件序号无效')
  const payload = JSON.parse(fields.filter(s => s.startsWith('data:')).map(s => s.slice(5)).join('\n'))
  if (type === 'step' && typeof payload?.key === 'string' && typeof payload.name === 'string'
    && ['model', 'tool'].includes(payload.kind) && Number.isSafeInteger(payload.iteration)
    && ['running', 'tools', 'answer', 'limit', 'success', 'error'].includes(payload.state)) {
    return { type, id, step: payload }
  }
  if (type === 'delta' && typeof payload?.content === 'string') return { type, id, content: payload.content }
  if (type === 'terminal' && ['completed', 'failed', 'cancelled', 'timed_out', 'interrupted'].includes(payload?.status)) {
    return { type, id, status: payload.status, error_code: payload.error_code ?? null, result: payload.result ?? null }
  }
  throw new Error('无法识别任务事件')
}

export async function* subscribeTurn(agent: string, turn: Turn, after: number, signal: AbortSignal) {
  const response = await fetch(turnPath(agent, turn) + '/events?after=' + after, {
    signal, headers: { Accept: 'text/event-stream' },
  })
  if (!response.ok || !response.body || !response.headers.get('content-type')?.startsWith('text/event-stream')) {
    await response.body?.cancel()
    throw new ApiError(response.status, '无法订阅任务')
  }
  for await (const frame of readFrames(response.body)) {
    const event = parseEvent(frame)
    if (!event || event.id <= after) continue
    after = event.id
    yield event
    if (event.type === 'terminal') return
  }
  throw new Error('未收到任务终态')
}
