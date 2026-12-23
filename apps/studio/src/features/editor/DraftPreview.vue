<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import {
  ArrowDown, ArrowUp, Braces, Check, Copy, MessageCircle, PenLine,
  RotateCcw, Square, Trash2,
} from '@lucide/vue'
import type { Agent, Draft } from '@agent-studio/sdk/agents'
import { useDebugRun } from '../../use-debug-run'
import { coverFor } from '../agents/cover'
import DebugReply from './DebugReply.vue'
import { useCopy } from './useCopy'

const props = defineProps<{
  agent: Agent
  config: Draft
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
  phase, busy, question, answer, elapsed, firstText, result, error, revision,
  conflict, run, reset, stop,
} = useDebugRun()
const input = ref<HTMLTextAreaElement>()
const history = ref<HTMLElement>()
const text = ref('')
const count = computed(() => [...text.value.trim()].length)
const configured = computed(() => props.dirty ? props.canSave : props.ready)
const submitting = ref(false)
const locked = computed(() => props.saving || submitting.value)
const canSend = computed(() => !locked.value && !busy.value && configured.value && count.value > 0 && count.value <= 2000)
const follow = ref(true)
const sentName = ref('')

function trackScroll() {
  const el = history.value
  if (el?.clientHeight) follow.value = el.scrollHeight - el.scrollTop - el.clientHeight < 48
}

function toBottom() {
  const el = history.value
  if (el) el.scrollTop = el.scrollHeight
  follow.value = true
}

watch([answer, phase, code], () => {
  if (follow.value && !code.value) toBottom()
}, { flush: 'post' })

function editQuestion() {
  text.value = question.value
  input.value?.focus()
}

async function submit() {
  if (!canSend.value) return
  submitting.value = true
  try {
    if (props.dirty && !await props.save()) return
    await nextTick()
    if (!props.ready || props.dirty) return
    const prompt = text.value
    text.value = ''
    sentName.value = props.agent.name
    follow.value = true
    void run(prompt, { id: props.agent.id, revision: props.agent.revision })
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
    if (await props.syncDraft()) {
      if (!text.value) editQuestion()
      reset()
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <section class="preview" aria-label="智能体调试">
    <header class="preview-tabs">
      <button :aria-pressed="!code" @click="code = false">
        <MessageCircle />对话调试<i v-if="busy" class="live-dot" />
      </button>
      <button :aria-pressed="code" @click="code = true"><Braces />草稿 JSON</button>
      <button v-if="code" class="push" aria-label="复制草稿 JSON" @click="copy(json)">
        <Check v-if="feedback === '已复制'" /><Copy v-else />{{ feedback || '复制' }}
      </button>
      <button v-else-if="question && !busy" class="push" title="清空本次结果" aria-label="清空本次结果" @click="reset(); input?.focus()">
        <Trash2 />清空
      </button>
    </header>

    <div v-if="code" class="json">
      <p>本次保存的请求体 · PUT</p>
      <pre>{{ json }}</pre>
    </div>
    <div v-show="!code" class="playground">
      <div v-if="!question" class="stage">
        <div class="scene" aria-hidden="true"><img :src="coverFor(agent.id)" alt="" /></div>
        <h2>{{ agent.name }}</h2>
        <p v-if="agent.description">{{ agent.description }}</p>
      </div>
      <div v-else ref="history" class="run-history" @scroll="trackScroll" @toggle.capture="follow && toBottom()">
        <div class="user-prompt">{{ question }}</div>
        <DebugReply
          :id="agent.id" :name="sentName" :phase="phase" :revision="revision" :answer="answer"
          :elapsed="elapsed" :first-text="firstText" :result="result" :error="error"
        />
        <div v-if="!busy" class="run-actions">
          <button v-if="conflict" :disabled="locked" @click="sync"><RotateCcw />同步草稿</button>
          <button v-if="!text" title="将本次问题放回输入框" @click="editQuestion"><PenLine />编辑问题</button>
        </div>
      </div>

      <div class="compose-area">
        <button v-if="question && !follow" class="to-bottom" aria-label="回到最新内容" @click="toBottom"><ArrowDown /></button>
        <div class="composer">
          <textarea ref="input" v-model="text" aria-label="调试问题" rows="1" :readonly="submitting"
            :placeholder="busy ? '准备下一个问题…' : '输入问题，测试智能体的回答…'"
            @keydown.enter="onEnter"></textarea>
          <div class="composer-tools">
            <span v-if="busy" role="status">正在生成 · {{ (elapsed / 1000).toFixed(1) }} s</span>
            <span v-else-if="locked" role="status">{{ saving ? '保存中…' : '同步中…' }}</span>
            <button v-else-if="!configured" class="configure" @click="$emit('configure')">先完善草稿配置</button>
            <span v-else-if="dirty">单轮调试</span>
            <span v-else>单轮调试 · r{{ agent.revision }}</span>
            <span v-if="count >= 1800" class="counter" :class="{ over: count > 2000 }">{{ count }}/2000</span>
            <button v-if="busy" class="send" title="停止生成" aria-label="停止生成" @click="stop"><Square fill="currentColor" /></button>
            <button v-else class="send" :disabled="!canSend" :class="{ combined: dirty && configured }"
              :aria-label="dirty ? '保存并发送' : '发送问题'" :title="dirty ? '保存并发送' : '发送问题 (Enter)'"
              @click="submit">
              <template v-if="dirty && configured">保存并发送</template><ArrowUp />
            </button>
          </div>
        </div>
        <p class="compose-hint" :title="modelName">
          <template v-if="count > 2000">问题最多 2000 个字符</template>
          <template v-else-if="revision && revision !== agent.revision">上次运行 r{{ revision }} · 当前草稿 r{{ agent.revision }}</template>
          <template v-else>{{ modelName || '未选择模型' }} · 输出上限 {{ config.max_tokens || '—' }}</template>
        </p>
      </div>
    </div>
  </section>
</template>

<style scoped src="./preview.css"></style>
