<script setup lang="ts">
import { computed } from 'vue'
import { Check, ChevronDown, Copy, CornerUpLeft, Unplug } from '@lucide/vue'
import MarkdownIt from 'markdown-it'
import type { Turn } from '@agent-studio/sdk/runtime'
import AgentIcon from '../agents/AgentIcon.vue'
import RunTimeline from './RunTimeline.vue'
import { useCopy } from './useCopy'

const props = defineProps<{
  id: string
  name: string
  phase: string
  revision?: number
  answer: string
  elapsed: number
  firstText: number | null
  result: Turn['result']
  steps?: Turn['steps']
  error: string
  disconnected?: boolean
  canRestore?: boolean
}>()
defineEmits<{ restore: [] }>()
const { copy, feedback } = useCopy()
// 模型输出作为不可信文本处理，不解析 HTML，也不自动加载外部图片。
const md = new MarkdownIt({ html: false, breaks: true }).disable('image')
md.validateLink = url => /^https?:\/\//i.test(url)
const html = computed(() => md.render(props.answer))
const usage = computed(() => props.result?.usage)
</script>

<template>
  <article>
    <header>
      <AgentIcon :id="id" /><strong>{{ name }}</strong>
      <span v-if="revision">r{{ revision }}</span>
      <button v-if="answer && phase !== 'streaming'" class="copy push" aria-label="复制回答" title="复制回答" @click="copy(answer)">
        {{ feedback }}<Check v-if="feedback === '已复制'" /><Copy v-else />
      </button>
    </header>
    <RunTimeline v-if="steps?.length" :steps="steps" :phase="phase" :disconnected="disconnected" />
    <p v-else-if="phase === 'streaming' && !answer && !disconnected" class="pending" role="status"><i />正在等待首段回答…</p>
    <div v-if="answer" class="reply" v-html="html"></div>
    <div v-if="phase === 'interrupted'" class="interrupted" role="status">
      <Unplug /><span>{{ error }}</span>
      <button v-if="canRestore" type="button" title="填回输入框，不会自动发送" @click="$emit('restore')">
        <CornerUpLeft />取回问题
      </button>
    </div>
    <p v-else-if="error" class="problem-text" role="alert">{{ error }}</p>
    <p v-if="phase === 'stopped'" class="notice" role="status">已停止生成</p>
    <p v-if="phase === 'completed' && !result" class="notice">已完成 · {{ (elapsed / 1000).toFixed(2) }} s</p>
    <p v-if="result?.finish_reason === 'length'" class="notice">已达到输出上限，回答可能不完整。</p>
    <details v-if="result">
      <summary>
        <i />已完成<span>{{ (elapsed / 1000).toFixed(2) }} s</span>
        <span>{{ usage ? usage.total_tokens + ' tokens' : '用量未返回' }}</span><ChevronDown />
      </summary>
      <div class="metrics">
        <span>{{ result.model }}</span>
        <span v-if="firstText !== null">首段 {{ firstText }} ms</span>
        <span v-if="usage">输入 {{ usage.prompt_tokens }} · 输出 {{ usage.completion_tokens }}</span>
        <span>结束原因 {{ result.finish_reason }}</span>
      </div>
    </details>
  </article>
</template>

<style scoped>
article { min-width: 0; overflow-wrap: anywhere }
header, summary, .pending, .copy { display: flex; align-items: center; gap: 8px }
header { margin-bottom: 10px; height: 30px }
header strong { font-weight: 600; overflow: hidden; white-space: nowrap; text-overflow: ellipsis }
header span, .copy, details, .pending, .notice { color: var(--secondary); font-size: 12px; font-variant-numeric: tabular-nums }
header .agent-icon { width: 26px; height: 26px; border-radius: 8px; flex: none }
.copy { padding: 7px; flex: none }
.copy:hover, summary:hover { color: var(--ink) }
.copy .lucide, summary .lucide { width: 15px; height: 15px }
.pending, .notice, .problem-text { margin-top: 12px; font-size: 13px }
.interrupted { display: flex; align-items: center; gap: 8px; margin-top: 10px; font-size: 13px; color: var(--secondary) }
.interrupted > .lucide { color: #a35815; width: 16px; flex: none }
.interrupted button { color: var(--ink); font-weight: 550; padding: 6px; gap: 4px; border-radius: 8px; flex: none }
.interrupted button:hover { background: #24223709 }
.interrupted button .lucide { width: 14px; height: 14px }
i { width: 6px; height: 6px; background: #30a371; border-radius: 50% }
.pending i { background: #747caa; animation: breathe 1s alternate infinite }
@keyframes breathe { to { opacity: .3 } }
details { margin-top: 12px }
summary { cursor: pointer; width: fit-content; list-style: none; padding: 4px 0; flex-wrap: wrap }
summary::-webkit-details-marker { display: none }
summary span::before { content: '·'; margin-right: 8px }
details[open] .lucide { transform: rotate(180deg) }
.metrics { display: flex; flex-wrap: wrap; gap: 4px 16px; padding: 6px 0 }
.metrics span:first-child { width: 100% }
.reply { font-size: 15px; line-height: 1.85; user-select: text }
.reply :deep(p), .reply :deep(ul), .reply :deep(ol), .reply :deep(pre) { margin: .65em 0 }
.reply :deep(ol), .reply :deep(ul) { padding-left: 1.5em }
.reply :deep(li) { margin-block: .35em }
.reply :deep(a) { color: #3159b5; text-decoration: underline; text-underline-offset: 3px }
.reply :deep(:is(h1,h2,h3,h4,h5,h6)) { font-size: 1.08em; line-height: 1.6; margin: 1em 0 .4em }
.reply :deep(pre), .reply :deep(table) { max-width: 100%; overflow: auto; display: block }
.reply :deep(pre) { padding: 14px 16px; background: white; border-radius: 12px; line-height: 1.6 }
.reply :deep(code) { font-size: .9em; font-family: ui-monospace, Consolas, monospace }
.reply :deep(:not(pre) > code) { background: #e9e9ea; border-radius: 4px; padding: 2px 4px }
.reply :deep(td), .reply :deep(th) { padding: 5px 10px; border-bottom: 1px solid var(--line); text-align: left }
.reply :deep(blockquote) { margin: 1em 0; border-left: 3px solid #cdced2; padding-left: 12px; color: var(--secondary) }
</style>
