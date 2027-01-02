<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { ArrowUpRight, Check, Database, Plus, RefreshCw, Search, X } from '@lucide/vue'
import { Button as TButton } from 'tdesign-vue-next'
import { listBases, type KnowledgeBase } from '@agent-studio/sdk/knowledge'
import Modal from '../../components/Modal.vue'

defineProps<{ disabled: boolean }>()
const bindings = defineModel<string[]>({ required: true })
const catalog = shallowRef<KnowledgeBase[]>([])
const indexed = computed(() => new Map(catalog.value.map(base => [base.id, base])))
const query = ref('')
const open = ref(false)
const staged = ref<string[]>([])
const loading = ref(false)
const failed = ref(false)
const matches = computed(() => {
  const term = query.value.trim().toLowerCase()
  return catalog.value.filter(b => [b.name, b.description].join(' ').toLowerCase().includes(term))
})
const missing = computed(() => staged.value.filter(id => !indexed.value.has(id)))

function label(id: string) {
  return indexed.value.get(id)?.name ?? '知识库 · ' + id.slice(0, 8)
}
defineExpose({ label })

async function refresh() {
  if (loading.value) return
  loading.value = true
  failed.value = false
  try {
    catalog.value = await listBases()
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}
onMounted(refresh)

// 弹窗只暂存选择，应用后随整个草稿一起保存，取消不改变原授权。
function begin() {
  staged.value = [...bindings.value]
  query.value = ''
  open.value = true
  refresh()
}
function toggle(id: string) {
  staged.value = staged.value.includes(id) ? staged.value.filter(v => v !== id) : [...staged.value, id]
}
</script>

<template>
  <section class="knowledge-bind">
    <header><Database />知识库 <small v-if="bindings.length">{{ bindings.length }}</small>
      <button class="manage push" :disabled="disabled" @click="begin"><Plus />选择知识库</button>
    </header>
    <div v-for="id in bindings" :key="id" class="bound">
      <span class="resource-icon"><Database /></span>
      <div class="name">
        <strong>{{ label(id) }}</strong>
        <small v-if="failed" class="warn">无法刷新目录</small>
        <small v-else-if="loading">正在读取…</small>
        <small v-else-if="!indexed.has(id)" class="warn">不可用 · 知识库已移除</small>
        <small v-else-if="!indexed.get(id)?.chunks" class="warn">不可用 · 暂无片段</small>
        <small v-else>索引 r{{ indexed.get(id)?.revision }} · {{ indexed.get(id)?.chunks }} 个片段</small>
      </div>
      <button class="icon-button" :disabled="disabled" :aria-label="'撤销授权 ' + label(id)"
        @click="bindings = bindings.filter(v => v !== id)"><X /></button>
    </div>
    <Modal v-if="open" title="选择知识库" @close="open = false">
      <div class="search">
        <Search /><input v-model="query" type="search" placeholder="搜索名称或用途" aria-label="搜索知识库" />
        <button class="icon-button" aria-label="刷新知识库" :disabled="loading" @click="refresh"><RefreshCw /></button>
      </div>
      <div class="options">
        <p v-if="loading" role="status">正在读取目录…</p>
        <p v-else-if="failed" role="alert">目录加载失败，请重试。原授权保持不变。</p>
        <template v-else>
          <p v-if="!matches.length">{{ query ? '没有匹配的知识库' : '暂无知识库' }}</p>
          <button v-for="base in matches" :key="base.id" class="option"
            :aria-pressed="staged.includes(base.id)" :disabled="!base.chunks && !staged.includes(base.id)" @click="toggle(base.id)">
            <span class="tick"><Check v-if="staged.includes(base.id)" /></span>
            <span class="name">
              <strong>{{ base.name }} <small v-if="base.chunks">索引 r{{ base.revision }}</small><small v-else class="warn">暂无片段</small></strong>
              <small v-if="base.description">{{ base.description }}</small>
            </span>
          </button>
          <button v-for="id in missing" :key="id" class="option warn" @click="toggle(id)">
            {{ label(id) }} 已移除 <span class="push">撤销授权</span>
          </button>
        </template>
      </div>
      <footer>
        <RouterLink :to="{ name: 'knowledge' }" target="_blank" rel="noopener">管理知识库 <ArrowUpRight /></RouterLink>
        <TButton theme="default" class="push" @click="open = false">取消</TButton>
        <TButton :disabled="loading || failed || disabled" @click="bindings = staged; open = false">应用选择 · {{ staged.length }}</TButton>
      </footer>
    </Modal>
  </section>
</template>

<style scoped>
.knowledge-bind { flex: none }
header, .bound, footer, .search, .option, a { display: flex; align-items: center; gap: 9px }
header { font-size: 15px; font-weight: 600 }
.manage { font-size: 13px; font-weight: 500; color: var(--secondary); padding: 5px 9px; border-radius: 8px; background: var(--canvas); gap: 5px }
.manage:hover, .option:hover { background: var(--hover) }
.manage svg, .bound svg, .search svg, a svg { width: 15px; height: 15px; flex: none }
.bound { margin-top: 13px }
.name { display: grid; gap: 3px; flex: 1; min-width: 0; overflow-wrap: anywhere }
strong { font-size: 14px; font-weight: 550 }
small { color: var(--muted); font-size: 12px; font-weight: 400; line-height: 1.55 }
strong small { margin-left: 5px; white-space: nowrap }
.warn { color: #9f5a1b }
p, footer a { color: var(--secondary); font-size: 13px; line-height: 1.65 }
.search { margin: 15px 0 8px; padding: 6px 10px; border-radius: 11px; color: var(--muted); background: var(--canvas) }
input { flex: 1; min-width: 0; border: none; outline: none; background: transparent; color: var(--ink); font-size: 14px }
.search:focus-within { outline: 1px solid #8791a0 }
.options { max-height: min(44vh, 425px); overflow-y: auto; margin-inline: -8px; padding: 4px 8px 10px; scrollbar-width: thin }
.option { width: 100%; text-align: left; padding: 10px 8px; align-items: flex-start; border-radius: 9px }
.option:disabled { opacity: .55 }
.tick { display: grid; place-items: center; flex: none; width: 16px; height: 16px; margin-top: 2px; border-radius: 5px; border: 1px solid #c8c9c8 }
.option[aria-pressed=true] .tick { background: var(--ink); border-color: var(--ink); color: white }
.tick svg { width: 12px; height: 12px }
footer { margin-top: 18px; flex-wrap: wrap }
a { gap: 4px }
a:hover { text-decoration: underline }
</style>
