import { computed, onUnmounted, ref } from 'vue'
import { ApiError } from '@agent-studio/sdk/agents'
import {
  cancelTurn, createSession, createTurn, readTurns, subscribeTurn,
  type Session, type Turn,
} from '@agent-studio/sdk/runtime'

type Selection = Pick<Session, 'id' | 'agent_revision'>
export const maxReconnects = 3
export type Message = Turn & { firstText?: number; elapsed?: number }

export function isActive(turn?: Pick<Turn, 'status'>) {
  return turn?.status === 'pending' || turn?.status === 'running'
}

export function useConversation(agentId: string) {
  const selection = ref<Selection>()
  const turns = ref<Message[]>([])
  const last = computed(() => turns.value.at(-1))
  const busy = computed(() => isActive(last.value))
  const loading = ref(false)
  const stopping = ref(false)
  const reconnectAttempt = ref(0)
  const error = ref('')
  const recovery = ref<'retry' | 'sync' | 'reload' | 'resume'>()
  const input = ref('')
  const drafts = new Map<string, string>()
  const pending = new Map<string, { question: string; request_id: string }>()
  const storageKey = 'studio:session:' + agentId
  let scope = new AbortController()
  let subscription: AbortController | undefined
  let cursor = 0
  let started = 0
  let timer: ReturnType<typeof setTimeout> | undefined

  function clearError() {
    error.value = ''
    recovery.value = undefined
  }

  function disconnect() {
    clearTimeout(timer)
    subscription?.abort()
    reconnectAttempt.value = 0
  }

  function select(session?: Selection) {
    scope.abort()
    scope = new AbortController()
    disconnect()
    clearError()
    stopping.value = loading.value = false
    turns.value = []
    cursor = started = 0
    remember(session)
  }

  function remember(session?: Selection) {
    selection.value = session
    // 仅保存当前标签页的会话指针，正文始终从服务端读取。
    try {
      if (session) sessionStorage.setItem(storageKey, JSON.stringify([session.id, session.agent_revision]))
      else sessionStorage.removeItem(storageKey)
    } catch { /* 浏览器禁用存储时仍可使用历史列表 */ }
  }

  // 重连沿用当前 Turn 和最后消费的事件序号，收到新事件才重置重试次数。
  async function listen(attempt = 0) {
    const turn = last.value
    if (!turn || !isActive(turn)) return
    disconnect()
    subscription = new AbortController()
    const { signal } = subscription
    reconnectAttempt.value = attempt
    try {
      for await (const event of subscribeTurn(agentId, turn, cursor, signal)) {
        if (signal.aborted) return
        cursor = event.id
        reconnectAttempt.value = 0
        attempt = 0
        // 同一节点的开始和结束共用 key，断线补读也沿用原有顺序。
        if (event.type === 'step') {
          const steps = turn.steps ??= []
          const index = steps.findIndex(step => step.key === event.step.key)
          if (index === -1) steps.push(event.step)
          else steps[index] = event.step
          if (event.step.state === 'tools' || event.step.state === 'limit') {
            turn.answer = null
            turn.firstText = undefined
          }
          continue
        }
        if (event.type === 'delta') {
          if (!turn.answer && started) turn.firstText = Math.round(performance.now() - started)
          turn.answer = (turn.answer ?? '') + event.content
          continue
        }
        turn.status = event.status
        turn.result = event.result
        turn.error_code = event.error_code
        turn.elapsed = started ? performance.now() - started : Math.max(0, Date.now() - Date.parse(turn.created_at))
        clearError()
        return
      }
    } catch (cause) {
      if (signal.aborted) return
      if (cause instanceof ApiError && cause.status === 404) {
        reconnectAttempt.value = 0
        error.value = '找不到本轮记录，请重新加载会话。'
        recovery.value = 'reload'
        return
      }
      if (attempt < maxReconnects) {
        reconnectAttempt.value = attempt + 1
        timer = setTimeout(() => void listen(attempt + 1), 600 * 2 ** attempt)
        return
      }
      reconnectAttempt.value = 0
      error.value = '连接已断开，任务可能仍在继续。'
      recovery.value = 'resume'
    }
  }

  function resume() {
    clearError()
    void listen(1)
  }

  async function open(session?: Selection) {
    const previous = selection.value?.id ?? ''
    drafts.set(previous, input.value)
    select(session)
    input.value = drafts.get(session?.id ?? '') ?? ''
    if (!session) return
    const { signal } = scope
    loading.value = true
    try {
      const data = await readTurns(agentId, session.id, signal)
      if (signal.aborted) return
      turns.value = data
      const retry = pending.get(session.id)
      if (retry && data.some(turn => turn.request_id === retry.request_id)) {
        pending.delete(session.id)
        if (input.value.trim() === retry.question) input.value = ''
      }
      if (busy.value) void listen()
    } catch (cause) {
      if (signal.aborted) return
      if (cause instanceof ApiError && cause.status === 404) {
        select()
        error.value = '原会话已不可用，可以开始新对话。'
      } else {
        error.value = '会话加载失败，请检查网络。'
        recovery.value = 'reload'
      }
    } finally {
      if (!signal.aborted) loading.value = false
    }
  }

  async function send(revision: number) {
    clearError()
    const question = input.value.trim()
    if (selection.value?.agent_revision !== revision) select()
    const { signal } = scope
    try {
      let session = selection.value
      if (!session) {
        session = await createSession(agentId, revision, signal)
        if (signal.aborted) return
        // 新建后沿用发送中的 signal，避免切换时旧响应写入新会话。
        remember(session)
        drafts.delete('')
      }
      const id = session.id
      const retry = pending.get(id)
      const body = retry?.question === question ? retry : { question, request_id: crypto.randomUUID() }
      pending.set(id, body)
      started = performance.now()
      const turn = await createTurn(agentId, id, body, signal)
      if (signal.aborted) return
      pending.delete(id)
      input.value = ''
      cursor = 0
      if (turn.turn_no !== turns.value.length + 1 || !isActive(turn)) {
        await open(selection.value)
        return
      }
      turns.value.push({ ...turn, result: null, steps: [] })
      void listen()
    } catch (cause) {
      if (signal.aborted) return
      if (cause instanceof ApiError && cause.status === 409) {
        if (selection.value) await open(selection.value)
        if (busy.value) return
        recovery.value = 'sync'
        error.value = '会话或草稿有更新，请同步配置后再发送。'
      } else {
        recovery.value = 'retry'
        error.value = cause instanceof ApiError ? cause.message : '发送未确认，重试将复用同一请求。'
      }
    }
  }

  async function stop() {
    const turn = last.value
    if (!turn || !busy.value || stopping.value) return
    stopping.value = true
    const { signal } = scope
    try {
      const result = await cancelTurn(agentId, turn, signal)
      if (signal.aborted || last.value !== turn || !busy.value) return
      disconnect()
      clearError()
      if (result.status === 'completed') {
        await open(selection.value)
      } else {
        Object.assign(turn, result, { answer: turn.answer })
      }
    } catch {
      if (!signal.aborted && busy.value) error.value = '停止请求未确认，请重试。'
    } finally {
      if (!signal.aborted) stopping.value = false
    }
  }

  try {
    const [id, revision] = JSON.parse(sessionStorage.getItem(storageKey) ?? '[]')
    if (typeof id === 'string' && Number.isInteger(revision)) void open({ id, agent_revision: revision })
  } catch { /* 没有可恢复的会话 */ }

  onUnmounted(() => {
    scope.abort()
    disconnect()
  })
  return { selection, turns, last, busy, loading, stopping, reconnectAttempt, error, recovery,
    input, open, send, stop, resume, clearError }
}
