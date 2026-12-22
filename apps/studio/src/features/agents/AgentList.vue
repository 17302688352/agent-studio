<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Button as TButton } from 'tdesign-vue-next'
import {
  Archive, ArrowDown, ArrowUpRight, LayoutGrid, List, Boxes, ChevronLeft, ChevronRight, CircleAlert, Ellipsis,
  GitCommitHorizontal, Pencil, Plus, RefreshCw,
} from '@lucide/vue'
import { ApiError, archiveAgent, listAgents, type Agent, type AgentPage } from '@agent-studio/sdk/agents'
import Modal from '../../components/Modal.vue'
import AgentForm from './AgentForm.vue'
import AgentIcon from './AgentIcon.vue'
import Starters from './Starters.vue'
import { coverFor } from './cover'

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
const editing = ref<Agent>()
const initial = ref<{ name: string; description: string }>()
const views = [
  { id: 'gallery', label: '画廊视图', icon: LayoutGrid },
  { id: 'list', label: '列表视图', icon: List },
]
const view = ref(localStorage.getItem('studio.agents.view') === 'list' ? 'list' : 'gallery')
watch(view, value => localStorage.setItem('studio.agents.view', value))

function openCreate(example?: { name: string; description: string }) {
  initial.value = example
  creating.value = true
}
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
      <h1>智能体</h1>
      <span v-if="data && !failed" class="total" :aria-label="'共 ' + data.total + ' 个 Agent'">{{ data.total }}</span>
      <button class="icon-button push refresh" title="刷新列表" aria-label="刷新列表" :disabled="loading" @click="reload++">
        <RefreshCw :class="{ spinning: loading }" />
      </button>
      <div class="switch" role="group" aria-label="视图">
        <button v-for="option in views" :key="option.id" :aria-label="option.label" :title="option.label"
          :aria-pressed="view === option.id" @click="view = option.id">
          <component :is="option.icon" />
        </button>
      </div>
      <TButton theme="primary" @click="openCreate()"><Plus />创建 Agent</TButton>
    </header>

    <div v-if="failed" class="state" role="alert">
      <CircleAlert />暂时无法加载 Agent 列表
      <button class="inline-link" @click="reload++">重新加载</button>
    </div>
    <div v-else-if="loading && data?.page !== page" class="state" role="status">正在加载…</div>
    <div v-else-if="!data?.items.length" class="state">
      <Boxes /><h2>还没有 Agent</h2>
      <button class="inline-link" @click="openCreate()">创建第一个 Agent</button>
    </div>
    <section v-else :class="[view, { single: data.total === 1 }]" aria-label="Agent 列表" :aria-busy="loading">
      <div v-if="view === 'list'" class="columns">
        <span>名称</span><span>修订号</span><span class="created">创建时间<ArrowDown /></span>
      </div>
      <ul>
        <li v-for="agent in data.items" :key="agent.id">
          <RouterLink class="row" :title="agent.name" :to="{ name: 'agent', params: { id: agent.id }, query: route.query }">
            <img v-if="view === 'gallery'" :src="coverFor(agent.id)" alt="" class="landscape" />
            <div class="identity">
              <AgentIcon v-if="view === 'list'" :id="agent.id" />
              <div class="summary">
                <strong>{{ agent.name }}</strong>
                <p v-if="agent.description">{{ agent.description }}</p>
              </div>
            </div>
            <div class="meta">
              <span class="revision" :aria-label="'修订号 ' + agent.revision"><GitCommitHorizontal />r{{ agent.revision }}</span>
              <time class="created" :datetime="agent.created_at" :title="new Date(agent.created_at).toLocaleString()">
                {{ date.format(new Date(agent.created_at)) }}{{ view === 'gallery' ? ' 创建' : '' }}
              </time>
            </div>
            <span v-if="view === 'gallery'" class="enter"><ArrowUpRight /></span>
          </RouterLink>
          <div class="more" @focusin="activeMenu && activeMenu !== agent.id && (activeMenu = undefined)">
            <button :id="agent.id" class="icon-button" :aria-label="agent.name + ' 的更多操作'"
              :aria-expanded="activeMenu === agent.id" @click="activeMenu = activeMenu === agent.id ? undefined : agent.id">
              <Ellipsis />
            </button>
            <div v-if="activeMenu === agent.id" class="popover">
              <button class="edit" @click="activeMenu = undefined; editing = agent"><Pencil />编辑基本信息</button>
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

    <Starters v-if="data && data.total <= 3 && !failed" @choose="openCreate" />

    <Modal v-if="creating" title="创建 Agent" :busy="busy" @close="creating = false">
      <AgentForm :initial="initial" @saved="created" @busy="busy = $event" @cancel="creating = false" />
    </Modal>
    <Modal v-if="editing" title="编辑基本信息" :busy="busy" @close="editing = undefined">
      <AgentForm :agent="editing" @saved="editing = undefined; reload++" @busy="busy = $event" @cancel="editing = undefined" />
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
.total { font-size: 13px; font-weight: 500; color: var(--secondary); background: var(--hover); padding: 2px 8px; border-radius: 7px; margin-top: 3px; font-variant-numeric: tabular-nums }
.page-title button.push { margin-right: 0 }
.page-title button.push svg { width: 15px }
.spinning { animation: spin .9s infinite linear }
@keyframes spin { to { transform: rotate(360deg) } }
.state h2 { font-size: 16px; font-weight: 500 }
.columns, .row { display: grid; grid-template-columns: var(--columns); padding-left: 12px; align-items: center }
.columns { padding-block: 10px; padding-right: var(--end); color: var(--muted); font-size: 13px; border-bottom: 1px solid var(--line) }
.created, .revision { display: inline-flex; gap: 5px; align-items: center }
.created svg { width: 13px }
.list { --end: 52px; --columns: minmax(0, 1fr) minmax(88px, 16%) minmax(138px, 19%) }
.list .meta { display: contents }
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
.popover button:not(.edit) { color: var(--danger) }
.popover .lucide { width: 15px; height: 15px }
.reason { color: var(--secondary); overflow-wrap: anywhere; margin-bottom: 10px }
footer { display: flex; align-items: center; justify-content: flex-end; gap: 10px; margin-top: 24px; color: var(--secondary); font-size: 13px }
.switch { display: flex; padding: 3px; border-radius: 10px; background: var(--hover); gap: 2px; margin-right: 6px }
.switch button { width: 34px; height: 31px; border-radius: 8px; color: var(--secondary) }
.switch button:hover { color: var(--ink) }
.switch button[aria-pressed=true] { background: white; color: var(--ink); box-shadow: 0 1px 3px #00000013 }
.gallery ul { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px }
.gallery.single ul { grid-template-columns: 1fr }
.gallery li { display: block; border: 0; background: none; min-width: 0 }
.gallery .row {
  display: flex; position: relative; isolation: isolate; flex-direction: column; align-items: stretch;
  justify-content: flex-end; background: #1a2841; height: 238px; color: white; border-radius: 18px;
  overflow: hidden; padding: 24px;
}
.gallery.single .row { height: clamp(254px, 23vw, 348px); padding: clamp(26px, 3vw, 46px); border-radius: 22px }
.landscape, .gallery .row::before { position: absolute; width: 100%; height: 100%; inset: 0; z-index: -2 }
.landscape { object-fit: cover; object-position: 65% 43%; transition: transform .7s cubic-bezier(.22,.61,.36,1) }
.gallery .row::before { content: ''; z-index: -1; background: linear-gradient(0deg, #091322ad, #09132200 66%), linear-gradient(60deg, #0913227d, transparent 65%) }
.gallery .identity { padding-right: 54px }
.gallery strong { font-size: 22px; line-height: 1.4; color: white; letter-spacing: -.025em; font-weight: 600 }
.gallery.single strong { font-size: clamp(25px, 2.2vw, 34px) }
.gallery .summary p { color: #ffffffed; font-size: 14px; margin-top: 6px }
.gallery.single .summary p { font-size: 15px }
.gallery .meta { display: flex; align-items: center; gap: 12px; margin-top: 18px; font-size: 12px; color: #ffffffe0 }
.gallery .revision { font-family: inherit }
.gallery .revision svg { color: inherit }
.gallery .created { display: flex; gap: 12px }
.gallery .created::before { content: ''; width: 3px; height: 3px; border-radius: 100%; background: currentColor }
.gallery .more { position: absolute; top: 16px; right: 16px; width: auto; margin: 0 }
.gallery .more .icon-button, .enter { background: #17213844; backdrop-filter: blur(14px); color: white; border-radius: 100%; width: 34px; height: 34px }
.gallery .more .icon-button:hover { background: #17213877 }
.gallery .popover { top: 40px; right: 0 }
.enter { display: grid; place-items: center; position: absolute; bottom: 24px; right: 24px; width: 38px; height: 38px; background: #ffffff25; transition: background-color .2s, color .2s }
.gallery.single .enter { bottom: 32px; right: 32px; width: 46px; height: 46px }
.enter .lucide { width: 21px; height: 21px }
.row:is(:hover, :focus-visible) .enter { background: white; color: var(--ink) }
.row:is(:hover, :focus-visible) .landscape { transform: scale(1.034) }
@media (min-width: 1400px) { .gallery ul:has(li:nth-child(3)) { grid-template-columns: repeat(3, minmax(0, 1fr)) } }
@media (max-width: 960px) {
  .gallery ul { grid-template-columns: 1fr }
  .list .created { display: none }
  .list { --columns: minmax(0, 1fr) 78px; --end: 40px }
}
@media (max-width: 600px) {
  .columns { display: none }
  .list .row { padding-left: 0 }
  .list .identity { gap: 11px; padding-right: 10px }
  .list .revision { justify-self: end }
  .list .revision svg { display: none }
  .list .more { margin-right: -6px }
  .page-title { margin-bottom: 20px }
  .list { --columns: minmax(0, 1fr) 48px }
  .gallery .row, .gallery.single .row { height: 230px; border-radius: 18px; padding: 22px }
  .gallery .summary p, .gallery.single .summary p { font-size: 13px }
  .gallery .identity { padding-right: 0 }
  .gallery .more { top: 12px; right: 12px }
  .gallery .enter, .gallery.single .enter { width: 32px; height: 32px; bottom: 17px; right: 17px }
  .gallery .meta { margin-top: 15px }
  .refresh { display: none }
  .switch { margin-left: auto; margin-right: 2px }
  .switch button { width: 29px; height: 29px }
  .page-title .t-button { padding-inline: 11px; font-size: 13px }
  .page-title h1 { font-size: 23px }
  .total { padding: 1px 6px }
}
@media (max-width: 365px) { .total { display: none } }
</style>
