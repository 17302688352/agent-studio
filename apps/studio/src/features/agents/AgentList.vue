<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Button as TButton } from 'tdesign-vue-next'
import {
  Archive, ArrowDown, Boxes, ChevronLeft, ChevronRight, CircleAlert, Ellipsis,
  GitCommitHorizontal, Pencil, Plus, RefreshCw,
} from '@lucide/vue'
import { ApiError, archiveAgent, listAgents, type Agent, type AgentPage } from '@agent-studio/sdk/agents'
import Modal from '../../components/Modal.vue'
import AgentForm from './AgentForm.vue'
import AgentIcon from './AgentIcon.vue'

const route = useRoute()
const router = useRouter()
const pageSize = computed(() => {
  const n = Number(route.query.page_size)
  return Number.isInteger(n) && n >= 1 && n <= 100 ? n : 10
})
const page = computed(() => {
  const n = Number(route.query.page)
  return Number.isSafeInteger(n) && n > 0 ? n : 1
})
const data = ref<AgentPage>()
const loading = ref(false)
const failed = ref(false)
const creating = ref(false)
const target = ref<Agent>()
const busy = ref(false)
const archiveError = ref('')
const activeMenu = ref<string>()
const reload = ref(0)
const pages = computed(() => Math.max(1, Math.ceil((data.value?.total ?? 0) / pageSize.value)))
const date = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'short', day: 'numeric' })

function changePage(n: number) {
  return router.replace({ name: 'agents', query: { ...route.query, page: n === 1 ? undefined : n } })
}

watch([page, pageSize, reload], async ([current, size], _, onCleanup) => {
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  loading.value = true
  failed.value = false
  try {
    const result = await listAgents(current, size, controller.signal)
    if (controller.signal.aborted) return
    const last = Math.max(1, Math.ceil(result.total / size))
    if (current > last) {
      await changePage(last)
      return
    }
    data.value = result
  } catch {
    if (!controller.signal.aborted) failed.value = true
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}, { immediate: true })

function created(agent: Agent) {
  creating.value = false
  void router.push({ name: 'agent', params: { id: agent.id }, query: { page_size: route.query.page_size } })
}

function confirmArchive(agent: Agent) {
  activeMenu.value = undefined
  archiveError.value = ''
  target.value = agent
}

async function archive() {
  if (!target.value || busy.value || archiveError.value) return
  busy.value = true
  try {
    await archiveAgent(target.value.id, { revision: target.value.revision })
    target.value = undefined
    reload.value++
  } catch (cause) {
    archiveError.value = cause instanceof ApiError && [404, 409].includes(cause.status)
      ? 'Agent 已变更，请关闭对话框后重新确认。'
      : '归档失败，请关闭对话框并检查网络后重试。'
    reload.value++
  } finally {
    busy.value = false
  }
}

function dismissMenu(event: Event) {
  if (!(event.target instanceof Element && event.target.closest('.more'))) activeMenu.value = undefined
}

function escapeMenu(event: KeyboardEvent) {
  if (event.key !== 'Escape' || !activeMenu.value) return
  document.getElementById(activeMenu.value)?.focus()
  activeMenu.value = undefined
}

onMounted(() => {
  document.addEventListener('pointerdown', dismissMenu)
  document.addEventListener('focusin', dismissMenu)
  document.addEventListener('keydown', escapeMenu)
})
onUnmounted(() => {
  document.removeEventListener('pointerdown', dismissMenu)
  document.removeEventListener('focusin', dismissMenu)
  document.removeEventListener('keydown', escapeMenu)
})
</script>

<template>
  <main class="page">
    <header class="page-title">
      <h1>Agents</h1>
      <span v-if="data && !failed" class="total" :aria-label="'共 ' + data.total + ' 个 Agent'">{{ data.total }}</span>
      <button class="icon-button push" title="刷新列表" aria-label="刷新列表" :disabled="loading" @click="reload++">
        <RefreshCw :class="{ spinning: loading }" />
      </button>
      <TButton theme="primary" @click="creating = true"><Plus />创建 Agent</TButton>
    </header>

    <div v-if="failed" class="state" role="alert">
      <CircleAlert />暂时无法加载 Agent 列表
      <button class="inline-link" @click="reload++">重新加载</button>
    </div>
    <div v-else-if="loading && data?.page !== page" class="state" role="status">正在加载…</div>
    <div v-else-if="!data?.items.length" class="state">
      <Boxes /><h2>还没有 Agent</h2>
      <button class="inline-link" @click="creating = true">创建第一个 Agent</button>
    </div>
    <section v-else aria-label="Agent 列表" :aria-busy="loading">
      <div class="columns">
        <span>名称</span><span>修订号</span><span class="created">创建时间<ArrowDown /></span>
      </div>
      <ul>
        <li v-for="agent in data.items" :key="agent.id">
          <RouterLink class="row" :to="{ name: 'agent', params: { id: agent.id }, query: route.query }">
            <div class="identity">
              <AgentIcon :id="agent.id" />
              <div class="summary">
                <strong>{{ agent.name }}</strong>
                <p v-if="agent.description">{{ agent.description }}</p>
              </div>
            </div>
            <span class="revision" :aria-label="'修订号 ' + agent.revision"><GitCommitHorizontal />r{{ agent.revision }}</span>
            <time class="created" :datetime="agent.created_at" :title="new Date(agent.created_at).toLocaleString()">
              {{ date.format(new Date(agent.created_at)) }}
            </time>
          </RouterLink>
          <div class="more" @focusin="activeMenu && activeMenu !== agent.id && (activeMenu = undefined)">
            <button :id="agent.id" class="icon-button" :aria-label="agent.name + ' 的更多操作'"
              :aria-expanded="activeMenu === agent.id" @click="activeMenu = activeMenu === agent.id ? undefined : agent.id">
              <Ellipsis />
            </button>
            <div v-if="activeMenu === agent.id" class="popover">
              <RouterLink :to="{ name: 'agent', params: { id: agent.id }, query: route.query }"><Pencil />编辑基本信息</RouterLink>
              <button @click="confirmArchive(agent)"><Archive />归档</button>
            </div>
          </div>
        </li>
      </ul>
      <footer v-if="pages > 1">
        <button class="icon-button" :disabled="page === 1 || loading" aria-label="上一页" @click="changePage(page - 1)"><ChevronLeft /></button>
        <span aria-live="polite">{{ page }} / {{ pages }}</span>
        <button class="icon-button" :disabled="page >= pages || loading" aria-label="下一页" @click="changePage(page + 1)"><ChevronRight /></button>
      </footer>
    </section>

    <Modal v-if="creating" title="创建 Agent" :busy="busy" @close="creating = false">
      <AgentForm @saved="created" @busy="busy = $event" @cancel="creating = false" />
    </Modal>
    <Modal v-if="target" title="归档 Agent？" :busy="busy" @close="target = undefined">
      <p class="reason">「{{ target.name }}」将从列表中移除，已有配置会保留。</p>
      <p v-if="archiveError" class="problem-text" role="alert">{{ archiveError }}</p>
      <footer>
        <TButton theme="default" :disabled="busy" @click="target = undefined">取消</TButton>
        <TButton theme="danger" :loading="busy" :disabled="busy || !!archiveError" @click="archive">确认归档</TButton>
      </footer>
    </Modal>
  </main>
</template>

<style scoped>
.total { font-size: 13px; font-weight: 500; color: var(--secondary); background: var(--hover); padding: 1px 8px; border-radius: 7px; margin-top: 4px }
.page-title button.push { margin-right: 3px }
.page-title button.push svg { width: 15px }
.spinning { animation: spin .9s infinite linear }
@keyframes spin { to { transform: rotate(360deg) } }
.state h2 { font-size: 16px; font-weight: 500 }
section { --end: 52px; --columns: minmax(0, 1fr) minmax(88px, 16%) minmax(138px, 19%) }
.columns, .row { display: grid; grid-template-columns: var(--columns); padding-left: 12px; align-items: center }
.columns { padding-block: 10px; padding-right: var(--end); color: var(--muted); font-size: 13px; border-bottom: 1px solid var(--line) }
.created, .revision { display: inline-flex; gap: 5px; align-items: center }
.created svg { width: 13px }
ul { list-style: none; padding: 0 }
li { display: flex; align-items: center; position: relative; border-bottom: 1px solid var(--line) }
li:hover, li:focus-within { background: #fafafc }
.row { min-width: 0; flex: 1; padding-block: 19px; color: var(--secondary); font-size: 13px }
.identity { display: flex; align-items: center; min-width: 0; gap: 14px; padding-right: 24px }
.summary { min-width: 0 }
.summary > * { white-space: nowrap; overflow: hidden; text-overflow: ellipsis }
strong { display: block; color: var(--ink); font-size: 15px; font-weight: 600 }
.summary p { margin-top: 4px; color: var(--secondary) }
.revision { font-family: ui-monospace, Consolas, monospace; font-variant-numeric: tabular-nums; gap: 6px }
.revision svg { color: #888b97 }
.more { width: var(--end); text-align: center }
.more .lucide { width: 19px; height: 19px }
.popover { position: absolute; z-index: 1; top: calc(50% + 18px); right: 8px; width: 164px; background: white; border-radius: 11px; padding: 5px; box-shadow: 0 4px 24px #19193317, 0 0 0 1px #1718290d }
.popover > * { display: flex; width: 100%; align-items: center; justify-content: flex-start; padding: 9px 11px; gap: 10px; border-radius: 7px; font-size: 13px }
.popover > *:hover { background: var(--hover) }
.popover button { color: var(--danger) }
.popover .lucide { width: 15px; height: 15px }
.reason { color: var(--secondary); overflow-wrap: anywhere; margin-bottom: 10px }
footer { display: flex; align-items: center; justify-content: flex-end; gap: 10px; margin-top: 24px; color: var(--secondary); font-size: 13px }
@media (max-width: 960px) {
  section { --columns: minmax(0, 1fr) 78px; --end: 40px }
  .created { display: none }
}
@media (max-width: 600px) {
  .page-title { margin-bottom: 14px }
  .columns { display: none }
  .row { padding-left: 0 }
  .identity { gap: 11px; padding-right: 10px }
  section { --columns: minmax(0, 1fr) 48px }
  .revision { justify-self: end }
  .revision svg { display: none }
  .more { margin-right: -6px }
}
@media (max-width: 360px) {
  .page-title { gap: 5px }
  .page-title .t-button { padding-inline: 10px }
  .page-title button.push { margin-right: 0 }
}
</style>
