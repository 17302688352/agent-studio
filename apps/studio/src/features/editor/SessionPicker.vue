<script setup lang="ts">
import { nextTick, onUnmounted, ref } from 'vue'
import { Check, History, SquarePen } from '@lucide/vue'
import { listSessions, type Session } from '@agent-studio/sdk/runtime'

const props = defineProps<{ agent: string; current?: string; disabled: boolean }>()
const emit = defineEmits<{ select: [session?: Session] }>()
const panel = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()
const expanded = ref(false)
const sessions = ref<Session[]>([])
const loading = ref(false)
const failed = ref(false)
const page = ref(0)
const more = ref(false)
let request: AbortController | undefined
const date = new Intl.DateTimeFormat('zh-CN', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })

async function load() {
  request?.abort()
  request = new AbortController()
  const { signal } = request
  failed.value = false
  loading.value = true
  try {
    const data = await listSessions(props.agent, page.value + 1, signal)
    if (signal.aborted) return
    sessions.value.push(...data.items.filter(row => !sessions.value.some(s => s.id === row.id)))
    page.value = data.page
    more.value = data.page * data.page_size < data.total
  } catch {
    if (!signal.aborted) failed.value = true
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

function outside(event: Event) {
  if (!panel.value?.contains(event.target as Node)) close()
}

function close() {
  expanded.value = false
  request?.abort()
  document.removeEventListener('pointerdown', outside)
  document.removeEventListener('focusin', outside)
}

function toggle() {
  if (expanded.value) return close()
  expanded.value = true
  sessions.value = []
  page.value = 0
  more.value = false
  document.addEventListener('pointerdown', outside)
  document.addEventListener('focusin', outside)
  void load()
}

function choose(session?: Session) {
  close()
  emit('select', session)
}

function escape() {
  close()
  void nextTick(() => trigger.value?.focus())
}

onUnmounted(close)
</script>

<template>
  <div ref="panel" class="session-picker push" @keydown.esc.stop="escape">
    <button ref="trigger" title="历史会话" aria-label="历史会话" :aria-expanded="expanded" :disabled="disabled" @click="toggle">
      <History /><span>历史</span>
    </button>
    <button title="新对话" aria-label="新对话" :disabled="disabled" @click="choose()">
      <SquarePen /><span>新对话</span>
    </button>
    <section v-if="expanded" class="session-menu" aria-label="历史会话列表">
      <h3>历史会话</h3>
      <div class="sessions">
        <button v-for="session in sessions" :key="session.id" class="session" :aria-current="session.id === current"
          :disabled="disabled" @click="choose(session)">
          <span>
            <strong>{{ session.title || '空白对话' }}</strong>
            <small>{{ date.format(new Date(session.created_at)) }} · r{{ session.agent_revision }}
              <em v-if="session.active">生成中</em>
            </small>
          </span>
          <Check v-if="session.id === current" />
        </button>
        <p v-if="loading" role="status">读取中…</p>
        <button v-else-if="failed" class="more" @click="load">加载失败，点击重试</button>
        <p v-else-if="!sessions.length">还没有对话，发送问题后会保存在这里。</p>
        <button v-else-if="more" class="more" @click="load">加载更多</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.session-picker { display: flex; gap: 2px; align-items: center }
.session-picker > button { padding: 8px 9px; font-size: 13px; gap: 6px; border-radius: 10px; color: var(--secondary); white-space: nowrap }
.session-picker > button:is(:hover, [aria-expanded=true]) { color: var(--ink); background: #0000000a }
.session-picker > button:disabled { opacity: .5 }
.session-menu {
  position: absolute; right: 16px; top: 61px; width: min(330px, calc(100% - 32px)); z-index: 4;
  max-height: calc(100% - 78px); display: flex; flex-direction: column; padding: 7px; background: white;
  border-radius: 17px; box-shadow: 0 10px 40px #1b233118, 0 1px 5px #1b233110;
}
.sessions { overflow: auto; overscroll-behavior: contain; scrollbar-width: thin }
h3 { color: var(--muted); margin: 7px 12px; font-size: 12px; font-weight: 500 }
.session { display: flex; width: 100%; padding: 10px 12px; gap: 12px; justify-content: space-between; border-radius: 11px; text-align: left }
.session[aria-current=true] { background: var(--canvas) }
.session:hover { background: #efefee }
.session > span { min-width: 0 }
strong { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-weight: 500 }
small { display: block; font-size: 12px; margin-top: 4px; color: var(--muted) }
em { color: #217852; font-style: normal; margin-left: 6px }
.session-menu p, .more { font-size: 13px; color: var(--secondary); text-align: center; padding: 15px 6px; width: 100% }
@container (max-width: 465px) {
  .session-picker > button { padding: 8px }
  .session-picker > button span { display: none }
  .session-menu { right: 10px; top: 52px; width: min(330px, calc(100% - 20px)) }
}
</style>
