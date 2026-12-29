<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowRight, ChevronRight, Trash2, Users } from '@lucide/vue'
import { Button as TButton } from 'tdesign-vue-next'
import { ApiError } from '@agent-studio/sdk/agents'
import {
  deleteSkill, deleteVersion, getSkill, restoreVersion, skillHistory, switchSkill,
  type Skill, type SkillDetail, type SkillHistory,
} from '@agent-studio/sdk/skills'
import Modal from '../../components/Modal.vue'
import { compareSkills } from './skillDiff'

const props = defineProps<{ initial: Skill; removing: boolean }>()
const emit = defineEmits<{ close: []; removed: []; view: [id: string] }>()
const router = useRouter()
const history = shallowRef<SkillHistory>()
const versions = computed(() => history.value?.versions ?? [])
const refs = computed(() => history.value?.references ?? [])
const selected = ref(props.initial.id)
const current = computed(() => versions.value.find(v => v.id === selected.value))
const version = (id: string) => versions.value.find(v => v.id === id)?.version
const linked = (id: string) => refs.value.filter(a => a.version_id === id)
const base = ref('')
const detail = shallowRef<SkillDetail>()
const other = shallowRef<SkillDetail>()
const changes = computed(() => detail.value && other.value ? compareSkills(other.value, detail.value) : [])
const origin: Record<string, string> = { editor: '在线创建', upload: '文件上传', directory: '目录导入', restore: '历史恢复', legacy: '早期版本' }
const date = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
const chosen = ref<string[]>([])
const affected = computed(() => refs.value.filter(a => chosen.value.includes(a.agent_id)))
const eligible = computed(() => refs.value.filter(a => a.version_id !== selected.value))
// 按发布时间判断是否为回退，允许用户按自己的规则编写版本号。
const rollback = computed(() => {
  const index = versions.value.findIndex(v => v.id === selected.value)
  return eligible.value.every(a => versions.value.findIndex(v => v.id === a.version_id) < index)
})
type Action = 'restore' | 'switch' | 'version' | 'all'
const action = ref<Action>()
const blocking = computed(() => action.value === 'all' ? refs.value : action.value === 'version' ? linked(selected.value) : [])
const busy = ref(false)
const error = ref('')
const failed = ref(false)
const notice = ref('')

function choose(id: string) {
  selected.value = id
  const index = versions.value.findIndex(v => v.id === id)
  base.value = (versions.value[index + 1] ?? versions.value[index - 1])?.id ?? ''
  notice.value = ''
}

async function load() {
  error.value = ''
  try {
    history.value = await skillHistory(props.initial.name)
    if (!current.value) { emit('removed'); return }
    choose(selected.value)
    if (props.removing) ask('all')
  } catch { error.value = '无法读取版本历史，请重试' }
}
onMounted(load)

// 选择旧版本时，差异方向即从对照版本切到目标版本时将发生的变化。
watch([current, base], async ([v, id], _, cleanup) => {
  detail.value = other.value = undefined
  failed.value = false
  if (!v) return
  const controller = new AbortController()
  const { signal } = controller
  cleanup(() => controller.abort())
  try {
    const [target, source] = await Promise.all([getSkill(v.id, signal), id ? getSkill(id, signal) : undefined])
    if (!signal.aborted) { detail.value = target; other.value = source }
  } catch { if (!signal.aborted) failed.value = true }
})

function ask(kind: Action) {
  chosen.value = []
  action.value = kind
  notice.value = error.value = ''
}
function cancel() {
  action.value = undefined
  error.value = ''
  if (props.removing) emit('close')
}

// 仅提交勾选的 Agent 及打开窗口时的修订号，冲突时不自动重放。
async function confirm() {
  const v = current.value
  const data = history.value
  if (!v || !data || busy.value || blocking.value.length) return
  busy.value = true
  error.value = ''
  try {
    if (action.value === 'restore') {
      const draft = await restoreVersion(v, data.draft)
      await router.push({ name: 'skill-editor', query: { draft: draft.id } })
    } else if (action.value === 'switch') {
      const names = affected.value.map(a => a.name)
      await switchSkill(v, affected.value)
      action.value = undefined
      await load()
      notice.value = names.join('、') + ' 已切换至 v' + v.version
    } else {
      if (action.value === 'all') await deleteSkill(v.name, data)
      else await deleteVersion(v)
      emit('removed')
    }
  } catch (e) { error.value = e instanceof ApiError ? e.message : '操作失败，请重试' }
  finally { busy.value = false }
}
</script>

<template>
  <Modal v-if="!removing || !action" wide title="版本历史" @close="emit('close')">
    <div v-if="error && !action" role="alert" class="problem-text">{{ error }} <button @click="load">刷新</button></div>
    <div v-else-if="current" class="history">
      <nav aria-label="历史版本">
        <button v-for="v in versions" :key="v.id" :aria-pressed="selected === v.id" @click="choose(v.id)">
          <strong>v{{ v.version }}</strong><small v-if="!v.enabled">已停用</small>
          <small v-else-if="linked(v.id).length"><Users />{{ linked(v.id).length }}</small>
          <time>{{ date.format(new Date(v.created_at)) }}</time>
        </button>
      </nav>
      <section :key="selected">
        <div class="row">
          <strong>{{ current.name }}</strong>
          <button class="inline-link push" @click="emit('view', selected)">查看原文<ChevronRight /></button>
        </div>
        <small>{{ origin[current.origin] }} · {{ current.enabled ? '已启用' : '已停用' }}</small>
        <p v-if="notice" class="ok" role="status">{{ notice }}</p>
        <p v-if="linked(selected).length">使用中 · {{ linked(selected).map(a => a.name).join('、') }}</p>
        <p v-else>暂无智能体使用</p>
        <div v-if="base" class="row compare">对比
          <select v-model="base" aria-label="对照版本">
            <option v-for="v in versions.filter(v => v.id !== selected)" :key="v.id" :value="v.id">v{{ v.version }}</option>
          </select>
          <ArrowRight /> v{{ current.version }}
        </div>
        <p v-if="failed" role="alert">读取失败，<button class="inline-link" @click="load">刷新</button></p>
        <p v-else-if="!detail">正在读取…</p>
        <template v-else>
          <details v-if="detail.required_tools.length || detail.optional_tools.length" :open="!base">
            <summary>工具依赖 · {{ detail.required_tools.length + detail.optional_tools.length }}</summary>
            <p v-if="detail.required_tools.length">必需 · {{ detail.required_tools.join('、') }}</p>
            <p v-if="detail.optional_tools.length">可选 · {{ detail.optional_tools.join('、') }}</p>
          </details>
          <p v-if="!base">{{ detail.description }}</p>
          <p v-else-if="!changes.length">两个版本的内容相同</p>
          <details v-for="part in changes" :key="part.name" open>
            <summary>{{ part.name }} <small>{{ part.label }}</small></summary>
            <pre v-for="(line, i) in part.lines" :key="i" :class="line.added ? 'add' : 'remove'"><span>{{ line.added ? '+' : '−' }}</span>{{ line.text }}</pre>
          </details>
        </template>
      </section>
    </div>
    <p v-else>读取中…</p>
    <footer v-if="current">
      <button class="trash" @click="ask('version')"><Trash2 />删除此版本</button>
      <TButton class="push" theme="default" @click="ask('restore')">恢复到草稿</TButton>
      <TButton v-if="eligible.length" :disabled="!current.enabled" @click="ask('switch')">{{ rollback ? '回退指定智能体' : '应用到智能体' }}</TButton>
    </footer>
  </Modal>
  <Modal v-if="action && current" :busy="busy" @close="cancel"
    :title="({ restore: '恢复到草稿？', switch: '切换智能体使用的版本', version: '删除此版本？', all: '删除整个技能？' })[action]">
    <strong>{{ current.name }}{{ action === 'all' ? '' : ' · v' + current.version }}</strong>
    <template v-if="blocking.length">
      <p>请先解除以下智能体的绑定</p>
      <p v-for="a in blocking" :key="a.agent_id">
        <RouterLink class="inline-link" :to="{ name: 'agent', params: { id: a.agent_id } }">{{ a.name }} · v{{ version(a.version_id) }}<ChevronRight /></RouterLink>
      </p>
    </template>
    <template v-else-if="action === 'switch'">
      <p>仅勾选的智能体从下一轮起生效。</p>
      <label v-for="a in eligible" :key="a.agent_id">
        <input v-model="chosen" type="checkbox" :value="a.agent_id" />{{ a.name }}
        <small class="push">v{{ version(a.version_id) }} <ArrowRight /> v{{ current.version }}</small>
      </label>
    </template>
    <p v-else-if="action === 'restore'">{{ history?.draft ? '将覆盖现有草稿。' : '将创建一份新草稿。' }}已绑定的智能体保持不变。</p>
    <p v-else>{{ action === 'all' ? '将移除全部 ' + versions.length + ' 个版本' + (history?.draft ? '和草稿' : '') : '仅移除此版本' }}，删除后无法在技能库恢复。</p>
    <p v-if="error" role="alert" class="problem-text">{{ error }}</p>
    <footer>
      <TButton theme="default" :disabled="busy" @click="cancel">{{ blocking.length ? '知道了' : '取消' }}</TButton>
      <TButton v-if="!blocking.length" :theme="['all','version'].includes(action) ? 'danger' : 'primary'"
        :loading="busy" :disabled="action === 'switch' && !chosen.length" @click="confirm">
        {{ action === 'switch' ? '确认切换 · ' + chosen.length : action === 'restore' ? '恢复并编辑' : '确认删除' }}
      </TButton>
    </footer>
  </Modal>
</template>

<style scoped>
.history { display: grid; grid-template-columns: 180px 1fr; gap: 24px; height: min(55vh,460px); grid-template-rows: minmax(0,1fr) }
nav, section { min-width: 0; overflow: auto; scrollbar-width: thin; padding-right: 6px }
nav button { display: grid; grid-template-columns: 1fr auto; gap: 6px; padding: 13px; border-radius: 12px; width: 100%; text-align: left; margin-bottom: 3px }
nav button:hover, label:hover { background: var(--hover) }
nav button[aria-pressed=true] { background: #efefed }
time, small, p, .trash, .inline-link { color: var(--secondary); font-size: 13px }
small, time { color: var(--muted); font-size: 12px }
time { grid-column: 1/-1 }
strong, summary { font-weight: 550; overflow-wrap: anywhere }
p { margin: 12px 0; line-height: 1.6; overflow-wrap: anywhere }
.row, small, label, .trash, .inline-link, footer { display: flex; align-items: center; gap: 7px }
.row { margin: 6px 0; flex-wrap: wrap }
svg { width: 15px; height: 15px }
.compare { margin-top: 20px; padding-block: 12px; border-block: 1px solid var(--line); font-size: 13px; font-variant-numeric: tabular-nums }
select { background: var(--canvas); border: none; padding: 5px 8px; border-radius: 7px; color: inherit }
summary { font-size: 13px; padding: 12px 0 8px; cursor: pointer }
summary small { display: inline; margin-left: 5px }
pre { margin: 0; padding: 6px 12px; display: flex; gap: 10px; white-space: pre-wrap; overflow-wrap: anywhere; font: 13px/1.65 ui-monospace, monospace }
.add { background: #edf8f2; color: #186344 }
.remove { background: #fdf0f0; color: #953433 }
.ok { color: #107052 }
label { padding: 10px; border-radius: 9px; cursor: pointer; overflow-wrap: anywhere }
label small { flex: none }
input { accent-color: var(--ink) }
footer { justify-content: flex-end; margin-top: 20px; flex-wrap: wrap }
.trash:hover { color: #ae352e }
@media(max-width: 650px) {
  .history { grid-template-columns: minmax(0,1fr); grid-template-rows: auto minmax(0,1fr); gap: 10px }
  nav { display: flex; gap: 5px }
  nav button { padding: 8px; min-width: max-content }
  time { display: none }
  footer { gap: 5px }
  footer .t-button { padding-inline: 9px }
}
</style>
