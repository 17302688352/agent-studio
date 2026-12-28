<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { Button as TButton } from 'tdesign-vue-next'
import { ArrowLeft, ArrowUpRight, ChevronRight, Globe2, ListFilter, Plus, RefreshCw, Search, SquareTerminal } from '@lucide/vue'
import type { Server, ServerConfig } from '@agent-studio/sdk/mcp'
import ServerForm from './ServerForm.vue'
import ServerPanel from './ServerPanel.vue'
import { label, status, useMcp } from './useMcp'

const { items, query, filter, matches, active, selected, detail, loading, readError, listError, load,
  select, resetSearch, refs, refsError } = useMcp()
const form = ref<InstanceType<typeof ServerForm>>()
const panel = ref<InstanceType<typeof ServerPanel>>()
const editing = ref<{ server?: Server; preset?: ServerConfig }>()
const starters: ServerConfig[] = [
  { name: '内置依赖查询', transport: 'stdio', target: 'dependencies', enabled: true },
  { name: 'Cloudflare 文档', transport: 'http', target: 'https://docs.mcp.cloudflare.com/mcp', enabled: true },
]

function saved(server?: Server) {
  editing.value = undefined
  void load(server?.id)
}

// 路由切换和浏览器关闭也要保护尚未保存的表单，执行中的试调不能静默丢失。
function needsGuard() {
  return form.value?.dirty || form.value?.busy || panel.value?.guarded
}
function leave() {
  if (!needsGuard()) return true
  if (form.value?.busy || panel.value?.working) return false
  return window.confirm('离开将放弃未保存的更改，确定离开吗？')
}
function unload(event: BeforeUnloadEvent) {
  if (needsGuard()) event.preventDefault()
}
onBeforeRouteLeave(leave)
onBeforeRouteUpdate(() => {
  if (!leave()) return false
  editing.value = undefined
})
onMounted(() => window.addEventListener('beforeunload', unload))
onBeforeUnmount(() => window.removeEventListener('beforeunload', unload))
</script>

<template>
  <main class="page mcp" :class="{ inspecting: selected && active }">
    <header class="page-title">
      <h1>MCP 服务</h1><span v-if="items.length" class="total">{{ items.length }}</span>
      <button class="push icon-button" title="重新加载" aria-label="重新加载服务列表" :disabled="loading || panel?.working" @click="load()"><RefreshCw /></button>
      <TButton :disabled="loading || !!listError || panel?.working" @click="editing = {}"><Plus />添加服务</TButton>
    </header>
    <div v-if="listError" class="state" role="alert">{{ listError }}<button class="inline-link" @click="load()">重新加载</button></div>
    <div v-else-if="loading && !items.length" class="state" role="status">正在读取服务…</div>
    <section v-else-if="!items.length" class="welcome">
      <div class="connect" aria-hidden="true">
        <div class="stamp terminal"><SquareTerminal /></div><i></i>
        <div class="stamp cloud"><Globe2 /></div>
      </div>
      <h2>连接第一个服务</h2>
      <p>接入本地或远程 MCP 服务，在这里发现和试调工具。</p>
      <div class="examples">
        <button v-for="s in starters" :key="s.transport" @click="editing = { preset: s }">
          <div class="stamp" :class="s.transport === 'http' ? 'cloud' : 'terminal'"><Globe2 v-if="s.transport === 'http'" /><SquareTerminal v-else /></div>
          <span><strong>{{ s.name }}</strong><small>{{ label(s) }}</small></span><ArrowUpRight />
        </button>
      </div>
    </section>
    <div v-else class="browser">
      <section class="catalog" aria-label="服务列表">
        <div class="searchbar">
          <label><Search /><input v-model="query" :disabled="panel?.working" type="search" aria-label="搜索服务" placeholder="搜索服务或地址" /></label>
          <label class="filter" :class="{ active: filter !== 'all' }" title="筛选服务"><ListFilter />
            <select v-model="filter" :disabled="panel?.working" aria-label="筛选服务">
              <option value="all">全部服务</option><option value="enabled">已启用</option>
              <option value="disabled">已停用</option><option value="error">刷新失败</option>
            </select>
          </label>
        </div>
        <div class="list">
          <button v-for="s in matches" :key="s.id" class="entry" :aria-pressed="active === s.id" @click="select(s.id)">
            <span class="stamp" :class="s.transport === 'http' ? 'cloud' : 'terminal'"><Globe2 v-if="s.transport === 'http'" /><SquareTerminal v-else /></span>
            <span class="summary"><strong>{{ s.name }}</strong>
              <small><i :class="{ live: s.enabled && s.discovered_at, bad: s.enabled && s.last_error }" />{{ status(s) }} <b>·</b> {{ s.tool_count }} 个工具</small>
            </span><ChevronRight class="drill" />
          </button>
          <div v-if="!matches.length" class="state">没有匹配的服务<button class="inline-link" @click="resetSearch">清除筛选</button></div>
        </div>
      </section>
      <section v-if="active" class="document" aria-label="服务详情">
        <button class="back" @click="select()"><ArrowLeft />全部服务</button>
        <div v-if="readError" class="state" role="alert">{{ readError }}<button class="inline-link" @click="load()">重新加载</button></div>
        <ServerPanel v-else-if="detail" :key="detail.id" ref="panel" :server="detail" :references="refs" :refs-error="refsError"
          @edit="editing = { server: detail }" @reload="load()" @deleted="load('')" />
        <div v-else class="state" role="status">正在读取目录…</div>
      </section>
    </div>
    <ServerForm v-if="editing" ref="form" v-bind="editing" :references="refs?.length"
      @saved="saved" @close="editing = undefined" @reload="saved()" />
  </main>
</template>

<style scoped src="../skills/library.css"></style>
<style scoped>
@media (max-height: 580px) {
  .document { overflow-y: auto }
  .mcp .welcome { overflow-y: auto; padding-block: 24px }
}
.mcp { height: 100%; display: flex; flex-direction: column; padding-bottom: 24px }
.summary { flex: 1 }
.summary strong { white-space: nowrap; overflow: hidden; text-overflow: ellipsis }
.entry i { margin-left: 0; width: 6px; height: 6px }
.entry i.bad { background: #c47b29 }
.entry b { margin-inline: 2px; font-weight: 400 }
.stamp { display: grid; place-items: center; width: 38px; height: 38px; border-radius: 12px; flex: none }
.stamp svg { width: 21px; height: 21px }
.terminal { color: #6652b8; background: linear-gradient(145deg, #efedfe, #e3dffa) }
.cloud { color: #147866; background: linear-gradient(145deg, #e5f7f2, #d4eee7) }
.welcome { text-align: center; margin: auto; padding-block: 36px 14vh; max-width: 100% }
.connect { display: flex; align-items: center; justify-content: center; margin: 0 auto 28px; width: 100%; height: 98px; position: relative; isolation: isolate }
.connect:before { content: ''; position: absolute; inset: -26px 0; background: radial-gradient(#d7d6dc .85px, transparent 1px) center / 12px 12px; mask-image: radial-gradient(ellipse, black 10%, transparent 68%); z-index: -1 }
.connect .stamp { width: 67px; height: 67px; border-radius: 20px; transform: rotate(-10deg); box-shadow: 0 4px 0 #dcd5f6, inset 0 0 0 1px #8776d214 }
.connect .cloud { transform: rotate(10deg); box-shadow: 0 4px 0 #c2e5dc, inset 0 0 0 1px #197f6814 }
.connect .stamp svg { width: 36px; height: 36px; stroke-width: 1.65 }
.connect i { display: block; width: 5px; height: 5px; background: #8d9da0; margin: 0 40px; border-radius: 50%; box-shadow: -14px 0 #aba2d2, 14px 0 #7fb9ac }
.welcome h2 { font-size: 24px; font-weight: 600; letter-spacing: -.03em; margin: 0 0 8px }
.welcome p { color: var(--secondary); line-height: 1.8; text-wrap: balance }
.examples { display: flex; justify-content: center; flex-wrap: wrap; margin: 30px auto 0; gap: 12px }
.examples button { justify-content: flex-start; padding: 15px; gap: 12px; width: 236px; background: #f8f8f7; border-radius: 16px; text-align: left }
.examples button:hover { background: #f0f0ee }
.examples strong { font-weight: 550 }
.examples small { display: block; margin-top: 3px; color: var(--muted) }
.examples button > svg { margin-left: auto; align-self: flex-start; color: var(--muted); width: 15px }
@media (max-width: 995px) {
  .entry { align-items: center }
  .catalog { overflow: hidden }
  .document { flex: 1 }
  .welcome { padding-bottom: 48px }
  .examples button { width: min(100%, 296px) }
}
</style>
