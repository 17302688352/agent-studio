<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowUpRight, ChevronRight, CircleAlert, GitBranch, Package, Sparkles, Wrench, Workflow } from '@lucide/vue'
import type { RunStep } from '@agent-studio/sdk/runtime'

const props = defineProps<{ steps: RunStep[]; active: boolean }>()
// 默认跟随运行状态，手动展开或收起后尊重用户选择。
const preference = ref<boolean>()
const expanded = computed(() => preference.value ?? props.active)
const selected = ref<string>()
const models = computed(() => props.steps.filter(step => step.kind === 'model'))
const toolCount = computed(() => props.steps.length - models.value.length)
const failed = computed(() => props.steps.filter(step => step.state === 'error').length)
const maxTime = computed(() => Math.max(1, ...props.steps.map(step => step.duration_ms ?? 0)))
const current = computed(() => props.steps.at(-1)!)
const number = new Intl.NumberFormat('zh-CN')

function toolName(step: RunStep) {
  if (step.name === 'get_npm_latest') return '查询 npm 版本'
  if (step.name === 'get_github_release') return '查询 GitHub 发布记录'
  return step.name
}

function label(step: RunStep) {
  if (step.kind === 'tool') return toolName(step)
  if (step.state === 'answer') return '生成回答'
  if (step.state === 'limit') return '已达决策上限'
  if (step.state === 'tools') return step.iteration === 1 ? '选择工具' : '继续调用工具'
  return step.iteration === 1 ? '分析问题' : '处理工具结果'
}

function tag(step: RunStep) {
  if (step.state === 'running') return props.active ? '进行中' : '未完成'
  if (step.state === 'error') return '失败'
  if (step.kind === 'model') return step.usage ? number.format(step.usage.total_tokens) + ' tokens' : ''
  return [step.package, step.version].filter(Boolean).join(' ')
}

function icon(step: RunStep) {
  if (step.state === 'error' || step.state === 'limit') return CircleAlert
  if (step.kind === 'model') return Sparkles
  if (step.name === 'get_npm_latest') return Package
  return step.name === 'get_github_release' ? GitBranch : Wrench
}

function time(ms: number) {
  return ms < 1000 ? ms + ' ms' : (ms / 1000).toFixed(2) + ' s'
}

function source(url?: string | null) {
  return url && /^https:\/\/(registry\.npmjs\.org|github\.com|raw\.githubusercontent\.com)\//.test(url) ? url : undefined
}
</script>

<template>
  <section class="trace" aria-label="执行时间线">
    <button type="button" class="overview" :aria-expanded="expanded" @click="preference = !expanded">
      <Workflow class="mark" :class="{ live: active }" />
      <span aria-live="polite">{{ active ? (expanded ? '执行中' : label(current) + '…') : '执行过程' }}</span>
      <span class="count">{{ models.length }} 次决策 · {{ toolCount }} 次工具调用</span>
      <span v-if="failed" class="issue">{{ failed }} 次工具失败</span>
      <ChevronRight class="chevron" />
    </button>
    <ol v-if="expanded" class="steps">
      <li v-for="step in steps" :key="step.key"
        :class="{ tool: step.kind === 'tool', issue: step.state === 'error' || step.state === 'limit',
                  live: active && step.state === 'running' }">
        <button type="button" class="step" :aria-expanded="selected === step.key"
          @click="selected = selected === step.key ? undefined : step.key">
          <component :is="icon(step)" class="node" />
          <span class="caption">{{ label(step) }}</span>
          <span class="tag">{{ tag(step) }}</span>
          <span v-if="step.duration_ms != null" class="timing">
            <i aria-hidden="true"><b :style="{ width: Math.max(4, 100 * step.duration_ms / maxTime) + '%' }" /></i>
            {{ time(step.duration_ms) }}
          </span>
          <ChevronRight class="chevron" />
        </button>
        <div v-if="selected === step.key" class="inspector">
          <p class="identity">第 {{ step.iteration }} 次决策 · {{ step.name }}</p>
          <p v-if="step.usage">输入 {{ number.format(step.usage.prompt_tokens) }} · 输出 {{ number.format(step.usage.completion_tokens) }} tokens</p>
          <p v-if="step.summary">{{ step.summary }}</p>
          <p v-if="step.error_code" class="issue">{{ step.error_code }}</p>
          <a v-if="source(step.source)" :href="source(step.source)" target="_blank" rel="noopener noreferrer">
            查看{{ step.name === 'get_npm_latest' ? ' npm ' : ' GitHub ' }}来源<ArrowUpRight />
          </a>
        </div>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.trace {
  --model: #6963ad; --tool: #19765f; --warning: #a35815;
  font-size: 12px; font-variant-numeric: tabular-nums; color: var(--secondary);
  margin: 1px 0 10px; min-width: 0;
}
.overview, .step { gap: 7px; text-align: left; border-radius: 8px; min-height: 32px }
.overview { flex-wrap: wrap; justify-content: flex-start; padding: 4px 6px; margin-left: -6px; row-gap: 2px }
.overview:hover, .step:hover { background: #24223709; color: var(--ink) }
.overview > span:first-of-type { font-size: 13px; color: var(--ink); font-weight: 550 }
.mark { color: var(--model); width: 16px; height: 16px }
.chevron { width: 13px; height: 13px; color: var(--muted); transition: transform .16s }
[aria-expanded=true] > .chevron { transform: rotate(90deg) }
.steps { list-style: none; margin: 4px 0 12px; padding: 0; animation: reveal .16s ease-out }
li { --tint: var(--model); position: relative }
li.tool { --tint: var(--tool) }
.issue, li.issue .tag { color: var(--warning) }
li.issue { --tint: var(--warning) }
li:not(:last-child)::after {
  content: ''; position: absolute; width: 1px; left: 8px; top: 29px; bottom: -7px; background: #dcdce0;
}
.step { margin-left: -5px; padding: 0 5px; width: calc(100% + 10px); min-height: 36px; justify-content: flex-start }
.node { color: var(--tint); width: 16px; height: 16px }
.caption { font-size: 13px; color: var(--ink); line-height: 1.5 }
.tag { color: var(--secondary); line-height: 1.5 }
.timing { display: flex; flex: none; align-items: center; justify-content: space-between; gap: 8px; min-width: 108px; margin-left: auto }
.step:not(:has(.timing)) .chevron { margin-left: auto }
.timing i { display: block; width: 50px; height: 4px; border-radius: 4px; background: #1815270a }
.timing b { display: block; height: 100%; background: var(--tint); opacity: .62; border-radius: inherit }
.inspector { margin: 0 10px 0 23px; padding: 1px 0 10px; line-height: 1.8; user-select: text; animation: reveal .15s ease-out }
.identity { font-variant-numeric: tabular-nums }
.inspector a { color: #395baf; display: inline-flex; align-items: center; gap: 2px }
.inspector a:hover { text-decoration: underline }
.inspector .lucide { width: 13px; height: 13px }
.live .node, .mark.live { animation: pulse .85s ease-in-out infinite alternate }
@keyframes pulse { to { opacity: .36 } }
@keyframes reveal { from { opacity: 0; transform: translateY(-3px) } }
@container (max-width: 480px) {
  .timing i { display: none }
  .timing { min-width: 0 }
  .step { min-height: 40px; gap: 6px }
  .caption { flex-shrink: 1 }
  .tag { flex: none; font-size: 11px }
  li:not(:last-child)::after { top: 32px }
  .overview { min-height: 36px; gap: 5px }
}
</style>
