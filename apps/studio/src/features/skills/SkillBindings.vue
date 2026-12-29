<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowUpRight, BookOpen, Check, ChevronDown, ChevronUp, Plus, Search, X } from '@lucide/vue'
import { Button as TButton } from 'tdesign-vue-next'
import { checkSkill, type SkillBinding, type Skill, type DependencyCheck } from '@agent-studio/sdk/skills'
import Modal from '../../components/Modal.vue'
import { getMcpOptions, type MCPBinding, type MCPOption } from '@agent-studio/sdk/mcp'
import SkillMark from './SkillMark.vue'

const bindings = defineModel<SkillBinding[]>({ required: true })
const props = defineProps<{ agent: string; items: Skill[]; loading: boolean; failed: boolean; disabled: boolean; tools: MCPBinding[] }>()
const emit = defineEmits<{ refresh: []; available: [list: Skill[]]; 'update:tools': [list: MCPBinding[]] }>()
const open = ref(false)
const query = ref('')
const staged = ref<SkillBinding[]>([])
const checks = ref<Record<string, DependencyCheck | null>>({})
const byId = computed(() => new Map(props.items.map(v => [v.id, v])))
const versions = ref<Record<string, string>>({})
const visible = ref(8)
// 接口按发布时间倒序排列。同名技能只占一行，已绑定版本优先于新发布版本。
const groups = computed(() => {
  const rows = new Map<string, Skill[]>()
  for (const v of props.items) {
    if (!rows.has(v.name)) rows.set(v.name, [])
    rows.get(v.name)!.push(v)
  }
  return rows
})
const filtered = computed(() => {
  const term = query.value.trim().toLowerCase()
  return [...groups.value.values()].flatMap(list => {
    const match = list.find(v => [v.name, v.description, v.version].some(s => s.toLowerCase().includes(term)))
    if (!match) return []
    const pinned = staged.value.find(b => byId.value.get(b.version_id)?.name === match.name)
    const id = versions.value[match.name] ?? pinned?.version_id
    return [list.find(v => v.id === id) ?? (term ? match : list.find(v => v.enabled) ?? match)]
  })
})
const options = computed(() => filtered.value.slice(0, visible.value))
watch(query, () => { visible.value = 8 })

// 应用选择会同时关闭弹窗并补齐工具。先清掉旧权限结果，再检查本次绑定。
watch([() => props.agent, () => props.items, () => props.loading, () => props.tools], () => {
  checks.value = {}
}, { flush: 'sync' })
watch(() => [props.agent, bindings.value, props.items, open.value, options.value, staged.value.map(b => b.version_id), props.loading, props.tools], (_, __, cleanup) => {
  if (props.loading) return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  const ids = new Set(bindings.value.map(v => v.version_id))
  if (open.value) {
    for (const item of options.value) ids.add(item.id)
    for (const item of staged.value) ids.add(item.version_id)
  }
  for (const id of ids) {
    if (!byId.value.get(id)?.enabled || id in checks.value) continue
    checkSkill(id, props.agent, controller.signal, props.tools)
      .then(result => { if (!controller.signal.aborted) checks.value[id] = result })
      .catch(() => { if (!controller.signal.aborted) checks.value[id] = null })
  }
}, { immediate: true })
watch(() => bindings.value.flatMap(({ version_id }) => {
  const v = byId.value.get(version_id)
  return v?.enabled && checks.value[version_id]?.available ? [v] : []
}), list => emit('available', list), { immediate: true })

function issue(id: string) {
  if (props.loading) return '正在读取…'
  if (props.failed) return '目录加载失败'
  const v = byId.value.get(id)
  const check = checks.value[id]
  if (!v) return '版本不存在'
  if (!v.enabled || check?.enabled === false) return '已停用'
  if (check === null) return '依赖检查失败，请重试'
  if (check && !check.available) return '不可用 · 缺少必需工具 ' + check.missing_required_tools.join('、')
  return ''
}
const catalog = ref<MCPOption[]>([])
const readingTools = ref(false)
watch(open, (value, _, cleanup) => {
  catalog.value = []
  if (!value) return
  readingTools.value = true
  const controller = new AbortController()
  cleanup(() => controller.abort())
  getMcpOptions(props.agent, controller.signal)
    .then(result => { if (!controller.signal.aborted) catalog.value = result.tools })
    .catch(() => { /* 目录失败时保留缺失提示，仍允许保存技能。 */ })
    .finally(() => { if (!controller.signal.aborted) readingTools.value = false })
})

function begin() {
  staged.value = bindings.value.map(b => ({ ...b }))
  versions.value = {}
  query.value = ''
  visible.value = 8
  open.value = true
  emit('refresh')
}
function active(id: string) {
  return staged.value.some(b => b.version_id === id)
}
function toggle(item: Skill) {
  const index = staged.value.findIndex(b => b.version_id === item.id)
  if (index >= 0) staged.value.splice(index, 1)
  else staged.value.push({ version_id: item.id, preload: false })
}
function changeVersion(item: Skill, event: Event) {
  const id = (event.target as HTMLSelectElement).value
  versions.value[item.name] = id
  const entry = staged.value.find(b => b.version_id === item.id)
  if (entry) entry.version_id = id
}

// 仅在用户新选或换版时补齐唯一匹配的必需工具，不覆盖已有别名或已变更的定义。
function matchingTools(id: string) {
  if (bindings.value.some(b => b.version_id === id)) return []
  return (checks.value[id]?.missing_required_tools ?? []).flatMap(name => {
    if (!/^[A-Za-z_][A-Za-z0-9_-]{0,63}$/.test(name) || name.startsWith('mcp_')) return []
    const candidates = catalog.value.filter(t => t.enabled && !t.stale && t.tool_name === name)
    if (candidates.length !== 1 || props.tools.some(t => t.skill_alias === name)) return []
    const match = candidates[0]
    const old = props.tools.find(t => t.server_id === match.server_id && t.tool_name === name)
    if (old && (old.skill_alias || old.definition_id !== match.definition_id)) return []
    return [match]
  })
}
function warning(id: string) {
  const missing = checks.value[id]?.missing_required_tools
  if (!missing?.length) return issue(id)
  const linked = matchingTools(id)
  const rest = missing.filter(name => !linked.some(t => t.tool_name === name))
  return rest.length ? '不可用 · 缺少必需工具 ' + rest.join('、') : ''
}
const pending = computed(() => readingTools.value || staged.value.some(b =>
  byId.value.get(b.version_id)?.enabled && !(b.version_id in checks.value)))

// 只合并最终勾选的技能。取消、切换版本或移除选项不会留下临时工具。
function apply() {
  const tools = props.tools.slice()
  for (const b of staged.value) {
    for (const t of matchingTools(b.version_id)) {
      const index = tools.findIndex(v => v.server_id === t.server_id && v.tool_name === t.tool_name)
      const grant = { server_id: t.server_id, tool_name: t.tool_name, definition_id: t.definition_id, skill_alias: t.tool_name }
      if (index < 0) tools.push(grant)
      else tools[index] = grant
    }
  }
  emit('update:tools', tools)
  bindings.value = staged.value
  open.value = false
}

function moveUp(index: number) {
  const list = bindings.value.slice()
  list.splice(index - 1, 0, ...list.splice(index, 1))
  bindings.value = list
}
</script>

<template>
  <section class="bindings">
    <header>
      <BookOpen />技能 <small v-if="bindings.length">{{ bindings.length }}</small>
      <button class="push manage" :disabled="disabled" @click="begin"><Plus />选择技能</button>
    </header>
    <div v-for="(binding, index) in bindings" :key="binding.version_id" class="bound">
      <SkillMark />
      <div class="name">
        <strong>{{ byId.get(binding.version_id)?.name || binding.version_id.slice(0, 8) }}</strong>
        <small v-if="issue(binding.version_id)" class="warning">{{ issue(binding.version_id) }}</small>
        <small v-else>v{{ byId.get(binding.version_id)?.version }}</small>
      </div>
      <select v-model="binding.preload" :aria-label="'加载方式 ' + byId.get(binding.version_id)?.name" :disabled="disabled">
        <option :value="false">按需加载</option><option :value="true">预加载</option>
      </select>
      <button v-if="bindings.length > 1" class="icon-button" title="上移" :aria-label="'上移技能 ' + byId.get(binding.version_id)?.name" :disabled="disabled || !index" @click="moveUp(index)"><ChevronUp /></button>
      <button class="icon-button" title="解除绑定" :aria-label="'解除绑定 ' + byId.get(binding.version_id)?.name" :disabled="disabled" @click="bindings = bindings.filter(v => v !== binding)"><X /></button>
    </div>
    <Modal v-if="open" wide title="选择技能" @close="open = false">
      <div class="search"><Search /><input v-model="query" type="search" autofocus placeholder="搜索名称、描述或版本" aria-label="搜索可绑定技能" /></div>
      <div class="options">
        <p v-if="failed">加载失败，<button class="inline-link" @click="emit('refresh')">重新加载</button></p>
        <p v-else-if="loading">正在读取技能…</p>
        <p v-else-if="!options.length">{{ items.length ? '没有匹配的版本' : '技能库为空，请先导入技能。' }}</p>
        <template v-else>
          <div v-for="v in options" :key="v.name" class="option" :class="{ selected: active(v.id) }">
            <button class="pick" :aria-pressed="active(v.id)" :disabled="!active(v.id) && !v.enabled" @click="toggle(v)">
              <SkillMark />
              <span class="name">
                <strong>{{ v.name }}</strong>
                <span :title="v.description">{{ v.description }}</span>
                <small v-if="warning(v.id)" class="warning">{{ warning(v.id) }}</small>
                <small v-else-if="active(v.id) && matchingTools(v.id).length">
                  同时添加 {{ matchingTools(v.id).map(t => t.server_name + ' · ' + t.tool_name).join('、') }}
                </small>
              </span>
              <span class="tick"><Check v-if="active(v.id)" /></span>
            </button>
            <label v-if="(groups.get(v.name)?.length ?? 0) > 1" class="version">
              <select :value="v.id" :aria-label="v.name + ' 版本'" @change="changeVersion(v, $event)">
                <option v-for="item in groups.get(v.name)" :key="item.id" :value="item.id" :disabled="!item.enabled">
                  v{{ item.version }}{{ item.enabled ? '' : ' · 已停用' }}
                </option>
              </select>
              <ChevronDown />
            </label>
            <small v-else class="version">v{{ v.version }}</small>
          </div>
          <button v-if="filtered.length > visible" class="inline-link" @click="visible += 8">加载更多</button>
        </template>
      </div>
      <footer>
        <RouterLink :to="{ name: 'skills' }" target="_blank" rel="noopener">技能库 <ArrowUpRight /></RouterLink>
        <button v-if="Object.values(checks).includes(null)" class="inline-link" @click="emit('refresh')">重试检查</button>
        <TButton theme="default" class="push" @click="open = false">取消</TButton>
        <TButton :disabled="loading || failed || pending" @click="apply">应用选择 · {{ staged.length }}</TButton>
      </footer>
    </Modal>
  </section>
</template>

<style scoped>
.bindings { flex: none }
header, .bound, footer, .search { display: flex; align-items: center; gap: 9px }
header { font-size: 15px; font-weight: 600 }
small { color: var(--muted); font-size: 12px; font-weight: 400 }
.manage { font-weight: 500; font-size: 13px; color: var(--secondary); padding: 5px 9px; border-radius: 8px; background: var(--canvas); gap: 5px }
.manage:hover, select:hover { background: #ebebea }
.manage .lucide, .bound .lucide, a .lucide { width: 15px; height: 15px }
.bound { margin-top: 14px; gap: 6px }
.bound .skill-mark { width: 31px; height: 31px; margin-right: 5px }
.bound .icon-button { flex: none; width: 25px }
.name { display: grid; flex: 1; min-width: 0; gap: 2px; overflow-wrap: anywhere }
.name strong { font-weight: 550; font-size: 14px; color: var(--ink) }
.name span, p, footer a { font-size: 13px; color: var(--secondary); line-height: 1.7 }
select { border: 0; background: var(--canvas); color: var(--secondary); cursor: pointer; border-radius: 8px; padding: 6px; font: inherit; font-size: 12px }
.warning { color: #9f5a1b }
.search { margin: 18px 0 12px; padding: 11px 13px; color: var(--muted); background: var(--canvas); border-radius: 10px }
.search input { padding: 0; background: transparent; flex: 1; min-width: 0; color: var(--ink); border: none; outline: 0 }
.search:focus-within { outline: 1px solid #aaaeb4 }
.options { max-height: 48dvh; overflow: auto; scrollbar-width: thin; padding: 4px }
.options p { padding: 20px 0; text-align: center }
.option { position: relative; margin-bottom: 3px; border-radius: 10px }
.option:hover { background: #fafafa }
.option.selected { background: #f4f4f4 }
.pick { width: 100%; text-align: left; gap: 12px; padding: 14px 12px; border-radius: inherit }
.pick:disabled { opacity: .6 }
.pick .name { margin-right: 101px }
.pick .name span { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden }
.version { position: absolute; right: 46px; top: 50%; transform: translateY(-50%); display: flex; align-items: center; max-width: 96px; font-size: 12px; font-variant-numeric: tabular-nums }
small.version { padding-right: 10px }
.version select { appearance: none; width: 100%; background: transparent; padding: 5px 20px 5px 7px; text-overflow: ellipsis }
.version select:hover { background: #e9e9e9 }
.version svg { position: absolute; right: 4px; pointer-events: none; width: 13px }
.tick { border-radius: 50%; width: 21px; height: 21px; display: grid; place-items: center; outline: 1px solid #d5d6dc; flex: none }
.tick .lucide { width: 14px; stroke-width: 2.6 }
.option.selected .tick { color: white; background: var(--ink); outline: none }

footer { margin-top: 18px }
footer a { display: inline-flex; align-items: center; gap: 2px }
@media (max-width: 560px) {
  .pick { padding: 12px 6px; align-items: start }
  .pick .name { margin-right: 0 }
  .pick .name strong { padding-right: 83px }
  .version { right: 34px; top: 21px; max-width: 81px }
  .option .skill-mark { display: none }
  .bound .skill-mark { display: none }
  footer { flex-wrap: wrap }
}
</style>
