<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowUpRight, BookOpen, ChevronRight, CircleAlert, FileText, GitBranch, Package, ShieldBan, Sparkles, Wrench, Workflow } from '@lucide/vue'
import type { RunStep } from '@agent-studio/sdk/runtime'

const props = defineProps<{ steps: RunStep[]; phase: string; disconnected?: boolean }>()
const active = computed(() => props.phase === 'streaming')
// 默认跟随运行状态，手动展开或收起后尊重用户选择。
const preference = ref<boolean>()
const expanded = computed(() => preference.value ?? active.value)
const selected = ref<string>()
const models = computed(() => props.steps.filter(step => step.kind === 'model'))
const toolCount = computed(() => props.steps.length - models.value.length)
// 技能未激活或策略拒绝都算拦截，具体原因由服务端返回。
const denied = (step: RunStep) => step.error_code === 'TOOL_FORBIDDEN'
const skillTool = (step: RunStep) => step.name === 'read_skill' || step.name === 'read_skill_resource'
const blocked = computed(() => props.steps.filter(denied).length)
const failed = computed(() => props.steps.filter(step => step.state === 'error' && !denied(step)).length)
const maxTime = computed(() => Math.max(1, ...props.steps.map(step => step.duration_ms ?? 0)))
const current = computed(() => props.steps.find(step => step.state === 'running'))
const number = new Intl.NumberFormat('zh-CN')

function toolName(step: RunStep) {
  if (step.mcp_tool) {
    if (step.mcp_transport === 'stdio' && step.mcp_tool === 'get_npm_latest') return 'MCP · 查询 npm 版本'
    if (step.mcp_transport === 'stdio' && step.mcp_tool === 'get_github_release') return 'MCP · 查询 GitHub 发布记录'
    return 'MCP · ' + step.mcp_tool
  }
  if (step.name === 'select_review_sources') return '选择审查知识库'
  if (step.name === 'read_skill') return '激活技能'
  if (step.name === 'read_skill_resource') return '读取技能资料'
  if (step.name === 'get_npm_latest') return '查询 npm 版本'
  if (step.name === 'get_github_release') return '查询 GitHub 发布记录'
  return step.name === 'unknown' ? '未知工具' : step.name
}

function label(step: RunStep) {
  if (step.kind === 'tool') return toolName(step)
  if (step.state === 'answer') return '生成回答'
  if (step.state === 'limit') return '已达决策上限'
  if (step.state === 'tools') return step.iteration === 1 ? '选择工具' : '继续调用工具'
  return step.iteration === 1 ? '分析问题' : '处理工具结果'
}

function tag(step: RunStep) {
  if (step.state === 'running') {
    if (active.value) return props.disconnected ? '等待同步' : '进行中'
    if (props.phase === 'interrupted') return '已中断'
    if (props.phase === 'stopped') return '已停止'
    if (props.phase === 'timed_out') return '已超时'
    return '未完成'
  }
  if (denied(step)) return skillTool(step) ? '已拦截' : '未授权'
  if (step.error_code === 'MCP_REVIEW_REQUIRED') return '需复核'
  if (step.error_code === 'TOOL_TIMEOUT') return '超时'
  if (step.error_code === 'TOOL_OUTCOME_UNKNOWN') return '结果未知'
  if (step.error_code === 'TOOL_AUTH_FAILED') return '认证失败'
  if (step.state === 'error') return '失败'
  if (step.kind === 'model') return step.usage ? number.format(step.usage.total_tokens) + ' tokens' : ''
  return [step.package, step.version].filter(Boolean).join(' ')
}

function icon(step: RunStep) {
  if (denied(step)) return ShieldBan
  if (step.state === 'error' || step.state === 'limit') return CircleAlert
  if (step.kind === 'model') return Sparkles
  if (step.name === 'read_skill') return BookOpen
  if (step.name === 'read_skill_resource') return FileText
  if (step.name === 'get_npm_latest') return Package
  return step.name === 'get_github_release' ? GitBranch : Wrench
}

function detail(step: RunStep) {
  if (denied(step) && (skillTool(step) || step.mcp_tool)) return step.summary
  if (denied(step)) return '当前智能体未获授权，服务端已拦截请求。此工具没有执行。'
  if (step.error_code === 'TOOL_TIMEOUT') return '工具未在时限内返回，模型可以根据其他结果继续回答。'
  if (step.state === 'limit') return '已用完决策次数，本次请求的工具没有执行。'
  return step.summary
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
      <Workflow class="mark" :class="{ live: active && !disconnected }" />
      <span aria-live="polite">{{ active && !disconnected ? (!expanded && current ? label(current) + '…' : '执行中') : '执行过程' }}</span>
      <span class="count">{{ models.length }} 次决策<template v-if="toolCount"> · {{ toolCount }} 次工具{{ blocked ? '请求' : '调用' }}</template></span>
      <span v-if="blocked" class="issue blocked"><ShieldBan />拦截 {{ blocked }} 次</span>
      <span v-if="failed" class="issue">失败 {{ failed }} 次</span>
      <ChevronRight class="chevron" />
    </button>
    <ol v-if="expanded" class="steps">
      <li v-for="step in steps" :key="step.key"
        :class="{ tool: step.kind === 'tool', issue: step.state === 'error' || step.state === 'limit',
                  live: active && !disconnected && step.state === 'running' }">
        <button type="button" class="step" :aria-expanded="selected === step.key"
          @click="selected = selected === step.key ? undefined : step.key">
          <component :is="icon(step)" class="node" />
          <span class="caption">{{ label(step) }}</span>
          <span class="tag">{{ tag(step) }}</span>
          <span v-if="!denied(step) && step.duration_ms != null" class="timing">
            <i aria-hidden="true"><b :style="{ width: Math.max(4, 100 * step.duration_ms / maxTime) + '%' }" /></i>
            {{ time(step.duration_ms) }}
          </span>
          <ChevronRight class="chevron" />
        </button>
        <div v-if="selected === step.key" class="inspector">
          <p v-if="detail(step)" class="description">{{ detail(step) }}</p>
          <p class="identity">{{ step.iteration === 0 ? '首次决策前' : '第 ' + step.iteration + ' 次决策' }} · {{ step.mcp_tool || step.name }}<template v-if="step.error_code"> · {{ step.error_code }}</template></p>
          <p v-if="step.mcp_server_id" class="identity">
            {{ step.mcp_server_name || 'MCP 服务' }} · <template v-if="step.mcp_transport">{{ step.mcp_transport === 'http' ? 'Streamable HTTP' : 'stdio' }} · </template>{{ step.mcp_server_id }}
          </p>
          <p v-if="step.mcp_definition_id" class="identity">授权定义 · {{ step.mcp_definition_id }}</p>
          <p v-if="step.model_call_ref" class="identity">
            模型调用 · {{ step.model_call_ref }}<template v-if="step.mcp_request_id != null">　RPC #{{ step.mcp_request_id }}</template>
          </p>
          <p v-if="step.usage">输入 {{ number.format(step.usage.prompt_tokens) }} · 输出 {{ number.format(step.usage.completion_tokens) }} tokens</p>
          <a v-if="source(step.source)" :href="source(step.source)" target="_blank" rel="noopener noreferrer">
            查看{{ (step.mcp_tool || step.name) === 'get_npm_latest' ? ' npm ' : ' GitHub ' }}来源<ArrowUpRight />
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
.blocked { display: inline-flex; align-items: center; gap: 4px }
.blocked .lucide { width: 14px; height: 14px }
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
.caption { font-size: 13px; color: var(--ink); line-height: 1.5; overflow-wrap: anywhere }
.tag { color: var(--secondary); line-height: 1.5 }
.timing { display: flex; flex: none; align-items: center; justify-content: space-between; gap: 8px; min-width: 108px; margin-left: auto }
.step:not(:has(.timing)) .chevron { margin-left: auto }
.timing i { display: block; width: 50px; height: 4px; border-radius: 4px; background: #1815270a }
.timing b { display: block; height: 100%; background: var(--tint); opacity: .62; border-radius: inherit }
.inspector { margin: 0 10px 0 23px; padding: 1px 0 10px; line-height: 1.8; user-select: text; animation: reveal .15s ease-out }
.identity { color: var(--muted); font-variant-numeric: tabular-nums; overflow-wrap: anywhere }
.description { font-size: 13px; margin: 0 0 3px }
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
@container (max-width: 355px) {
  .step { flex-wrap: wrap; gap: 2px 6px; padding-block: 6px }
  .caption { max-width: calc(100% - 48px); overflow-wrap: anywhere }
  .timing { font-size: 11px }
  .blocked .lucide { display: none }
}
</style>
