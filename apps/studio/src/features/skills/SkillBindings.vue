<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowUpRight, BookOpen, Check, ChevronUp, Plus, Search, X } from '@lucide/vue'
import { Button as TButton } from 'tdesign-vue-next'
import { checkSkill, type SkillBinding, type Skill, type DependencyCheck } from '@agent-studio/sdk/skills'
import Modal from '../../components/Modal.vue'
import type { MCPBinding } from '@agent-studio/sdk/mcp'
import SkillMark from './SkillMark.vue'

const bindings = defineModel<SkillBinding[]>({ required: true })
const props = defineProps<{ agent: string; items: Skill[]; loading: boolean; failed: boolean; disabled: boolean; tools: MCPBinding[] }>()
const emit = defineEmits<{ refresh: []; available: [list: Skill[]]; findTool: [name: string] }>()
const open = ref(false)
const query = ref('')
const staged = ref<SkillBinding[]>([])
const checks = ref<Record<string, DependencyCheck | null>>({})
const byId = computed(() => new Map(props.items.map(v => [v.id, v])))
const filtered = computed(() => {
  const term = query.value.trim().toLowerCase()
  return props.items.filter(v => [v.name, v.description, v.version].some(s => s.toLowerCase().includes(term)))
})
const visible = ref(8)
const options = computed(() => filtered.value.slice(0, visible.value))
watch(query, () => { visible.value = 8 })

// 仅检查已绑定和选择器当前展示的版本，刷新后放弃旧结果。
watch([() => props.items, () => props.loading, () => props.tools], () => { checks.value = {} })
watch(() => [bindings.value, props.items, open.value, options.value, props.loading, props.tools], (_, __, cleanup) => {
  if (props.loading) return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  const ids = new Set(bindings.value.map(v => v.version_id))
  if (open.value) for (const item of options.value) ids.add(item.id)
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
  if (!check) return '检查工具权限中…'
  if (!check.available) return '不可用 · 缺少必需工具 ' + check.missing_required_tools.join('、')
  return ''
}
function begin() {
  staged.value = bindings.value.map(v => ({ ...v }))
  query.value = ''
  visible.value = 8
  open.value = true
  emit('refresh')
}
function active(id: string) {
  return staged.value.some(v => v.version_id === id)
}
function sameName(item: Skill) {
  return staged.value.findIndex(v => byId.value.get(v.version_id)?.name === item.name)
}
function toggle(item: Skill) {
  const index = sameName(item)
  if (active(item.id)) staged.value.splice(index, 1)
  else if (index >= 0) staged.value[index].version_id = item.id
  else staged.value.push({ version_id: item.id, preload: false })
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
      <BookOpen />技能 <small>{{ bindings.length || '按步骤完成任务' }}</small>
      <button class="push manage" :disabled="disabled" @click="begin"><Plus />选择技能</button>
    </header>
    <div v-for="(binding, index) in bindings" :key="binding.version_id" class="bound">
      <SkillMark :name="byId.get(binding.version_id)?.name || ''" />
      <div class="name">
        <strong>{{ byId.get(binding.version_id)?.name || binding.version_id.slice(0, 8) }}</strong>
        <small v-if="issue(binding.version_id)" class="warning">{{ issue(binding.version_id) }}</small>
        <small v-else-if="checks[binding.version_id]?.missing_optional_tools.length">可用 · 缺少可选工具 {{ checks[binding.version_id]?.missing_optional_tools.join('、') }}</small>
        <small v-else>v{{ byId.get(binding.version_id)?.version }}</small>
      </div>
      <select v-model="binding.preload" :aria-label="'加载方式 ' + byId.get(binding.version_id)?.name" :disabled="disabled">
        <option :value="false">按需加载</option><option :value="true">预加载</option>
      </select>
      <button v-if="bindings.length > 1" class="icon-button" title="上移" :aria-label="'上移技能 ' + byId.get(binding.version_id)?.name" :disabled="disabled || !index" @click="moveUp(index)"><ChevronUp /></button>
      <button class="icon-button" title="解除绑定" :aria-label="'解除绑定 ' + byId.get(binding.version_id)?.name" :disabled="disabled" @click="bindings = bindings.filter(v => v !== binding)"><X /></button>
    </div>
    <Modal v-if="open" wide title="选择技能" @close="open = false">
      <p>同一技能只绑定一个版本。默认由模型按需读取，也可以在编辑器里改为每轮预加载。</p>
      <div class="search"><Search /><input v-model="query" type="search" autofocus placeholder="搜索名称、描述或版本" aria-label="搜索可绑定技能" /></div>
      <div class="options">
        <p v-if="failed">加载失败，<button class="inline-link" @click="emit('refresh')">重新加载</button></p>
        <p v-else-if="loading">正在读取技能…</p>
        <p v-else-if="!options.length">{{ items.length ? '没有匹配的版本' : '技能库为空，请先导入技能。' }}</p>
        <template v-else>
          <template v-for="v in options" :key="v.id">
          <button class="option" :aria-pressed="active(v.id)" :disabled="!active(v.id) && !!issue(v.id)" @click="toggle(v)">
            <SkillMark :name="v.name" />
            <span class="name">
              <strong>{{ v.name }} <small>v{{ v.version }}</small></strong>
              <span>{{ v.description }}</span>
              <small v-if="issue(v.id)" class="warning">{{ issue(v.id) }}</small>
              <small v-else-if="checks[v.id]?.missing_optional_tools.length">可绑定 · 缺少可选工具 {{ checks[v.id]?.missing_optional_tools.join('、') }}</small>
            </span>
            <span v-if="sameName(v) >= 0 && !active(v.id)" class="replace">换版</span>
            <span class="tick"><Check v-if="active(v.id)" /></span>
          </button>
          <button v-for="tool in checks[v.id]?.missing_required_tools" :key="tool" class="find-tool inline-link"
            @click="emit('findTool', tool)">查找工具 {{ tool }} →</button>
          </template>
          <button v-if="filtered.length > visible" class="inline-link" @click="visible += 8">加载更多</button>
        </template>
      </div>
      <footer>
        <RouterLink :to="{ name: 'skills' }" target="_blank" rel="noopener">技能库 <ArrowUpRight /></RouterLink>
        <button v-if="Object.values(checks).includes(null)" class="inline-link" @click="emit('refresh')">重试检查</button>
        <TButton theme="default" class="push" @click="open = false">取消</TButton>
        <TButton :disabled="loading || failed" @click="bindings = staged; open = false">应用选择 · {{ staged.length }}</TButton>
      </footer>
    </Modal>
  </section>
</template>

<style scoped>
.bindings { flex: none }
.find-tool { margin: 0 0 10px 48px; font-size: 13px; color: #345caa; overflow-wrap: anywhere }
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
.option { width: 100%; text-align: left; gap: 15px; padding: 15px; border-radius: 12px; margin-bottom: 5px }
.option:hover:enabled { background: var(--canvas) }
.option[aria-pressed=true] { background: #f1f4fb }
.option:disabled .name strong { color: var(--muted) }
.tick { border-radius: 50%; width: 21px; height: 21px; display: grid; place-items: center; outline: 1px solid #d5d6dc; flex: none }
.tick .lucide { width: 14px; stroke-width: 2.6 }
.option[aria-pressed=true] .tick { color: white; background: var(--ink); outline: none }
.replace { font-size: 12px; color: var(--secondary) }
footer { margin-top: 18px }
footer a { display: inline-flex; align-items: center; gap: 2px }
@media (max-width: 560px) {
  .option { padding: 10px 5px; gap: 9px }
  .option .skill-mark { display: none }
  .bound .skill-mark { display: none }
  footer { flex-wrap: wrap }
}
</style>
