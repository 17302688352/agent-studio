import type { components, paths } from '@agent-studio/sdk/openapi'

export type TokenUsage = components['schemas']['TokenUsage']
type StreamRequest = paths['/api/chat/stream']['post']['requestBody']['content']['application/json']

export interface ReplyDelta {
  type: 'delta'
  content: string
}

export interface ReplyDone {
  type: 'done'
  model: string
  finish_reason: string
  usage: TokenUsage | null
}

export interface ReplyError {
  type: 'error'
  code: string
  message: string
}

export type ReplyEvent = ReplyDelta | ReplyDone | ReplyError

function isUsage(value: unknown): value is TokenUsage {
  if (!value || typeof value !== 'object') return false
  return ['prompt_tokens', 'completion_tokens', 'total_tokens'].every(key => {
    const n = (value as Record<string, unknown>)[key]
    return typeof n === 'number' && Number.isSafeInteger(n) && n >= 0
  })
}

function parseSSEFrame(frame: string): ReplyEvent | null {
  let eventType = ''
  const dataLines: string[] = []
  for (const line of frame.split(/\r?\n/)) {
    if (line.startsWith('event:')) eventType = line.slice(6).trim()
    if (line.startsWith('data:')) dataLines.push(line.slice(5).replace(/^ /, ''))
  }

  if (eventType !== 'delta' && eventType !== 'done' && eventType !== 'error') return null

  let data: unknown
  try {
    data = JSON.parse(dataLines.join('\n'))
  } catch {
    throw new Error('无法解析模型事件')
  }
  if (!data || typeof data !== 'object') throw new Error('模型事件格式异常')

  if (eventType === 'error') {
    const { code, message } = data as Record<string, unknown>
    if (
      typeof code !== 'string' || !/^MODEL_[A-Z_]+$/.test(code) ||
      typeof message !== 'string' || !message.trim()
    ) {
      throw new Error('模型生成中断，请稍后重试')
    }
    return { type: 'error', code, message }
  }

  if (eventType === 'delta') {
    if (!('content' in data) || typeof data.content !== 'string') throw new Error('正文格式异常')
    return { type: 'delta', content: data.content }
  }

  const { model, finish_reason, usage = null } = data as Record<string, unknown>
  if (typeof model !== 'string' || !model || typeof finish_reason !== 'string' || !finish_reason) {
    throw new Error('缺少模型名称或结束原因')
  }
  if (usage !== null && !isUsage(usage)) throw new Error('Token 用量格式异常')
  return { type: 'done', model, finish_reason, usage }
}

export async function* streamChat(
  question: string,
  signal?: AbortSignal,
): AsyncGenerator<ReplyEvent> {
  const response = await fetch('/api/chat/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({ question } satisfies StreamRequest),
    signal,
  })

  const type = response.headers.get('content-type')?.split(';')[0]?.trim().toLowerCase()
  if (!response.ok || type !== 'text/event-stream' || !response.body) {
    await response.body?.cancel()
    if (response.status === 422) throw new Error('请输入 1 至 2000 个字符的问题')
    if (!response.ok) throw new Error('请求失败，HTTP ' + response.status)
    throw new Error('服务未返回 SSE 数据流')
  }

  const reader = response.body.pipeThrough(new TextDecoderStream('utf-8', { fatal: true })).getReader()
  let buffer = ''
  let ended = false
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) {
        ended = true
        throw new Error('连接意外中断，未收到结束事件')
      }
      buffer += value
      // 只消费完整事件。CRLF 和事件分隔符都可能被拆到下一次读取。
      let boundary
      while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
        const frame = buffer.slice(0, boundary.index)
        buffer = buffer.slice(boundary.index + boundary[0].length)
        const event = parseSSEFrame(frame)
        if (!event) continue
        yield event
        if (event.type !== 'delta') return
      }
    }
  } finally {
    if (!ended) await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}
