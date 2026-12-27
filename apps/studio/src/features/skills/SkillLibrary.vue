<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Button as TButton } from 'tdesign-vue-next'
import { ArrowLeft, BookOpen, Check, ChevronDown, ChevronRight, Copy, FileCode2, Files, ListFilter, Plus, RefreshCw, Search } from '@lucide/vue'
import MarkdownIt from 'markdown-it'
import { getSkill, setSkillEnabled, type Skill, type SkillDetail } from '@agent-studio/sdk/skills'
import Modal from '../../components/Modal.vue'
import { useCopy } from '../editor/useCopy'
import ImportSkill from './ImportSkill.vue'
import SkillMark from './SkillMark.vue'
import { useSkills } from './useSkills'

const route = useRoute()
const router = useRouter()
const { copy, feedback } = useCopy()
const { items, matches, loading, failed, query, load } = useSkills()
const status = ref('all')
const filtered = computed(() => matches.value.filter(v => status.value === 'all' || v.enabled === (status.value === 'active')))
const selected = computed(() => filtered.value.find(v => v.id === route.query.version) ?? filtered.value[0])
const detail = ref<SkillDetail>()
const importing = ref(false)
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
const md = new MarkdownIt({ html: false }).disable('image')
md.validateLink = href => /^https?:\/\//i.test(href) || href.startsWith('references/')
const rendered = computed(() => md.render(contents.value))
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
  const link = (event.target as Element).closest('a')
  if (!link) return
  const href = link.getAttribute('href') ?? ''
  event.preventDefault()
  if (/^https?:\/\//i.test(href)) window.open(href, '_blank', 'noopener,noreferrer')
  else {
    const key = files.value.find(k => md.normalizeLink(k) === href)
    if (key) file.value = key
  }
}
</script>

<template>
  <main class="page library" :class="{ inspecting: mobileDetail && selected }">
    <header class="page-title">
      <h1>技能</h1><span class="total">{{ items.length }}</span>
      <button class="push icon-button" title="刷新" aria-label="刷新技能" :disabled="loading" @click="load"><RefreshCw /></button>
      <TButton @click="importing = true"><Plus />导入技能</TButton>
    </header>
    <div v-if="failed" class="state" role="alert">加载技能失败<button class="inline-link" @click="load">重新加载</button></div>
    <div v-else-if="!items.length" class="state"><BookOpen />{{ loading ? '正在读取技能…' : '还没有技能，导入一个技能包开始使用。' }}</div>
    <div v-else class="browser">
      <section class="catalog" aria-label="技能版本">
        <div class="searchbar">
          <label><Search /><input v-model="query" type="search" placeholder="搜索技能或版本" aria-label="搜索技能或版本" /></label>
          <label class="filter" :class="{ active: status !== 'all' }" title="筛选状态"><ListFilter />
            <select v-model="status" aria-label="筛选状态"><option value="all">全部状态</option><option value="active">仅已启用</option><option value="inactive">仅已停用</option></select>
          </label>
        </div>
        <div class="list">
          <button v-for="v in filtered" :key="v.id" class="entry" :aria-pressed="v.id === selected?.id" @click="select(v.id)">
            <SkillMark :name="v.name" />
            <span><strong>{{ v.name }}</strong><span class="excerpt">{{ v.description }}</span>
              <small>v{{ v.version }} <i :class="{ live: v.enabled }" />{{ v.enabled ? '已启用' : '已停用' }}</small>
            </span><ChevronRight class="drill" />
          </button>
          <div v-if="!filtered.length" class="state">没有匹配的技能<button class="inline-link" @click="query = ''; status = 'all'">清除筛选</button></div>
        </div>
      </section>
      <section v-if="selected" ref="documentPane" class="document" aria-label="版本详情">
        <button class="back" @click="mobileDetail = false; router.replace({ name: 'skills' })"><ArrowLeft />全部技能</button>
        <div v-if="error" class="state" role="alert">{{ error }}<button class="inline-link" @click="retry++">重试</button></div>
        <template v-else-if="detail">
          <div class="meta">
            <span>v{{ detail.version }}</span><span>{{ date.format(new Date(detail.created_at)) }} 导入</span>
            <button role="switch" class="enable" :aria-checked="detail.enabled" aria-label="启用当前版本"
              @click="confirming = selected; toggleError = ''">{{ detail.enabled ? '已启用' : '已停用' }}<i /></button>
          </div>
          <h2>{{ detail.name }}</h2>
          <p class="intro">{{ detail.description }}</p>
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
    </div>
    <ImportSkill v-if="importing" @close="importing = false" @imported="imported" />
    <Modal v-if="confirming" :title="confirming.enabled ? '停用这个版本？' : '启用这个版本？'" :busy="saving" @close="confirming = undefined">
      <strong>{{ confirming.name }} · v{{ confirming.version }}</strong>
      <p class="intro">{{ confirming.enabled ? '所有绑定此版本的智能体都会受到影响。已有绑定将保留，新一轮对话无法使用此版本。' : '绑定此版本且满足工具依赖的智能体可以重新使用它。' }}</p>
      <p v-if="toggleError" class="problem-text" role="alert">{{ toggleError }}</p>
      <footer><TButton theme="default" :disabled="saving" @click="confirming = undefined">取消</TButton>
        <TButton :theme="confirming.enabled ? 'danger' : 'primary'" :loading="saving" @click="toggle">{{ confirming.enabled ? '确认停用' : '确认启用' }}</TButton></footer>
    </Modal>
  </main>
</template>

<style scoped src="./library.css"></style>
