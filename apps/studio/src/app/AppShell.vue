<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, version, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowUpRight, BookOpen, PanelLeft, Menu, Monitor, X, Search, CornerDownLeft, RefreshCw } from '@lucide/vue'
import { navigation } from './navigation'
import Modal from '../components/Modal.vue'

const route = useRoute()
const router = useRouter()
const query = ref('')
const finder = ref(false)
const selected = ref(0)
const shortcut = navigator.platform.includes('Mac') ? '⌘ K' : 'Ctrl K'
const results = computed(() => navigation.flatMap(group => group.items)
  .filter(item => (item.title + item.name).includes(query.value.trim().toLowerCase())))

function findModule() {
  query.value = ''
  selected.value = 0
  finder.value = true
}

function move(delta: number) {
  if (!results.value.length) return
  selected.value = (selected.value + delta + results.value.length) % results.value.length
}

function visit(index: number) {
  const item = results.value[index]
  if (!item) return
  finder.value = false
  closeMenu()
  void router.push({ name: item.name })
}

function onShortcut(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k' && !document.querySelector('dialog[open]')) {
    event.preventDefault()
    findModule()
  }
}
const docsUrl = import.meta.env.DEV ? 'http://127.0.0.1:8200/docs' : '/docs'
const mode = import.meta.env.MODE
const origin = location.origin
const sidebar = ref(false)
const focusSidebar = ref(true)
const collapsed = computed({
  get: () => route.meta.focus ? focusSidebar.value : sidebar.value,
  set(value: boolean) {
    if (route.meta.focus) focusSidebar.value = value
    else sidebar.value = value
  },
})
const mobileOpen = ref(false)
const environment = ref(false)
const toggle = ref<HTMLButtonElement>()
const close = ref<HTMLButtonElement>()
const connection = ref<'checking' | 'online' | 'offline'>('checking')
const narrow = matchMedia('(max-width: 760px)')

async function checkConnection() {
  connection.value = 'checking'
  try {
    const response = await fetch('/health', { cache: 'no-store', signal: AbortSignal.timeout(4000) })
    connection.value = response.ok && (await response.json()).status === 'ok' ? 'online' : 'offline'
  } catch {
    connection.value = 'offline'
  }
}

function closeMenu() { mobileOpen.value = false }
watch(() => route.fullPath, closeMenu)
watch(mobileOpen, open => {
  if (open) close.value?.focus()
  else toggle.value?.focus()
}, { flush: 'post' })
onMounted(() => {
  void checkConnection()
  narrow.addEventListener('change', closeMenu)
  window.addEventListener('keydown', onShortcut)
  window.addEventListener('focus', checkConnection)
})
onUnmounted(() => {
  narrow.removeEventListener('change', closeMenu)
  window.removeEventListener('keydown', onShortcut)
  window.removeEventListener('focus', checkConnection)
})
</script>

<template>
  <div class="shell" :class="{ collapsed, open: mobileOpen }">
    <div v-if="mobileOpen" class="scrim" @click="closeMenu"></div>
    <aside aria-label="主导航" @keydown.esc="closeMenu">
      <div class="brand">
        <RouterLink to="/agents" aria-label="Agent Studio" @click="closeMenu">
          <img src="../studio.svg" alt="" /><span>Agent Studio</span>
        </RouterLink>
        <button ref="close" class="icon-button push mobile" aria-label="关闭导航" @click="closeMenu"><X /></button>
      </div>
      <button class="find item" aria-label="快速前往" title="快速前往" @click="findModule">
        <Search /><span>快速前往</span><kbd>{{ shortcut }}</kbd>
      </button>
      <nav>
        <section v-for="group in navigation" :key="group.title">
          <p>{{ group.title }}</p>
          <RouterLink v-for="item in group.items" :key="item.name" :to="{ name: item.name }" class="item"
            :title="item.title" :aria-label="item.title" :class="{ current: (route.meta.section ?? route.name) === item.name }"
            @click="closeMenu">
            <component :is="item.icon" /><span>{{ item.title }}</span>
          </RouterLink>
        </section>
      </nav>
      <div class="bottom">
        <a class="item" :href="docsUrl" title="接口文档" aria-label="接口文档" target="_blank" rel="noopener">
          <BookOpen /><span>接口文档</span><ArrowUpRight class="end" />
        </a>
        <button class="item" @click="environment = true" aria-label="查看运行环境" title="运行环境">
          <Monitor /><span>运行环境</span><i :class="connection" :title="connection"></i>
        </button>
        <button class="item desktop" :title="collapsed ? '展开侧栏' : '收起侧栏'" :aria-label="collapsed ? '展开侧栏' : '收起侧栏'" @click="collapsed = !collapsed">
          <PanelLeft /><span>收起侧栏</span>
        </button>
      </div>
    </aside>
    <div class="workspace" :inert="mobileOpen">
      <header class="mobile">
        <button ref="toggle" class="icon-button" aria-label="打开导航" @click="mobileOpen = true"><Menu /></button>
        <RouterLink to="/agents"><img src="../studio.svg" alt="" />Agent Studio</RouterLink>
        <button class="icon-button" aria-label="快速前往" @click="findModule"><Search /></button>
      </header>
      <div :key="route.path" class="content"><slot /></div>
    </div>
    <Modal v-if="finder" title="快速前往" @close="finder = false">
      <div class="search">
        <Search />
        <input v-model="query" autofocus aria-label="查找模块" placeholder="查找模块…" @input="selected = 0"
          @keydown.down.prevent="move(1)" @keydown.up.prevent="move(-1)" @keydown.enter.prevent="!$event.isComposing && visit(selected)" />
      </div>
      <button v-for="(item, index) in results" :key="item.name" class="item" :class="{ current: index === selected }"
        @mouseenter="selected = index" @click="visit(index)">
        <component :is="item.icon" />{{ item.title }}<CornerDownLeft v-if="index === selected" class="end" />
      </button>
      <p v-if="!results.length">没有匹配的模块</p>
    </Modal>
    <Modal v-if="environment" title="运行环境" @close="environment = false">
      <dl>
        <dt>API 状态</dt><dd><button :disabled="connection === 'checking'" @click="checkConnection">{{ { online: '在线', offline: '离线', checking: '检查中' }[connection] }} <RefreshCw /></button></dd>
        <dt>运行模式</dt><dd>{{ mode }}</dd>
        <dt>Vue 版本</dt><dd>{{ version }}</dd>
        <dt>访问地址</dt><dd>{{ origin }}</dd>
      </dl>
    </Modal>
  </div>
</template>

<style scoped>
.shell { height: 100dvh; display: flex; background: var(--canvas) }
aside { display: flex; flex-direction: column; width: clamp(214px, 17vw, 246px); padding: 26px 15px 18px; flex: none }
.brand, .brand a, .item, header, header a, dd button, .search { display: flex; align-items: center }
.brand { padding: 0 9px; margin-bottom: 32px }
.brand a, header a { gap: 10px; font-size: 18px; font-weight: 650; letter-spacing: -.7px }
img { width: 30px }
.item { height: 40px; width: 100%; justify-content: flex-start; padding: 0 12px; gap: 12px; color: #525357; margin-bottom: 3px; border-radius: 10px }
.item .lucide { width: 18px; height: 18px }
.item:hover { color: var(--ink); background: #00000009 }
.item.current { color: var(--ink); font-weight: 600; background: #e9e9e8 }
.find { color: var(--muted) }
kbd { font: 11px/1.6 var(--td-font-family); margin-left: auto; white-space: nowrap; background: #eaeae9; padding-inline: 6px; border-radius: 5px }
nav { min-height: 0; overflow-y: auto; padding-bottom: 4px }
section { margin: 26px 0 }
nav p, dialog p { color: var(--muted); font-size: 12px; margin: 0 12px 10px }
.bottom { margin-top: auto }
.bottom > * { font-size: 13px }
.item .end { width: 14px; color: var(--muted); margin-left: auto }
.item i { width: 7px; height: 7px; border-radius: 50%; background: #999; margin-left: auto }
.item .online { background: #35a171 }
.item .offline { background: var(--danger) }
.search { background: var(--hover); gap: 9px; padding: 0 12px; border-radius: 10px; margin-bottom: 14px }
.search:focus-within { box-shadow: 0 0 0 1px #a2a2a4 }
.search input { border: 0; background: transparent; outline: 0; flex: 1; height: 42px; min-width: 0 }
.workspace { min-width: 0; flex: 1; display: flex; flex-direction: column; background: white; margin: 9px 9px 9px 0; border-radius: 21px; overflow: hidden }
.content { flex: 1; overflow: auto }
dl { display: grid; grid-template-columns: auto 1fr; gap: 16px; margin: 0 }
dt { color: var(--secondary) }
dd { justify-self: end; overflow-wrap: anywhere }
dd button { gap: 8px }
.mobile { display: none }
@media (min-width: 761px) {
  .collapsed aside { width: 72px; padding-inline: 12px }
  .collapsed aside :is(span, p, i, kbd, .end) { display: none }
  .collapsed aside .item { justify-content: center }
}
@media (max-width: 760px) {
  .desktop { display: none }
  .mobile { display: flex }
  .workspace { margin: 0; border-radius: 0 }
  header { justify-content: space-between; padding: 8px 12px }
  header a { font-size: 16px; gap: 7px }
  header img { width: 23px }
  aside { display: none; position: fixed; inset: 0 auto 0 0; width: min(285px, 88vw); z-index: 5; background: var(--canvas) }
  .open aside { display: flex }
  .scrim { position: fixed; inset: 0; background: #15152742; z-index: 4 }
  .item { height: 44px }
}
</style>
