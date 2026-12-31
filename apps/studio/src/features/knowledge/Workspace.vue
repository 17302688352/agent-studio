<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, FileText, FileUp, RefreshCw, Search, Settings2, ChevronRight } from '@lucide/vue'
import { Button as TButton, MessagePlugin } from 'tdesign-vue-next'
import { getBase, type BaseDetail, type DocumentSummary, type SearchHit } from '@agent-studio/sdk/knowledge'
import { failure } from './common'
import BaseForm from './BaseForm.vue'
import DocumentPanel from './DocumentPanel.vue'
import Retrieval from './Retrieval.vue'

const props = defineProps<{ id: string }>()
const route = useRoute()
const router = useRouter()
const testing = computed(() => route.query.tab === 'search')
const base = ref<BaseDetail>()
const error = ref('')
const loading = ref(false)
const settings = ref(false)
const panel = ref<{ doc?: DocumentSummary; hit?: SearchHit }>()
const filter = ref('')
const files = computed(() => base.value?.files.filter(d =>
  [d.title, d.source_key, d.source_version].join(' ').toLowerCase().includes(filter.value.trim().toLowerCase())))

// 变更完成后重新读取服务端发布的快照，旧排名随版本一并失效。
async function load(message?: string) {
  panel.value = undefined
  settings.value = false
  loading.value = true
  error.value = ''
  if (message) {
    filter.value = ''
    void MessagePlugin.success(message)
  }
  try {
    base.value = await getBase(props.id)
    if (!base.value.chunks && testing.value) await router.replace({ query: {} })
  } catch (e) { error.value = failure(e) }
  finally { loading.value = false }
}

function openHit(hit: SearchHit) {
  const doc = base.value?.files.find(d => d.id === hit.document_id)
  if (doc) panel.value = { doc, hit }
}
onMounted(() => load())
</script>

<template>
  <main class="page">
    <RouterLink class="back" :to="{ name: 'knowledge' }"><ArrowLeft />知识库</RouterLink>
    <div v-if="error" class="state" role="alert">{{ error }}<button class="inline-link" @click="load()">重新加载</button></div>
    <div v-else-if="!base" class="state">正在加载…</div>
    <template v-else>
      <header class="page-title">
        <h1>{{ base.name }}</h1>
        <button class="icon-button" title="知识库设置" aria-label="知识库设置" :disabled="loading" @click="settings = true"><Settings2 /></button>
        <button class="push icon-button" aria-label="刷新索引" title="刷新索引" :disabled="loading" @click="load()"><RefreshCw /></button>
        <TButton :disabled="loading" @click="panel = {}"><FileUp />导入文档</TButton>
      </header>
      <p v-if="base.description" class="intro">{{ base.description }}</p>
      <nav>
        <RouterLink :to="{ query: {} }" :class="{ active: !testing }"><FileText />文档 <span>{{ base.documents }}</span></RouterLink>
        <RouterLink :to="{ query: { tab: 'search' } }" :class="{ active: testing }"><Search />检索调试</RouterLink>
        <details v-if="base.revision" class="push">
          <summary>索引 r{{ base.revision }} · {{ base.chunks }} 片段</summary>
          <div>{{ base.strategy === 'heading' ? '按标题' : '定长' }}切分 · {{ base.chunk_size }} 字符 · 重叠 {{ base.chunk_overlap }}<br />
            {{ base.embedding_model }} · {{ base.dimensions }} 维<br />
            {{ new Date(base.indexed_at!).toLocaleString() }}</div>
        </details>
      </nav>
      <div v-if="!base.chunks" class="state"><FileText />导入 Markdown 后即可检索
        <button class="inline-link" @click="panel = {}">选择文件或粘贴内容</button>
      </div>
      <Retrieval v-else-if="testing" :key="base.revision" :base="base" @open="openHit" @refresh="load()" />
      <section v-else>
        <label class="filter"><Search /><input v-model="filter" placeholder="搜索标题、来源或版本" type="search" aria-label="搜索文档" /></label>
        <div class="line caption"><span>文档</span><span>适用版本</span><span>原文行数</span><span>片段</span></div>
        <button v-for="d in files" :key="d.id" class="line item" @click="panel = { doc: d }">
          <span class="file"><FileText /><span class="label"><strong>{{ d.title }}</strong><small v-if="d.source_key !== d.title">{{ d.source_key }}</small></span></span>
          <span>{{ d.source_version || '—' }}</span><span>{{ d.line_count }}</span><span>{{ d.chunks }}</span><ChevronRight />
        </button>
        <div v-if="!files?.length" class="state">未找到匹配的文档<button class="inline-link" @click="filter = ''">清除搜索</button></div>
      </section>
      <BaseForm v-if="settings" :base="base" @saved="load('已保存')" @close="settings = false" />
      <DocumentPanel v-if="panel" v-bind="panel" :base="base" @close="panel = undefined" @saved="load" />
    </template>
  </main>
</template>

<style scoped src="./knowledge.css"></style>
<style scoped>
.back { display: inline-flex; align-items: center; gap: 6px; color: var(--secondary); margin-bottom: 16px; font-size: 13px }
.back:hover { color: var(--ink) }
.page-title { margin-bottom: 8px }
h1 { overflow-wrap: anywhere; min-width: 0 }
header button { flex-shrink: 0 }
.intro { color: var(--secondary); line-height: 1.75; overflow-wrap: anywhere }
nav, nav a, .filter { display: flex; align-items: center }
nav { margin: 18px 0 22px; gap: 26px; border-bottom: 1px solid var(--line); color: var(--muted); font-size: 13px }
nav a { height: 46px; margin-bottom: -1px; border-bottom: 2px solid transparent; gap: 7px }
nav a:hover, nav a.active { color: var(--ink) }
nav a.active { border-color: var(--ink); font-weight: 600 }
nav span { font-weight: 400 }
details { position: relative; font-size: 12px }
summary { cursor: pointer }
details div { position: absolute; right: 0; top: 28px; z-index: 1; width: max-content; max-width: 80vw; background: white; color: var(--secondary); padding: 14px; line-height: 2; border: 1px solid var(--line); box-shadow: 0 4px 20px #18182209; border-radius: 10px }
.filter { width: min(290px, 100%); gap: 10px; background: var(--canvas); border-radius: 9px; color: var(--muted); padding: 9px 12px; margin-bottom: 15px }
.filter input { padding: 0; border: none; background: transparent; outline: none; min-width: 0; width: 100%; font-size: 13px; color: var(--ink) }
.filter:focus-within { outline: 1px solid #909299 }
.line { grid-template-columns: 1fr 17% 14% 10% 18px }
@media(max-width: 700px) {
  .line { grid-template-columns: 1fr 22% 16px }
  .line > :nth-child(3), .line > :nth-child(4) { display: none }
  .page-title { flex-wrap: wrap; gap: 4px }
  h1 { font-size: 21px; max-width: calc(100% - 44px) }
  nav { gap: 14px; flex-wrap: wrap }
  details { font-size: 11px }
}
</style>
