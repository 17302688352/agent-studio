<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowUp, Layers, ScanText, Search, Waypoints } from '@lucide/vue'
import { Button as TButton } from 'tdesign-vue-next'
import { searchBase, type BaseDetail, type SearchHit, type SearchResult } from '@agent-studio/sdk/knowledge'
import { failure, location } from './common'

const props = defineProps<{ base: BaseDetail }>()
defineEmits<{ open: [hit: SearchHit]; refresh: [] }>()
type Mode = SearchResult['mode']
const labels = { both: '对比', keyword: '关键词', vector: '向量', hybrid: '混合' }
const method = ref<Mode | 'both'>('both')
const rerank = ref(false)
const hybrid = computed(() => results.value.hybrid?.hybrid)
const query = ref('')
const version = ref('')
const count = ref(5)
const preferHnsw = ref(false)
const versions = computed(() => [...new Set(props.base.files.flatMap(d => d.source_version ? [d.source_version] : []))].sort().reverse())
const channels = computed<Mode[]>(() => method.value === 'both' ? ['keyword', 'vector'] : [method.value])
const results = ref<Partial<Record<Mode, SearchResult>>>({})
const errors = ref<Partial<Record<Mode, string>>>({})
const pending = ref(false)
const started = ref(false)
let controller: AbortController | undefined

function reset() {
  controller?.abort()
  started.value = pending.value = false
  results.value = {}
  errors.value = {}
}
watch([method, query, version, count, preferHnsw, rerank, () => props.base.id, () => props.base.revision], reset, { flush: 'sync' })
onBeforeUnmount(reset)

// 锁定同一问题、修订号和筛选条件，各自完成即展示，慢请求不能覆盖新问题。
async function run() {
  if (!query.value.trim() || pending.value) return
  reset()
  started.value = pending.value = true
  controller = new AbortController()
  const { signal } = controller
  const body = { query: query.value.trim(), top_k: count.value, max_chars: 6000,
    source_version: version.value || null, expected_revision: props.base.revision }
  await Promise.all(channels.value.map(async mode => {
    try {
      const response = await searchBase(props.base.id, {
        ...body, mode, prefer_hnsw: mode !== 'keyword' && preferHnsw.value,
        rerank: mode === 'hybrid' && rerank.value,
      }, signal)
      if (!signal.aborted) results.value[mode] = response
    } catch (e) {
      if (!signal.aborted) errors.value[mode] = failure(e)
    }
  }))
  if (!signal.aborted) pending.value = false
}
</script>

<template>
  <section>
    <form @submit.prevent="run">
      <div class="ask">
        <Search /><input v-model="query" maxlength="512" aria-label="检索问题" placeholder="输入一个问题或关键词" />
        <TButton type="submit" :loading="pending" :disabled="!query.trim()"><ArrowUp />检索</TButton>
      </div>
      <div class="options">
        <div class="toggle">
          <button v-for="choice in (['both','keyword','vector','hybrid'] as const)" :key="choice" type="button"
            :aria-pressed="method === choice" @click="method = choice">{{ labels[choice] }}</button>
        </div>
        <label v-if="method === 'hybrid'" class="rerank" title="将问题与候选片段交给方舟排序，额外消耗模型 Token">
          <input v-model="rerank" type="checkbox" />方舟重排
        </label>
        <select v-if="versions.length" v-model="version" aria-label="适用版本">
          <option value="">全部版本</option><option v-for="v in versions" :key="v">{{ v }}</option>
        </select>
        <select v-model="count" aria-label="返回数量">
          <option v-for="k in [3,5,10,20]" :key="k" :value="k">前 {{ k }} 条</option>
        </select>
        <select v-if="method !== 'keyword' && base.dimensions === 1024" v-model="preferHnsw" aria-label="向量搜索方式"
          title="小知识库可能仍走精确扫描">
          <option :value="false">精确搜索</option><option :value="true">优先 HNSW</option>
        </select>
      </div>
      <p v-if="method === 'hybrid' && rerank" class="hint">问题和候选片段将发往方舟，额外消耗 Token。</p>
    </form>
    <div v-if="!started" class="state"><ScanText />{{ method === 'both' ? '用同一个问题，对比两种检索的原文证据' : '检索后可查看命中片段与原文' }}</div>
    <div v-else class="results" aria-live="polite">
      <section v-for="mode in channels" :key="mode">
        <header>
          <component :is="{ keyword: ScanText, vector: Waypoints, hybrid: Layers }[mode]" />
          <strong>{{ labels[mode] }}</strong>
          <small>{{ { keyword: 'BM25', vector: '余弦相似度', hybrid: 'RRF 融合' }[mode] }}</small>
          <small v-if="results[mode]" class="push">{{ results[mode]!.elapsed_ms }} ms · {{ results[mode]!.usage.missing_usage ? '—' : results[mode]!.usage.tokens }}<template v-if="mode === 'hybrid' && hybrid?.rerank_size"> + {{ hybrid.rerank_tokens ?? '—' }}</template> Token</small>
        </header>
        <div v-if="mode === 'hybrid' && hybrid" class="trace">
          <small>关键词 {{ hybrid.keyword_count }} · 向量 {{ hybrid.vector_count }} → 合并 {{ hybrid.fused_count }}</small>
          <small v-if="hybrid.duplicates">去重 {{ hybrid.duplicates }}</small>
          <small v-if="hybrid.over_budget">预算跳过 {{ hybrid.over_budget }}</small>
          <small v-if="hybrid.rerank_status === 'applied'">方舟重排前 {{ hybrid.rerank_size }} 条 · {{ hybrid.rerank_ms }} ms</small>
          <small v-if="hybrid.rerank_status === 'skipped'">候选不足，跳过重排</small>
          <small v-if="hybrid.rerank_status === 'fallback'" role="status" class="warn">重排未完成，已保留融合顺序</small>
        </div>
        <div v-if="errors[mode]" class="state" role="alert">{{ errors[mode] }}
          <button v-if="errors[mode]?.includes('刷新')" class="inline-link" @click="$emit('refresh')">刷新索引</button>
        </div>
        <div v-else-if="!results[mode]" class="state">正在检索…</div>
        <div v-else-if="!results[mode]!.hits.length" class="state">没有匹配的片段</div>
        <button v-for="(hit,i) in results[mode]?.hits" :key="hit.id" class="hit" @click="$emit('open', hit)">
          <span class="head"><small>{{ i+1 }}</small><strong>{{ hit.heading_path.at(-1) || hit.title }}</strong><code>{{ mode === 'hybrid' ? 'RRF ' : '' }}{{ hit.score.toFixed(mode === 'hybrid' ? 6 : 4) }}</code></span>
          <small v-if="mode === 'hybrid'" class="rank">
            关键词 {{ hit.keyword_rank ?? '—' }} · 向量 {{ hit.vector_rank ?? '—' }} → 融合 {{ hit.rrf_rank }}
            <b v-if="hit.rerank_rank"> → 重排 {{ hit.rerank_rank }}</b>
          </small>
          <span class="excerpt">{{ hit.content }}</span>
          <small class="source">{{ hit.source_key }} <template v-if="hit.source_version">· {{ hit.source_version }} </template>· L{{ location(hit.lines) }}</small>
        </button>
      </section>
    </div>
  </section>
</template>

<style scoped src="./knowledge.css"></style>
<style scoped>
.ask, .options, header, .head { display: flex; gap: 10px; align-items: center }
.ask { border: 1px solid #dedfe2; border-radius: 13px; padding: 7px 8px 7px 16px; color: var(--muted) }
.ask:focus-within { border-color: #93959d; box-shadow: 0 0 0 3px #22232b07 }
.ask input:not([hidden]) { flex: 1; min-width: 0; border: 0; padding: 0; margin: 0; outline: 0; color: var(--ink); font-size: 15px }
.options { margin: 14px 0 26px; flex-wrap: wrap; font-size: 13px }
select { font: inherit; border: 0; color: var(--secondary); cursor: pointer; background: none; max-width: 170px }
.rerank, .trace { display: flex; align-items: center; gap: 6px; color: var(--secondary) }
.rerank { cursor: pointer }
.rerank input { accent-color: var(--ink); width: 14px; height: 14px; margin: 0 }
.hint { margin: -15px 0 20px; color: var(--muted); font-size: 12px }
.trace { flex-wrap: wrap; gap: 6px 16px; margin: -5px 0 12px }
.warn { color: #98510e }
.rank { display: block; margin-top: 9px; font-variant-numeric: tabular-nums }
.rank b { color: var(--ink); font-weight: 550 }
.results { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,340px),1fr)); gap: 32px }
.results section { min-width: 0 }
header { padding-bottom: 14px; gap: 7px }
small { font-size: 12px; color: var(--muted) }
strong { font-weight: 600 }
.hit { display: block; text-align: left; width: 100%; padding: 17px 4px; border-top: 1px solid var(--line); overflow-wrap: anywhere }
.hit:hover { background: #fafaf9 }
.head small { background: var(--hover); text-align: center; border-radius: 6px; min-width: 21px; line-height: 21px }
code { margin-left: auto; flex: none; white-space: nowrap; font: 12px ui-monospace,Consolas,monospace; color: var(--secondary) }
.excerpt { display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; margin: 9px 0; overflow: hidden; line-height: 1.7; color: #484a50; font-size: 13px }
.source { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis }
@media(max-width: 600px) {
  .options { gap: 7px; font-size: 12px }
  header { flex-wrap: wrap }
}
</style>
