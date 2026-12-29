<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Button as TButton } from 'tdesign-vue-next'
import { ArrowLeft, BookOpen, Check, ChevronDown, ChevronRight, Copy, FileCode2, Files, History, Trash2, ListFilter, Plus, RefreshCw, Search } from '@lucide/vue'
import { followSkillLink, markdown } from './skillMarkdown'
import SkillHistory from './SkillHistory.vue'
import { discardDraft, getSkill, listSkillDrafts, setSkillEnabled, type Skill, type SkillDetail, type SkillDraftSummary } from '@agent-studio/sdk/skills'
import Modal from '../../components/Modal.vue'
import { useCopy } from '../editor/useCopy'
import ImportSkill from './ImportSkill.vue'
import UploadSkill from './UploadSkill.vue'
import SkillMark from './SkillMark.vue'
import { useSkills } from './useSkills'

const route = useRoute()
const router = useRouter()
const { copy, feedback } = useCopy()
const { items, matches, loading, failed, query, load } = useSkills()
const status = ref('all')
const drafts = ref<SkillDraftSummary[]>([])
const draftError = ref(false)
const visibleDrafts = computed(() => ['all', 'draft'].includes(status.value)
  ? drafts.value.filter(d => d.name.includes(query.value.trim().toLowerCase())) : [])
const existing = computed(() => drafts.value.find(d => d.name === detail.value?.name))

async function loadDrafts() {
  try {
    drafts.value = await listSkillDrafts()
    draftError.value = false
  } catch {
    draftError.value = true
  }
}
onMounted(loadDrafts)

function edit(draft?: SkillDraftSummary, from?: string) {
  void router.push({ name: 'skill-editor', query: draft ? { draft: draft.id } : { from } })
}
const filtered = computed(() => matches.value.filter(v => status.value === 'all' || (status.value !== 'draft' && v.enabled === (status.value === 'active'))))
// 默认每个技能显示最新匹配版本，仍可从历史记录直接打开原文。
const entries = computed(() => {
  const seen = new Map<string, Skill>()
  for (const v of filtered.value) if (!seen.has(v.name) || v.id === route.query.version) seen.set(v.name, v)
  return [...seen.values()]
})
const history = ref<Skill>()
const removing = ref(false)
const discarded = ref<SkillDraftSummary>()
async function discard() {
  if (!discarded.value || saving.value) return
  saving.value = true
  try {
    await discardDraft(discarded.value)
    discarded.value = undefined
    await loadDrafts()
  } catch { toggleError.value = '草稿可能已变化，请刷新后重试' }
  finally { saving.value = false }
}
function removed() {
  const name = history.value?.name
  history.value = undefined
  void Promise.all([load(), loadDrafts()]).then(() => {
    const next = filtered.value.find(v => v.name === name)
    if (next) select(next.id)
    else { mobileDetail.value = false; void router.replace({ name: 'skills' }) }
  })
}
const selected = computed(() => filtered.value.find(v => v.id === route.query.version) ?? filtered.value[0])
const detail = ref<SkillDetail>()
const importing = ref(false)
const uploading = ref(false)
const confirming = ref<Skill>()
const saving = ref(false)
const error = ref('')
const toggleError = ref('')
const file = ref('')
const source = ref(false)
const retry = ref(0)
const mobileDetail = ref(!!route.query.version)
const documentPane = ref<HTMLElement>()
const files = computed(() => Object.keys(detail.value?.resources ?? {}))
const contents = computed(() => (file.value ? detail.value?.resources[file.value] : detail.value?.instructions) ?? '')
const rendered = computed(() => markdown.render(contents.value))
const date = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'short', day: 'numeric' })

// 窄屏的标题和正文共同滚动，从正文链接进入资料时回到顶部。
watch([file, source, selected], () => documentPane.value?.scrollTo(0, 0), { flush: 'post' })

// 切换版本时丢弃迟到响应，避免把上一版正文放在新版本标题下。
watch([selected, retry], async ([item], _, onCleanup) => {
  detail.value = undefined
  error.value = ''
  file.value = ''
  source.value = false
  if (!item) return
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  try {
    const result = await getSkill(item.id, controller.signal)
    if (!controller.signal.aborted) {
      item.enabled = result.enabled
      detail.value = result
    }
  } catch {
    if (!controller.signal.aborted) error.value = '暂时无法读取这个版本'
  }
}, { immediate: true })

function select(id: string) {
  mobileDetail.value = true
  void router.replace({ name: 'skills', query: { version: id } })
}
async function imported(item: SkillDetail) {
  importing.value = false
  query.value = ''
  status.value = 'all'
  select(item.id)
  await load()
}
async function toggle() {
  const target = confirming.value
  if (!target || saving.value) return
  saving.value = true
  try {
    const result = await setSkillEnabled(target.id, !target.enabled)
    target.enabled = result.enabled
    if (detail.value?.id === target.id) detail.value.enabled = result.enabled
    confirming.value = undefined
    if (status.value !== 'all') mobileDetail.value = false
  } catch {
    toggleError.value = '状态更新失败，请刷新后重试。'
  } finally {
    saving.value = false
  }
}

// Markdown 内的本地链接只允许切换到当前快照中的资源。
function follow(event: MouseEvent) {
  followSkillLink(event, files.value, key => {
    if (key) file.value = key
  })
}
</script>

<template>
  <main class="page library" :class="{ inspecting: mobileDetail && selected }">
    <header class="page-title">
      <h1>技能</h1><span class="total">{{ new Set(items.map(v => v.name)).size + drafts.length }}</span>
      <button class="push icon-button" title="刷新" aria-label="刷新技能" :disabled="loading" @click="load(); loadDrafts()"><RefreshCw /></button>
      <TButton theme="default" @click="uploading = true">导入技能</TButton>
      <TButton @click="edit()"><Plus />新建技能</TButton>
    </header>
    <p v-if="draftError" class="problem-text">草稿读取失败。<button class="inline-link" @click="loadDrafts">重试</button></p>
    <div v-if="failed" class="state" role="alert">加载技能失败<button class="inline-link" @click="load">重新加载</button></div>
    <div v-else-if="!items.length && !drafts.length" class="state"><BookOpen />{{ loading ? '正在读取技能…' : '还没有技能，创建或导入你的第一个技能。' }}</div>
    <div v-else class="browser">
      <section class="catalog" aria-label="技能版本">
        <div class="searchbar">
          <label><Search /><input v-model="query" type="search" placeholder="搜索技能或版本" aria-label="搜索技能或版本" /></label>
          <label class="filter" :class="{ active: status !== 'all' }" title="筛选状态"><ListFilter />
            <select v-model="status" aria-label="筛选状态"><option value="all">全部状态</option><option value="draft">仅草稿</option><option value="active">仅已启用</option><option value="inactive">仅已停用</option></select>
          </label>
        </div>
        <div class="list">
          <div v-for="d in visibleDrafts" :key="d.id" class="draft-entry">
          <button class="entry" @click="edit(d)">
            <SkillMark />
            <span><strong>{{ d.name }}</strong><small><b>草稿</b>{{ date.format(new Date(d.updated_at)) }} 编辑</small></span>
          </button>
          <button class="icon-button" :aria-label="'删除草稿 ' + d.name" title="删除草稿" @click="discarded = d; toggleError = ''"><Trash2 /></button>
          </div>
          <button v-for="v in entries" :key="v.id" class="entry" :aria-pressed="v.id === selected?.id" @click="select(v.id)">
            <SkillMark />
            <span><strong>{{ v.name }}</strong><span class="excerpt">{{ v.description }}</span>
              <small>v{{ v.version }} <i :class="{ live: v.enabled }" />{{ v.enabled ? '已启用' : '已停用' }}</small>
            </span><ChevronRight class="drill" />
          </button>
          <div v-if="!filtered.length && !visibleDrafts.length" class="state">没有匹配的技能<button class="inline-link" @click="query = ''; status = 'all'">清除筛选</button></div>
        </div>
      </section>
      <section v-if="selected" ref="documentPane" class="document" aria-label="版本详情">
        <button class="back" @click="mobileDetail = false; router.replace({ name: 'skills' })"><ArrowLeft />全部技能</button>
        <div v-if="error" class="state" role="alert">{{ error }}<button class="inline-link" @click="retry++">重试</button></div>
        <template v-else-if="detail">
          <div class="meta">
            <span>v{{ detail.version }}</span><span>{{ date.format(new Date(detail.created_at)) }}</span>
            <button role="switch" class="enable" :aria-checked="detail.enabled" aria-label="启用当前版本"
              @click="confirming = selected; toggleError = ''">{{ detail.enabled ? '已启用' : '已停用' }}<i /></button>
            <button class="revise" @click="edit(existing, detail.id)">{{ existing ? '继续编辑' : '编辑新版' }}</button>
          </div>
          <div class="heading"><h2>{{ detail.name }}</h2>
            <button class="past push" @click="removing = false; history = detail"><History />版本历史</button>
            <button class="icon-button" aria-label="删除技能" title="删除技能" @click="removing = true; history = detail"><Trash2 /></button>
          </div>
          <p class="intro">{{ detail.description }}</p>
          <div v-if="detail.required_tools.length || detail.optional_tools.length" class="dependencies">
            <span v-if="detail.required_tools.length">必需 · {{ detail.required_tools.join('、') }}</span>
            <span v-if="detail.optional_tools.length">可选 · {{ detail.optional_tools.join('、') }}</span>
          </div>
          <div class="tools">
            <button :aria-pressed="!file" @click="file = ''"><BookOpen />执行指令</button>
            <button :aria-pressed="!!file" :disabled="!files.length" @click="file = files[0] ?? ''"><Files />引用资料 <small>{{ files.length }}</small></button>
            <small v-if="feedback && feedback !== '已复制'" class="push" role="status">{{ feedback }}</small>
            <button class="icon-button push" :title="source ? '查看排版' : '查看 Markdown'" :aria-pressed="source" aria-label="切换 Markdown 源文" @click="source = !source"><FileCode2 /></button>
            <button class="icon-button" title="复制内容" aria-label="复制内容" @click="copy(contents)"><Check v-if="feedback === '已复制'" /><Copy v-else /></button>
          </div>
          <label v-if="file" class="file"><Files /><select v-model="file" aria-label="选择引用资料"><option v-for="key in files" :key="key">{{ key }}</option></select><ChevronDown /></label>
          <section :key="detail.id + file + source" class="reader" tabindex="0" aria-label="技能内容">
            <pre v-if="source">{{ contents }}</pre>
            <article v-else @click="follow" v-html="rendered"></article>
          </section>
        </template>
        <div v-else class="state" role="status">读取版本中…</div>
      </section>
      <section v-else-if="visibleDrafts.length" class="document draft-state">
        <BookOpen />选择草稿继续编辑，发布后即可绑定智能体。
      </section>
    </div>
    <UploadSkill v-if="uploading" :drafts="drafts" :versions="items" @close="uploading = false"
      @legacy="uploading = false; importing = true" @edit="edit($event)" />
    <ImportSkill v-if="importing" @close="importing = false" @imported="imported" />
    <SkillHistory v-if="history" :initial="history" :removing="removing" @close="history = undefined"
      @removed="removed" @view="history = undefined; query = ''; status = 'all'; select($event)" />
    <Modal v-if="discarded" title="删除草稿？" :busy="saving" @close="discarded = undefined">
      <p>「{{ discarded.name }}」的草稿将永久删除，已发布版本不受影响。</p>
      <p v-if="toggleError" role="alert" class="problem-text">{{ toggleError }}</p>
      <footer><TButton theme="default" :disabled="saving" @click="discarded = undefined">取消</TButton>
        <TButton theme="danger" :loading="saving" @click="discard">确认删除</TButton></footer>
    </Modal>
    <Modal v-if="confirming" :title="confirming.enabled ? '停用这个版本？' : '启用这个版本？'" :busy="saving" @close="confirming = undefined">
      <strong>{{ confirming.name }} · v{{ confirming.version }}</strong>
      <p class="intro">{{ confirming.enabled ? '保留已有绑定，下一轮对话起停用。' : '下一轮对话起生效。' }}</p>
      <p v-if="toggleError" class="problem-text" role="alert">{{ toggleError }}</p>
      <footer><TButton theme="default" :disabled="saving" @click="confirming = undefined">取消</TButton>
        <TButton :theme="confirming.enabled ? 'danger' : 'primary'" :loading="saving" @click="toggle">{{ confirming.enabled ? '确认停用' : '确认启用' }}</TButton></footer>
    </Modal>
  </main>
</template>

<style scoped src="./library.css"></style>
<style scoped>
.draft-state { align-items: center; padding-top: 15vh; color: var(--muted); gap: 12px }
.entry b { color: #98621b; font-weight: 500; margin-right: 5px }
.draft-entry, .heading, .past { display: flex; align-items: center; gap: 7px }
.draft-entry .entry { min-width: 0 }
.draft-entry .icon-button, .heading button { color: var(--secondary); flex: none }
.past { font-size: 13px; padding: 7px; border-radius: 8px }
.past:hover { background: var(--hover) }
.past svg { width: 15px; height: 15px }
.heading h2 { min-width: 0 }
@media(max-width: 540px) { .heading { flex-wrap: wrap } .heading h2 { width: 100% } .past { margin-left: 0 } }
.revise { background: var(--hover); padding: 7px 10px; border-radius: 9px; color: var(--ink); font-weight: 550 }
.dependencies { display: flex; gap: 5px 20px; flex-wrap: wrap; font-size: 12px; color: var(--secondary); margin-bottom: 12px; overflow-wrap: anywhere }
@media(max-width: 490px) {
  .total, .meta span:nth-child(2) { display: none }
  .page-title .t-button { padding-inline: 10px }
}
</style>
