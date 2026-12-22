<script setup lang="ts">
import { onMounted, onUnmounted, ref, version, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowUpRight, BookOpen, Boxes, PanelLeft, Menu, SquareTerminal, Monitor, X, RefreshCw } from '@lucide/vue'
import Modal from '../components/Modal.vue'

const route = useRoute()
const docsUrl = import.meta.env.DEV ? 'http://127.0.0.1:8200/docs' : '/docs'
const mode = import.meta.env.MODE
const origin = location.origin
const collapsed = ref(false)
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
  window.addEventListener('focus', checkConnection)
})
onUnmounted(() => {
  narrow.removeEventListener('change', closeMenu)
  window.removeEventListener('focus', checkConnection)
})
</script>

<template>
  <div class="shell" :class="{ collapsed, open: mobileOpen }" @keydown.esc="closeMenu">
    <div v-if="mobileOpen" class="scrim" @click="closeMenu"></div>
    <aside aria-label="主导航">
      <div class="brand">
        <RouterLink to="/agents" @click="closeMenu"><img src="../studio.svg" alt="" />Agent Studio</RouterLink>
        <button class="icon-button push desktop" aria-label="收起侧栏" @click="collapsed = true"><PanelLeft /></button>
        <button ref="close" class="icon-button push mobile" aria-label="关闭导航" @click="closeMenu"><X /></button>
      </div>
      <nav>
        <p>工作区</p>
        <RouterLink to="/agents" :class="{ current: route.name !== 'debug' }" @click="closeMenu"><Boxes />Agents</RouterLink>
        <RouterLink to="/debug" :class="{ current: route.name === 'debug' }" @click="closeMenu"><SquareTerminal />模型调试</RouterLink>
      </nav>
      <div class="bottom">
        <a :href="docsUrl" target="_blank" rel="noopener"><BookOpen />接口文档<ArrowUpRight class="push external" /></a>
        <button @click="environment = true" aria-label="查看运行环境">
          <Monitor />运行环境<span class="push api"><i :class="connection"></i>{{ { online: 'API 在线', offline: 'API 离线', checking: '检查中' }[connection] }}</span>
        </button>
      </div>
    </aside>
    <div class="workspace" :inert="mobileOpen">
      <button v-if="collapsed" class="icon-button reveal desktop" aria-label="展开侧栏" @click="collapsed = false"><PanelLeft /></button>
      <header class="mobile">
        <button ref="toggle" class="icon-button" aria-label="打开导航" @click="mobileOpen = true"><Menu /></button>
        <RouterLink to="/agents">Agent Studio</RouterLink>
      </header>
      <div :key="route.path" class="content"><slot /></div>
    </div>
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
.shell { height: 100dvh; display: flex }
aside { display: flex; flex-direction: column; flex: 0 0 224px; background: #f7f8fa; padding: 20px 14px 16px }
.brand, .brand a, nav a, .bottom > *, .api, header, dd button { display: flex; align-items: center }
.brand { padding-left: 9px }
.brand a { gap: 10px; font-size: 17px; font-weight: 650; letter-spacing: -.6px }
.brand img { width: 27px }
.icon-button { color: var(--muted) }
nav { margin-top: 36px }
nav p { color: var(--muted); padding: 0 12px 10px; font-size: 12px }
nav a, .bottom > * { justify-content: flex-start; width: 100%; height: 37px; gap: 11px; padding: 0 12px; border-radius: 8px; color: #51535d; margin-bottom: 3px }
nav a:hover, .bottom > :hover, .brand button:hover { background: #eeeef2; color: var(--ink) }
nav .current { background: #eaeafa; color: #4846bd; font-weight: 600 }
.bottom { margin-top: auto }
.bottom > * { color: var(--secondary); font-size: 13px; padding-right: 9px }
.external { width: 14px; color: var(--muted) }
.api { gap: 6px; color: var(--muted); font-size: 11px }
.api i { background: var(--muted); width: 6px; height: 6px; border-radius: 50% }
.api .online { background: #29996c }
.api .offline { background: var(--danger) }
.workspace { min-width: 0; flex: 1; display: flex; flex-direction: column }
.content { flex: 1; overflow: auto }
.reveal { position: absolute; top: 10px; left: 12px; z-index: 1 }
dl { display: grid; grid-template-columns: auto 1fr; gap: 16px; margin: 0 }
dt { color: var(--secondary) }
dd { justify-self: end; overflow-wrap: anywhere }
dd button { gap: 8px }
.mobile { display: none }
@media (min-width: 761px) {
  .collapsed aside { display: none }
  .collapsed .content:has(.model-debug) { padding-left: 40px; background: #f7f8fa }
}
@media (max-width: 760px) {
  .desktop { display: none }
  .mobile { display: flex }
  header { padding: 7px 12px; gap: 6px; font-weight: 600; font-size: 16px }
  aside { display: none; position: fixed; inset: 0 auto 0 0; width: min(285px, 88vw); z-index: 5 }
  .open aside { display: flex }
  .scrim { position: fixed; inset: 0; background: #15152742; z-index: 4 }
  nav a, .bottom > * { height: 44px }
}
</style>
