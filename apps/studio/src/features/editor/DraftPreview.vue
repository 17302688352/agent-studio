<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import {
  ArrowDown, ArrowUp, BookOpen, Braces, Check, ChevronDown, Copy, MessageCircle, PenLine,
  RotateCcw, Square, WifiOff,
} from '@lucide/vue'
import type { Agent, Draft } from '@agent-studio/sdk/agents'
import type { Skill } from '@agent-studio/sdk/skills'
import SessionPicker from './SessionPicker.vue'
import { isActive, maxReconnects, useConversation, type Message } from './useConversation'
import { coverFor } from '../agents/cover'
import DebugReply from './DebugReply.vue'
import { useCopy } from './useCopy'

const props = defineProps<{
  agent: Agent
  config: Draft
  skills: Skill[]
  modelName?: string
  ready: boolean
  dirty: boolean
  saving: boolean
  canSave: boolean
  save: () => Promise<boolean>
  syncDraft: () => Promise<boolean>
}>()
defineEmits<{ configure: [] }>()
const code = ref(false)
const json = computed(() => JSON.stringify({ revision: props.agent.revision, draft: props.config }, null, 2))
const { copy, feedback } = useCopy()
const {
  selection, turns, last, busy, loading, stopping, reconnectAttempt, error, recovery,
  input: text, open, send, stop, resume, clearError,
} = useConversation(props.agent.id)
const input = ref<HTMLTextAreaElement>()
// 会话草稿和网络重试始终保留原始指令，输入框只编辑本轮问题。
const command = computed(() => text.value.match(/^\/skill\s+(\S+)\s+/))
const skillName = computed(() => command.value?.[1] ?? '')
const question = computed({
  get: () => text.value.slice(command.value?.[0].length ?? 0),
  set(value: string) { text.value = (command.value?.[0] ?? '') + value },
})
const unavailable = computed(() => skillName.value && !props.skills.some(v => v.name === skillName.value))
function chooseSkill(event: Event) {
  const name = (event.target as HTMLSelectElement).value
  text.value = (name ? '/skill ' + name + ' ' : '') + question.value
  nextTick(() => input.value?.focus())
}
const history = ref<HTMLElement>()
const count = computed(() => [...text.value.trim()].length)
const configured = computed(() => props.dirty ? props.canSave : props.ready)
const submitting = ref(false)
const locked = computed(() => props.saving || submitting.value)
const outdated = computed(() => selection.value && selection.value.agent_revision !== props.agent.revision)
const fresh = computed(() => !!selection.value && (outdated.value || props.dirty))
const canSend = computed(() => !locked.value && !busy.value && !loading.value && configured.value &&
  recovery.value !== 'reload' && recovery.value !== 'sync' && !unavailable.value &&
  !!question.value.trim() && count.value <= 2000)
const follow = ref(true)
const disconnected = computed(() => reconnectAttempt.value > 0 || recovery.value === 'resume' || recovery.value === 'reload')

function trackScroll() {
  const el = history.value
  if (el?.clientHeight) follow.value = el.scrollHeight - el.scrollTop - el.clientHeight < 48
}

function toBottom() {
  const el = history.value
  if (el?.clientHeight) el.scrollTop = el.scrollHeight
  follow.value = true
}

watch([() => last.value?.answer, () => last.value?.status, () => last.value?.steps?.at(-1), code, loading], () => {
  if (follow.value && !code.value) toBottom()
}, { flush: 'post' })

// 窄屏配置页会隐藏调试栏，重新可见时滚到最新内容，保留用户主动上翻的位置。
watch(history, (el, _, onCleanup) => {
  if (!el) return
  const observer = new ResizeObserver(() => {
    if (el.clientHeight && follow.value) toBottom()
  })
  observer.observe(el)
  onCleanup(() => observer.disconnect())
})

function editQuestion(message: Message) {
  text.value = message.question
  input.value?.focus()
}

async function choose(session?: Parameters<typeof open>[0]) {
  follow.value = true
  await open(session)
  await nextTick()
  toBottom()
  if (!session) input.value?.focus()
}

async function submit() {
  if (!canSend.value) return
  submitting.value = true
  try {
    if (props.dirty && !await props.save()) return
    await nextTick()
    if (!props.ready || props.dirty) return
    follow.value = true
    await send(props.agent.revision)
  } finally {
    submitting.value = false
  }
}

function onEnter(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229 || event.shiftKey) return
  event.preventDefault()
  void submit()
}

async function sync() {
  submitting.value = true
  try {
    if (await props.syncDraft()) clearError()
  } finally {
    submitting.value = false
  }
}

function problem(turn: Message) {
  if (turn.status === 'timed_out') {
    return turn.error_code === 'AGENT_TIMEOUT'
      ? '本轮已达到总时限，执行已停止。请尝试将问题拆小。'
      : '模型请求超时，请重新提问。'
  }
  if (turn.status === 'interrupted') {
    if (turn.error_code === 'SERVER_RESTARTED') return '服务已重启，本轮未自动重试。'
    if (turn.error_code === 'SERVER_SHUTDOWN') return '服务关闭时中断了本轮对话。'
    return '本轮执行已中断。'
  }
  if (turn.status !== 'failed') return ''
  if (turn.error_code === 'TOOL_OUTCOME_UNKNOWN') return '未能确认远端工具的执行结果，本轮已停止。请先核对远端记录，避免重复操作。'
  if (turn.error_code === 'SKILL_COMMAND_INVALID') return '指定技能时，请在技能名称后输入问题。'
  if (turn.error_code === 'SKILL_UNAVAILABLE') return '本轮无法使用指定技能，请检查绑定、启用状态和工具权限。'
  if (turn.error_code === 'SKILL_ACTIVATION_FAILED') return '提前加载技能失败，请查看执行时间线。'
  if (turn.error_code === 'AGENT_REVISION_CONFLICT') return '草稿已更新，请同步配置后重试。'
  if (turn.error_code === 'MODEL_RATE_LIMITED') return '请求过于频繁，请稍后重试。'
  if (turn.error_code === 'MAX_ITERATIONS_EXCEEDED') return '已到达模型决策次数上限。试试将问题拆小后再提问。'
  return '生成失败，请稍后重试。'
}

function duration(turn: Message) {
  return turn.elapsed ?? (turn.finished_at ? Math.max(0, Date.parse(turn.finished_at) - Date.parse(turn.created_at)) : 0)
}
</script>

<template>
  <section class="preview" aria-label="智能体调试">
    <header class="preview-tabs">
      <button :aria-pressed="!code" @click="code = false">
        <MessageCircle />对话调试<i v-if="busy" class="live-dot" :class="{ disconnected }" />
      </button>
      <button :aria-pressed="code" @click="code = true"><Braces />草稿 JSON</button>
      <button v-if="code" class="push" aria-label="复制草稿 JSON" @click="copy(json)">
        <Check v-if="feedback === '已复制'" /><Copy v-else />{{ feedback || '复制' }}
      </button>
      <SessionPicker v-else :agent="agent.id" :current="selection?.id" :disabled="locked" @select="choose" />
    </header>

    <div v-if="code" class="json">
      <p>本次保存的请求体 · PUT</p>
      <pre>{{ json }}</pre>
    </div>
    <div v-show="!code" class="playground">
      <div v-if="loading" class="reading" role="status">正在读取会话…</div>
      <div v-else-if="!turns.length" class="stage">
        <div class="scene" aria-hidden="true"><img :src="coverFor(agent.id)" alt="" /></div>
        <h2>{{ agent.name }}</h2>
        <p v-if="agent.description">{{ agent.description }}</p>
      </div>
      <div v-else ref="history" class="run-history" @scroll="trackScroll" @toggle.capture="follow && toBottom()">
        <div v-for="turn in turns" :key="turn.id" class="exchange">
          <div class="question-row">
            <button v-if="!busy && !text" class="edit-question" title="编辑问题" aria-label="编辑问题" @click="editQuestion(turn)">
              <PenLine />
            </button>
            <div class="user-prompt">{{ turn.question }}</div>
          </div>
          <DebugReply
            :id="agent.id" :name="agent.name" :revision="selection?.agent_revision"
            :phase="isActive(turn) ? 'streaming' : turn.status === 'cancelled' ? 'stopped' : turn.status"
            :answer="turn.answer || ''" :elapsed="duration(turn)" :first-text="turn.firstText ?? null"
            :result="turn.result" :steps="turn.steps" :error="problem(turn)"
            :disconnected="isActive(turn) && disconnected"
            :can-restore="turn === last && !text && !locked" @restore="editQuestion(turn)"
          />
        </div>
      </div>

      <div class="compose-area">
        <button v-if="last && !follow" class="to-bottom" aria-label="回到最新内容" @click="toBottom"><ArrowDown /></button>
        <div v-if="error" class="conversation-error" :class="{ offline: recovery === 'resume' }" role="alert">
          <WifiOff v-if="recovery === 'resume'" />
          <span>{{ error }}</span>
          <button v-if="recovery === 'sync'" :disabled="locked" @click="sync"><RotateCcw />同步草稿</button>
          <button v-else-if="recovery === 'reload'" @click="choose(selection)">重新加载</button>
          <button v-else-if="recovery === 'resume'" :disabled="stopping" @click="resume"><RotateCcw />重新连接</button>
          <button v-else-if="recovery === 'retry' && canSend" @click="submit">重试</button>
        </div>
        <div class="composer">
          <div v-if="skills.length || skillName" class="skill-choice" :class="{ chosen: skillName }">
            <BookOpen /><span>{{ skillName || '自动选择技能' }}</span><ChevronDown />
            <select :value="skillName" :disabled="locked || loading" aria-label="本轮指定技能" @change="chooseSkill">
              <option value="">自动选择技能</option>
              <option v-if="unavailable" :value="skillName" disabled>{{ skillName }} · 不可用</option>
              <option v-for="v in skills" :key="v.id" :value="v.name">{{ v.name }} · v{{ v.version }}</option>
            </select>
          </div>
          <textarea ref="input" v-model="question" aria-label="调试问题" rows="1" :readonly="submitting || loading"
            :placeholder="busy ? '准备下一个问题…' : fresh ? '使用新配置开始对话…' : last ? '继续提问…' : '输入问题，测试智能体的回答…'"
            @keydown.enter="onEnter"></textarea>
          <div class="composer-tools">
            <span v-if="busy" role="status" class="connection">
              <template v-if="stopping">正在停止…</template>
              <template v-else-if="reconnectAttempt"><WifiOff />正在重连 {{ reconnectAttempt }}/{{ maxReconnects }}</template>
              <template v-else-if="disconnected">等待同步</template>
              <template v-else>正在生成…</template>
            </span>
            <span v-else-if="locked" role="status">{{ saving ? '保存中…' : '提交中…' }}</span>
            <button v-else-if="!configured" class="configure" @click="$emit('configure')">先完善草稿配置</button>
            <span v-else-if="fresh">发送时开启新对话</span>
            <span v-else-if="last">第 {{ last.turn_no }} 轮 · r{{ selection?.agent_revision }}</span>
            <span v-else>新对话<template v-if="!dirty"> · r{{ agent.revision }}</template></span>
            <span v-if="count >= 1800" class="counter" :class="{ over: count > 2000 }">{{ count }}/2000</span>
            <button v-if="busy" class="send" :disabled="stopping" title="停止生成" aria-label="停止生成" @click="stop"><Square fill="currentColor" /></button>
            <button v-else class="send" :disabled="!canSend" :class="{ combined: dirty && configured }"
              :aria-label="dirty ? '保存并发送' : '发送问题'" :title="dirty ? '保存并发送' : '发送问题 (Enter)'"
              @click="submit">
              <template v-if="dirty && configured">保存并发送</template><ArrowUp />
            </button>
          </div>
        </div>
        <p class="compose-hint" :title="modelName">
          <template v-if="count > 2000">问题最多 2000 个字符</template>
          <template v-else-if="unavailable">指定技能不可用，请重新选择或切换为自动选择</template>
          <template v-else-if="skillName">仅本轮指定 · 其他预加载技能仍然生效</template>
          <template v-else-if="busy && disconnected && recovery !== 'reload'">重连只补读本轮进度，不会重复发送问题</template>
          <template v-else-if="outdated">历史会话 r{{ selection?.agent_revision }} · 当前草稿 r{{ agent.revision }}</template>
          <template v-else>{{ modelName || '未选择模型' }} · 输出上限 {{ config.max_tokens || '—' }}</template>
        </p>
      </div>
    </div>
  </section>
</template>

<style scoped src="./preview.css"></style>
