import { computed, onUnmounted, ref, shallowRef } from 'vue'
import { DraftConflict, streamChat, type DebugTarget, type ReplyDone, type ReplyEvent } from './chat-stream'

type Phase = 'idle' | 'streaming' | 'complete' | 'stopped' | 'error'
type Entry = { at: number; event: ReplyEvent }

export function useDebugRun() {
  const phase = ref<Phase>('idle')
  const question = ref('')
  const answer = ref('')
  const result = shallowRef<ReplyDone | null>(null)
  const events = ref<Entry[]>([])
  const error = ref('')
  const revision = ref<number>()
  const conflict = ref(false)
  const elapsed = ref(0)
  const firstText = ref<number | null>(null)
  const busy = computed(() => phase.value === 'streaming')
  const hasTerminalEvent = computed(() => {
    const type = events.value.at(-1)?.event.type
    return type === 'done' || type === 'error'
  })
  const fragments = computed(() => events.value.length - (hasTerminalEvent.value ? 1 : 0))
  let controller: AbortController | null = null
  let timer: number | undefined

  function reset() {
    if (busy.value) return
    phase.value = 'idle'
    question.value = answer.value = error.value = ''
    revision.value = undefined
    conflict.value = false
    firstText.value = result.value = null
    elapsed.value = 0
    events.value = []
  }

  async function run(input: string, target?: DebugTarget) {
    if (busy.value || !input.trim() || [...input.trim()].length > 2000) return
    reset()
    question.value = input.trim()
    phase.value = 'streaming'
    const abort = new AbortController()
    controller = abort
    const start = performance.now()
    const now = () => Math.round(performance.now() - start)
    timer = window.setInterval(() => { elapsed.value = now() }, 80)
    try {
      const stream = streamChat(question.value, abort.signal, target, value => {
        if (!abort.signal.aborted) revision.value = value
      })
      for await (const event of stream) {
        if (abort.signal.aborted) break
        const at = now()
        events.value.push({ at, event })
        if (event.type === 'delta') {
          if (firstText.value === null && event.content.trim()) firstText.value = at
          answer.value += event.content
          continue
        }
        elapsed.value = at
        window.clearInterval(timer)
        if (event.type === 'error') {
          error.value = event.message
          phase.value = 'error'
        } else {
          result.value = event
          phase.value = 'complete'
        }
        break
      }
    } catch (cause) {
      if (!abort.signal.aborted) {
        phase.value = 'error'
        conflict.value = cause instanceof DraftConflict
        error.value = cause instanceof TypeError
          ? '连接中断或服务不可用，请检查后端连接'
          : cause instanceof Error ? cause.message : '生成失败，请稍后重试'
      }
    } finally {
      if (controller === abort) {
        window.clearInterval(timer)
        if (!hasTerminalEvent.value) elapsed.value = now()
        if (abort.signal.aborted) phase.value = 'stopped'
        controller = null
      }
    }
  }

  function stop() {
    controller?.abort()
  }

  onUnmounted(() => {
    window.clearInterval(timer)
    stop()
  })

  return { phase, busy, question, answer, events, fragments, elapsed, firstText, result, error, revision, conflict, run, reset, stop }
}
