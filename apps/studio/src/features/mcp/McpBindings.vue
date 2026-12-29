<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue'
import { ArrowUpRight, Check, Globe2, Plug, Plus, RefreshCw, Search, SquareTerminal, X } from '@lucide/vue'
import { Button as TButton } from 'tdesign-vue-next'
import { getMcpOptions, type MCPBinding, type MCPOption, type MCPOptions } from '@agent-studio/sdk/mcp'
import Modal from '../../components/Modal.vue'

const props = defineProps<{ agent: string; disabled: boolean }>()
const emit = defineEmits<{ refresh: [] }>()
const bindings = defineModel<MCPBinding[]>({ required: true })
const open = ref(false)
const query = ref('')
const dependency = ref('')
const options = shallowRef<MCPOptions>({ tools: [], local_tools: [] })
const staged = ref<MCPBinding[]>([])
const loading = ref(false)
const failed = ref(false)
let controller: AbortController | undefined

const key = (t: MCPBinding | MCPOption) => t.server_id + '/' + t.tool_name
const indexed = computed(() => new Map(options.value.tools.map(t => [key(t), t])))
const selected = computed(() => new Map(staged.value.map(t => [key(t), t])))
const groups = computed(() => {
  const groups = new Map<string, MCPOption[]>()
  const term = query.value.toLowerCase().trim()
  for (const t of options.value.tools) {
    if (![t.server_name, t.tool_name, t.description].some(s => s.toLowerCase().includes(term))) continue
    if (!groups.has(t.server_id)) groups.set(t.server_id, [])
    groups.get(t.server_id)!.push(t)
  }
  return groups
})
const missing = computed(() => staged.value.filter(t => !indexed.value.has(key(t))))
const invalid = computed(() => {
  const names = staged.value.map(t => t.skill_alias).filter((v): v is string => !!v)
  if (names.some(n => !/^[A-Za-z_][A-Za-z0-9_-]{0,63}$/.test(n) || /^(mcp_|read_skill$|read_skill_resource$)/.test(n))) return '请使用非保留的英文工具名'
  if (new Set(names).size !== names.length) return '技能映射名不能重复'
  return ''
})

// 刷新只更新候选目录。旧定义始终留在草稿中，必须手动确认才换版。
async function refresh() {
  controller?.abort()
  controller = new AbortController()
  const { signal } = controller
  loading.value = true
  failed.value = false
  try {
    const data = await getMcpOptions(props.agent, AbortSignal.any([signal, AbortSignal.timeout(12000)]))
    if (!signal.aborted) options.value = data
  } catch { if (!signal.aborted) failed.value = true }
  finally { if (!signal.aborted) loading.value = false }
}

function issue(t: MCPBinding) {
  if (loading.value) return '正在核对目录…'
  if (failed.value) return '无法核对目录'
  const option = indexed.value.get(key(t))
  if (!option) return '已移除'
  if (!option.enabled) return '服务停用'
  if (option.stale) return '目录失效'
  return option.definition_id === t.definition_id ? '' : '定义变化，需重新确认'
}
// 从技能选择器进入时保留原选择，按依赖名搜索。工具和映射均需用户亲自确认。
function begin(name = '') {
  staged.value = bindings.value.map(t => ({ ...t }))
  dependency.value = query.value = name
  open.value = true
  void refresh()
}
defineExpose({ begin })
function remove(t: MCPBinding | MCPOption) {
  staged.value = staged.value.filter(v => key(v) !== key(t))
}
function choose(t: MCPOption, replace = false) {
  const old = selected.value.get(key(t))
  if (old) remove(t)
  if (old && !replace) return
  // 内置服务预填同名依赖。第三方工具需要手动声明映射，不能按同名推断授权。
  const trusted = t.transport === 'stdio' && !options.value.local_tools.includes(t.tool_name)
  staged.value.push({
    server_id: t.server_id, tool_name: t.tool_name, definition_id: t.definition_id,
    skill_alias: old ? old.skill_alias : trusted ? t.tool_name : null,
  })
}
function apply() {
  bindings.value = staged.value.map(t => ({ ...t, skill_alias: t.skill_alias?.trim() || null }))
  open.value = false
  emit('refresh')
}
onMounted(refresh)
onUnmounted(() => controller?.abort())
</script>

<template>
  <section class="mcp-bind">
    <header><Plug />MCP 工具 <small>{{ bindings.length || '连接外部服务' }}</small>
      <button class="manage push" :disabled="disabled" @click="begin()"><Plus />选择工具</button>
    </header>
    <div v-for="t in bindings" :key="key(t)" class="bound">
      <span class="glyph" :class="{ local: indexed.get(key(t))?.transport === 'stdio' }">
        <SquareTerminal v-if="indexed.get(key(t))?.transport === 'stdio'" /><Globe2 v-else />
      </span>
      <div class="name"><strong>{{ t.tool_name }}</strong>
        <small>{{ indexed.get(key(t))?.server_name || t.server_id.slice(0, 8) }}<template v-if="t.skill_alias && t.skill_alias !== t.tool_name"> · 映射 {{ t.skill_alias }}</template></small>
        <small v-if="issue(t)" class="warn">{{ issue(t) }} · 暂不可用</small>
      </div>
      <button class="icon-button" :disabled="disabled" :aria-label="'撤销授权 ' + t.tool_name + ' · ' + indexed.get(key(t))?.server_name" @click="bindings = bindings.filter(v => key(v) !== key(t))"><X /></button>
    </div>
    <Modal v-if="open" title="选择 MCP 工具" @close="open = false">
      <p v-if="dependency">技能需要 {{ dependency }}。勾选可信工具并设置映射，应用后回到技能选择。保存智能体草稿后生效。</p>
      <p v-else>选择允许智能体调用的工具，保存草稿后生效。工具来自下方各服务的目录。</p>
      <div class="search">
        <Search /><input v-model="query" type="search" placeholder="搜索服务或工具" aria-label="搜索服务或工具" />
        <button class="icon-button" aria-label="重新读取工具目录" :disabled="loading" @click="refresh"><RefreshCw /></button>
      </div>
      <div class="options">
        <p v-if="loading" role="status">正在读取目录…</p>
        <p v-else-if="failed" role="alert">目录加载失败，请重试。原授权保持不变。</p>
        <template v-else>
          <p v-if="!groups.size">{{ query ? '没有匹配的工具' : '暂无工具，请先在 MCP 服务中发现并保存目录。' }}</p>
          <section v-for="[sid, tools] in groups" :key="sid">
            <div class="group">
              <component :is="tools[0].transport === 'stdio' ? SquareTerminal : Globe2" />
              <RouterLink :to="{ name: 'mcp', query: { server: sid } }" target="_blank" rel="noopener">{{ tools[0].server_name }} <ArrowUpRight /></RouterLink>
              <small class="push">{{ !tools[0].enabled ? '已停用' : tools[0].stale ? '刷新失败' : tools[0].transport === 'stdio' ? 'stdio' : 'HTTP' }}</small>
            </div>
            <div v-for="t in tools" :key="key(t)" class="item">
              <button class="tool" :aria-pressed="selected.has(key(t))" :disabled="!selected.has(key(t)) && (!t.enabled || t.stale)" @click="choose(t)">
                <span class="tick"><Check v-if="selected.has(key(t))" /></span>
                <span class="name"><strong>{{ t.tool_name }}</strong><small>{{ t.description }}</small></span>
              </button>
              <template v-if="selected.has(key(t))">
                <div v-if="issue(selected.get(key(t))!)" class="note warn">
                  {{ issue(selected.get(key(t))!) }}
                  <button v-if="t.enabled && !t.stale" class="inline-link" @click="choose(t, true)">确认新版 {{ t.definition_id.slice(0, 8) }}</button>
                  <button class="inline-link" @click="remove(t)">撤销授权</button>
                </div>
                <details v-else class="note" :open="!!dependency">
                  <summary>技能映射 · {{ selected.get(key(t))?.skill_alias || '未设置' }}</summary>
                  <button v-if="dependency && selected.get(key(t))?.skill_alias !== dependency" class="inline-link"
                    @click="selected.get(key(t))!.skill_alias = dependency">设为 {{ dependency }}</button>
                  <input v-model.trim="selected.get(key(t))!.skill_alias" maxlength="64" :aria-label="'技能映射 ' + t.tool_name" placeholder="可选，填写技能依赖的工具名" />
                  <small>填写技能中声明的业务工具名。模型工具名为 {{ t.model_name }}</small>
                </details>
              </template>
            </div>
          </section>
          <div v-for="t in missing" :key="key(t)" class="group warn">{{ t.tool_name }} 已移除<button class="inline-link push" @click="remove(t)">撤销授权</button></div>
        </template>
      </div>
      <p v-if="options.local_tools.length">本地工具独立授权并优先满足同名依赖 · {{ options.local_tools.join('、') }}</p>
      <p v-if="invalid" role="alert" class="warn">{{ invalid }}</p>
      <footer>
        <RouterLink :to="{ name: 'mcp' }" target="_blank" rel="noopener">管理服务 <ArrowUpRight /></RouterLink>
        <TButton theme="default" class="push" @click="open = false">取消</TButton>
        <TButton :disabled="loading || failed || !!invalid" @click="apply">应用选择 · {{ staged.length }}</TButton>
      </footer>
    </Modal>
  </section>
</template>

<style scoped>
.mcp-bind { flex: none }
header, .bound, .group, footer, .search, .tool, a { display: flex; align-items: center; gap: 9px }
header { font-size: 15px; font-weight: 600 }
.manage { font-size: 13px; font-weight: 500; color: var(--secondary); padding: 5px 9px; border-radius: 8px; background: var(--canvas); gap: 5px }
.manage:hover, .tool:hover { background: var(--hover) }
.manage svg, .bound svg, .group svg, .search svg, a svg { width: 15px; height: 15px; flex: none }
.bound { margin-top: 13px }
.glyph, .tick { display: grid; place-items: center; flex: none }
.glyph { width: 31px; height: 31px; background: #e5f6f1; color: #147866; border-radius: 10px }
.local { background: #efedfe; color: #6652b8 }
.name { display: grid; gap: 3px; flex: 1; min-width: 0; overflow-wrap: anywhere }
strong { font-size: 14px; font-weight: 550 }
small, .note { color: var(--muted); font-size: 12px; font-weight: 400; line-height: 1.55; overflow-wrap: anywhere }
.warn { color: #9f5a1b }
p, footer a { color: var(--secondary); font-size: 13px; line-height: 1.65 }
.search { margin: 15px 0 8px; padding: 6px 10px; border-radius: 11px; color: var(--muted); background: var(--canvas) }
input { flex: 1; min-width: 0; border: none; outline: none; background: transparent; color: var(--ink); font-size: 14px }
.search:focus-within, .note input:focus { outline: 1px solid #8791a0 }
.options { max-height: min(44vh, 425px); overflow-y: auto; margin-inline: -8px; padding: 4px 8px 10px; scrollbar-width: thin }
.group { margin: 13px 0 6px; font-size: 13px; font-weight: 550; overflow-wrap: anywhere }
a { min-width: 0; gap: 4px }
a:hover { text-decoration: underline }
.group small { flex: none }
.tool { width: 100%; text-align: left; padding: 9px 8px; align-items: flex-start; border-radius: 9px }
.tool:disabled { opacity: .5 }
.tick { width: 16px; height: 16px; margin-top: 2px; border-radius: 5px; border: 1px solid #c8c9c8 }
.tool[aria-pressed=true] .tick { background: var(--ink); border-color: var(--ink); color: white }
.tick svg { width: 12px; height: 12px }
.note { margin: -2px 0 8px 33px }
.note button { margin-left: 6px }
.note input { display: block; width: 100%; padding: 8px; background: var(--canvas); border-radius: 6px; margin-block: 6px }
summary { cursor: pointer }
footer { margin-top: 18px; flex-wrap: wrap }
</style>
