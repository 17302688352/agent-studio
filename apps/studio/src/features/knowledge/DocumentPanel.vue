<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { Button as TButton } from 'tdesign-vue-next'
import { ArrowUpRight, Upload } from '@lucide/vue'
import { readDocument, removeDocument, saveDocument, type BaseDetail, type DocumentDetail,
  type DocumentSummary, type SearchHit } from '@agent-studio/sdk/knowledge'
import Modal from '../../components/Modal.vue'
import { failure, location } from './common'

const props = defineProps<{ base: BaseDetail; doc?: DocumentSummary; hit?: SearchHit }>()
const emit = defineEmits<{ close: []; saved: [message: string] }>()
const detail = ref<DocumentDetail>()
const view = ref<'chunks' | 'raw' | 'edit' | 'remove'>(props.doc ? 'chunks' : 'edit')
const active = ref(props.hit?.id)
const current = computed(() => detail.value?.passages.find(p => p.id === active.value))
const reader = ref<HTMLElement>()
const file = ref<HTMLInputElement>()
const title = ref(props.doc?.title ?? '')
const version = ref(props.doc?.source_version ?? '')
const source = ref(props.doc?.source_key ?? '')
const content = ref('')
const error = ref('')
const busy = ref(false)
const duplicate = computed(() => !props.doc && props.base.files.some(d => d.source_key === (source.value.trim() || title.value.trim())))
const dirty = computed(() => view.value === 'edit' && (title.value !== (props.doc?.title ?? '') ||
  version.value !== (props.doc?.source_version ?? '') || content.value !== (detail.value?.content ?? '') || source.value !== (props.doc?.source_key ?? '')))
const raw = computed(() => {
  const lines = detail.value?.content.split(/\r\n?|\n/) || []
  if (lines.at(-1) === '') lines.pop()
  return lines
})
const highlighted = computed(() => {
  const numbers = new Set<number>()
  for (const [a,b] of current.value?.lines || []) for (let i=a; i<=b; i++) numbers.add(i)
  return numbers
})

function leave() {
  return !busy.value && (!dirty.value || window.confirm('放弃未保存的文档更改？'))
}
function unload(event: BeforeUnloadEvent) {
  if (dirty.value || busy.value) event.preventDefault()
}
onBeforeRouteLeave(leave)
onBeforeUnmount(() => window.removeEventListener('beforeunload', unload))
onMounted(async () => {
  window.addEventListener('beforeunload', unload)
  if (!props.doc) return
  try {
    detail.value = await readDocument(props.base.id, props.doc.id)
    content.value = detail.value.content
    await locate('chunks')
  } catch (e) { error.value = failure(e) }
})

// 引用可能跨多段原文，滚到第一处，只标记真正属于该片段的行。
async function locate(mode: 'chunks' | 'raw', id = active.value) {
  view.value = mode
  active.value = id
  await nextTick()
  const el = reader.value?.querySelector<HTMLElement>('.marked')
  if (el && reader.value) {
    const scroll = reader.value
    const top = el.getBoundingClientRect().top - scroll.getBoundingClientRect().top
    scroll.scrollTop += top - Math.max(0, (scroll.clientHeight - el.offsetHeight) / 2)
  }
  else reader.value?.scrollTo(0, 0)
}

// 文件只在本地解码，用户确认导入后才发送正文。
async function pick() {
  const selected = file.value?.files?.[0]
  if (!selected) return
  file.value!.value = ''
  error.value = ''
  if (!/\.(md|markdown)$/i.test(selected.name) || selected.size > 400_000) {
    error.value = '请选择 400 KB 以内的 Markdown 文件'
    return
  }
  try {
    const value = new TextDecoder('utf-8', { fatal: true }).decode(await selected.arrayBuffer())
    if (value.length > 100_000) throw new Error()
    content.value = value
    if (!props.doc) {
      source.value = selected.name
      title.value = selected.name.replace(/\.[^.]*$/, '')
    }
  } catch { error.value = '请选择 UTF-8 编码、10 万字符以内的 Markdown 文件' }
}

async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const removing = view.value === 'remove'
    const edited = props.doc && content.value !== detail.value?.content
    const result = removing ? await removeDocument(props.base, source.value) :
      await saveDocument(props.base.id, {
        expected_revision: props.base.revision, title: title.value.trim(), content: content.value,
        source_key: source.value.trim() || title.value.trim(), source_version: version.value.trim() || null,
        source_url: edited ? null : props.doc?.source_url, source_updated_at: edited ? null : props.doc?.source_updated_at,
      })
    const label = removing ? '已移除' : !result.created ? '内容未变化' : props.doc ? '已更新' : '已导入'
    emit('saved', label + ' · r' + result.revision + (result.usage.requests ?
      ' · ' + result.usage.requests + ' 次向量请求 · ' + (result.usage.missing_usage ? '—' : result.usage.tokens) + ' Token' : ''))
  } catch (e) { error.value = failure(e) }
  finally { busy.value = false }
}
</script>

<template>
  <Modal :wide="view !== 'remove'" :title="view === 'remove' ? '移除文档？' : view === 'edit' ? doc ? '更新文档' : '导入文档' : doc!.title"
    :busy="busy" @close="leave() && emit('close')">
    <template v-if="view === 'edit'">
      <form @submit.prevent="submit">
        <input ref="file" hidden type="file" accept=".md,.markdown" @change="pick" />
        <TButton theme="default" :disabled="busy" @click="file?.click()"><Upload />选择 Markdown 文件</TButton>
        <div class="fields">
          <label>文档标题<input v-model="title" maxlength="256" required placeholder="例如，部署指南" :disabled="busy" /></label>
          <label>适用版本<input v-model="version" maxlength="100" placeholder="选填" :disabled="busy" /></label>
        </div>
        <label>Markdown<textarea v-model="content" class="markdown" required maxlength="100000" :disabled="busy" placeholder="在这里粘贴 Markdown 内容…" /></label>
        <small v-if="doc?.source_url && detail?.content !== content">正文已修改，新版本将解除原始来源链接。</small>
        <details v-if="!doc" :open="duplicate || !!source">
          <summary>来源标识</summary>
          <input v-model="source" maxlength="256" :disabled="busy" placeholder="默认使用标题" aria-label="来源标识" />
        </details>
        <p v-if="duplicate" class="problem-text">来源已存在，请更换标识，或在原文档中更新。</p>
        <p v-if="error" role="alert" class="problem-text">{{ error }}</p>
        <footer>
          <TButton theme="default" class="push" :disabled="busy" @click="leave() && emit('close')">取消</TButton>
          <TButton type="submit" :loading="busy" :disabled="!title.trim() || !content.trim() || duplicate">
            {{ busy ? '正在生成索引…' : doc ? '保存更新' : '导入' }}
          </TButton>
        </footer>
      </form>
    </template>
    <template v-else-if="view === 'remove'">
      <p class="warning">从当前知识库移除「{{ doc!.title }}」及其 {{ doc!.chunks }} 个片段？历史快照仍保留。</p>
      <p v-if="error" role="alert" class="problem-text">{{ error }}</p>
      <footer><TButton class="push" theme="default" :disabled="busy" @click="view = 'chunks'">取消</TButton>
        <TButton theme="danger" :loading="busy" @click="submit">确认移除</TButton></footer>
    </template>
    <template v-else-if="detail && doc">
      <div class="bar">
        <div class="toggle">
          <button :aria-pressed="view === 'chunks'" @click="locate('chunks')">片段 {{ doc.chunks }}</button>
          <button :aria-pressed="view === 'raw'" @click="locate('raw')">原文 {{ doc.line_count }} 行</button>
        </div>
        <small class="push">{{ doc.source_key }} · r{{ detail.revision }}</small>
        <a v-if="doc.source_url && /^https?:\/\//i.test(doc.source_url)" :href="doc.source_url" target="_blank" rel="noopener noreferrer">来源<ArrowUpRight /></a>
      </div>
      <div ref="reader" class="reader">
        <template v-if="view === 'chunks'">
          <button v-for="p in detail.passages" :key="p.id" class="chunk" :class="{ marked: p.id === active }" @click="locate('raw', p.id)">
            <strong>{{ p.ordinal + 1 }} · {{ p.heading_path.join(' / ') || doc.title }}</strong>
            <span>{{ p.content }}</span><small>查看原文 · 第 {{ location(p.lines) }} 行 ↗</small>
          </button>
        </template>
        <template v-else>
          <div v-for="(line, i) in raw" :key="i" class="raw" :class="{ marked: highlighted.has(i+1) }"><small>{{ i + 1 }}</small><span>{{ line }}</span></div>
        </template>
      </div>
      <footer>
        <button class="danger" @click="view = 'remove'">移除文档</button>
        <TButton theme="default" class="push" @click="view = 'edit'">更新文档</TButton>
      </footer>
    </template>
    <div v-else class="state">{{ error || '正在读取文档…' }}</div>
  </Modal>
</template>

<style scoped src="./knowledge.css"></style>
<style scoped>
.fields { display: grid; grid-template-columns: 2fr 1fr; gap: 12px }
.markdown { height: clamp(125px,31vh,380px); font: 13px/1.75 ui-monospace,Consolas,monospace }
details { margin-top: 12px; color: var(--secondary); font-size: 13px }
summary { cursor: pointer }
.bar, a { display: flex; align-items: center; font-size: 13px; gap: 5px; flex-wrap: wrap }
small { color: var(--muted); font-size: 12px; overflow-wrap: anywhere }
.reader { margin-top: 16px; height: 52vh; overflow: auto; scrollbar-width: thin; overscroll-behavior: contain }
.chunk { width: 100%; padding: 16px; text-align: left; display: grid; justify-content: stretch; gap: 9px; line-height: 1.7; overflow-wrap: anywhere; border-radius: 10px }
.chunk:hover { background: var(--canvas) }
.chunk span { font-size: 13px; white-space: pre-wrap; color: #404147 }
.raw { display: grid; grid-template-columns: 44px 1fr; font: 13px/1.85 ui-monospace,Consolas,monospace; white-space: pre-wrap; overflow-wrap: anywhere }
.raw small { user-select: none; padding-left: 5px }
.marked, .marked:hover { background: #fff6d9 }
</style>
