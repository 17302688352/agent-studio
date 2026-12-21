<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, version, watch } from 'vue'
import { Button as TButton } from 'tdesign-vue-next'
import 'tdesign-vue-next/es/button/style/index.css'
import {
  Activity, ArrowUp, ArrowUpRight, BookOpen, Check, CircleAlert, CodeXml, Copy,
  Lightbulb, MessageSquareText, PenLine, Radio, RotateCcw, Server, Square,
  SquareTerminal, Trash2, X,
} from '@lucide/vue'
import RunDetails from './RunDetails.vue'
import SignalArt from './SignalArt.vue'
import { useDebugRun } from './use-debug-run'
import './studio.css'

const { phase, busy, question, answer, events, fragments, elapsed, firstText, result, error, run, reset, stop } = useDebugRun()
const examples = [
  { icon: Lightbulb, label: '概念解释', prompt: '请用两句话解释 AI Agent 和普通聊天机器人的区别。' },
  { icon: CodeXml, label: '代码生成', prompt: '请用 TypeScript 写一个简单的防抖函数，并解释它的原理。' },
  { icon: PenLine, label: '创意写作', prompt: '为一款 AI 助手写三句简短、有温度的产品介绍。' },
]
const mode = import.meta.env.MODE
const address = location.origin
const docsUrl = import.meta.env.DEV ? 'http://127.0.0.1:8200/docs' : '/docs'
const input = ref<HTMLTextAreaElement>()
const history = ref<HTMLElement>()
const environment = ref<HTMLDialogElement>()
const draft = ref('')
const tab = ref<'chat' | 'events'>('chat')
const detailsOpen = ref(false)
const copied = ref('')
const connection = ref<'checking' | 'online' | 'offline'>('checking')
const charCount = computed(() => [...draft.value].length)
const canSend = computed(() => draft.value.trim() !== '' && charCount.value <= 2000)
const nearBottom = ref(true)
let feedbackTimer: number | undefined

async function checkConnection() {
  connection.value = 'checking'
  try {
    const response = await fetch('/health', { cache: 'no-store', signal: AbortSignal.timeout(4000) })
    connection.value = response.ok && (await response.json()).status === 'ok' ? 'online' : 'offline'
  } catch {
    connection.value = 'offline'
  }
}

function edit(text: string) {
  draft.value = text
  input.value?.focus()
}

async function submit() {
  if (busy.value || !canSend.value) return
  const text = draft.value
  nearBottom.value = true
  draft.value = ''
  copied.value = ''
  await run(text)
  if (phase.value === 'error') void checkConnection()
}

function onKeydown(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229 || event.shiftKey) return
  event.preventDefault()
  void submit()
}

function clear() {
  reset()
  tab.value = 'chat'
  copied.value = ''
  edit('')
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    copied.value = '已复制'
  } catch {
    copied.value = '请手动选择并复制'
  }
  window.clearTimeout(feedbackTimer)
  feedbackTimer = window.setTimeout(() => { copied.value = '' }, 1800)
}

function trackScroll() {
  const el = history.value
  if (el) nearBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight < 64
}

watch([tab, () => events.value.length, phase], async ([view], [previous]) => {
  if (view !== previous) nearBottom.value = true
  if (!nearBottom.value) return
  await nextTick()
  if (history.value) history.value.scrollTop = history.value.scrollHeight
})

onMounted(checkConnection)
onUnmounted(() => window.clearTimeout(feedbackTimer))
</script>

<template>
  <header class="topbar">
    <div class="top-content">
      <div class="brand"><img src="./studio.svg" alt="" />Agent Studio</div>
      <span class="slash">/</span>
      <h1>模型调试</h1>
      <div class="utilities">
        <button class="health" :class="connection" title="重新检查 API 连接" @click="checkConnection">
          <i />{{ { checking: '检查中', online: 'API 在线', offline: 'API 离线' }[connection] }}
        </button>
        <a :href="docsUrl" target="_blank" rel="noopener" aria-label="打开接口文档">
          <BookOpen /><span>接口文档</span><ArrowUpRight class="external" />
        </a>
        <button class="env-button" title="运行环境" aria-label="运行环境" @click="environment?.showModal()"><Server /></button>
      </div>
    </div>
  </header>

  <main @keydown.esc="detailsOpen = false">
    <section class="conversation card" aria-label="模型调试">
      <header class="card-head">
        <div class="views">
          <button :aria-pressed="tab === 'chat'" @click="tab = 'chat'"><MessageSquareText />对话预览</button>
          <button :aria-pressed="tab === 'events'" @click="tab = 'events'"><SquareTerminal />事件流<span v-if="events.length" class="count">{{ events.length }}</span></button>
        </div>
        <div class="actions">
          <button class="clear" aria-label="清空对话" :disabled="busy || (!question && !draft)" @click="clear"><Trash2 /><span>清空</span></button>
          <button class="toggle-details" aria-label="运行详情" :aria-expanded="detailsOpen" @click="detailsOpen = !detailsOpen"><Activity /></button>
        </div>
      </header>

      <div ref="history" class="history" @scroll="trackScroll">
        <div v-if="tab === 'events'" class="events">
          <div v-if="!events.length" class="event-empty">
            <SquareTerminal /><h2>{{ busy ? '正在等待首个事件' : '暂无流式事件' }}</h2>
            <p>发送问题后，在这里查看每个 SSE 事件的内容与到达时间。</p>
          </div>
          <div v-for="({ at, event }, index) in events" :key="index" class="event-row">
            <time>+{{ at }} ms</time>
            <b :class="event.type">{{ event.type }}</b>
            <code>{{ JSON.stringify(event, (key, value) => key === 'type' ? undefined : value) }}</code>
          </div>
        </div>
        <div v-else-if="!question" class="welcome">
          <SignalArt />
          <h2>开始一次对话</h2>
          <p>输入问题或选择示例，实时查看模型的流式响应</p>
          <div class="examples">
            <button v-for="example in examples" :key="example.label" :title="example.prompt" @click="edit(example.prompt)">
              <component :is="example.icon" />{{ example.label }}<ArrowUpRight />
            </button>
          </div>
        </div>
        <div v-else class="messages">
          <div class="user-message">{{ question }}</div>
          <article>
            <div class="author"><img src="./studio.svg" alt="" />Agent Studio</div>
            <p v-if="busy && !answer" class="waiting"><i /><i /><i />正在等待模型响应</p>
            <div v-else class="answer" :class="{ writing: busy }">{{ answer }}</div>
            <p v-if="result?.finish_reason === 'length'" class="notice">回复已达到长度限制，内容可能不完整。</p>
            <div v-if="!busy" class="response-actions">
              <button v-if="answer" @click="copy(answer)"><Check v-if="copied === '已复制'" /><Copy v-else />{{ copied || '复制' }}</button>
              <button @click="edit(question)"><RotateCcw />重新编辑</button>
            </div>
          </article>
        </div>
        <p v-if="error" role="alert" class="notice problem"><CircleAlert />{{ error }}</p>
        <p v-else-if="phase === 'stopped'" role="status" class="notice">已停止接收</p>
      </div>

      <div class="compose-area">
        <form class="composer" @submit.prevent="submit">
          <textarea ref="input" v-model="draft" rows="2" aria-label="输入问题" placeholder="输入问题，开始调试…" @keydown.enter="onKeydown"></textarea>
          <div class="compose-tools">
            <span class="stream"><Radio />流式输出</span>
            <span class="single">单轮对话</span>
            <span class="limit" :class="{ over: charCount > 2000 }">{{ charCount }} / 2000</span>
            <TButton v-if="busy" key="stop" type="button" class="send" @click="stop"><Square fill="currentColor" />停止</TButton>
            <TButton v-else key="send" type="submit" class="send" :disabled="!canSend"><ArrowUp />发送</TButton>
          </div>
        </form>
        <div class="hint"><kbd>Enter</kbd> 发送 <span>·</span> <kbd>Shift + Enter</kbd> 换行</div>
      </div>
    </section>
    <div v-if="detailsOpen" aria-hidden="true" class="backdrop" @click="detailsOpen = false"></div>
    <RunDetails :class="{ opened: detailsOpen }" :phase="phase" :first-text="firstText"
      :fragments="fragments" :elapsed="elapsed" :result="result">
      <button class="close-details" aria-label="关闭运行详情" @click="detailsOpen = false"><X /></button>
    </RunDetails>
  </main>
  <dialog ref="environment" aria-labelledby="env-title">
    <header class="card-head">
      <h2 id="env-title">运行环境</h2>
      <button aria-label="关闭" @click="environment?.close()"><X /></button>
    </header>
    <dl>
      <dt>运行模式</dt><dd>{{ mode }}</dd>
      <dt>Vue 版本</dt><dd>{{ version }}</dd>
      <dt>访问地址</dt><dd>{{ address }}</dd>
    </dl>
  </dialog>
</template>
