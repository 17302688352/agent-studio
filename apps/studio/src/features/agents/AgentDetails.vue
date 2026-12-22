<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { ArrowLeft, CircleAlert, GitCommitHorizontal } from '@lucide/vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError, getAgent, type Agent } from '@agent-studio/sdk/agents'
import AgentForm from './AgentForm.vue'
import AgentIcon from './AgentIcon.vue'

const props = defineProps<{ id: string }>()
const route = useRoute()
const router = useRouter()
const back = { name: 'agents', query: route.query }
const current = ref<Agent>()
const error = ref('')
const controller = new AbortController()

async function load() {
  error.value = ''
  try {
    current.value = await getAgent(props.id, controller.signal)
  } catch (cause) {
    error.value = cause instanceof ApiError && [404, 422].includes(cause.status)
      ? '此 Agent 已归档或不存在' : '暂时无法读取 Agent'
  }
}

onMounted(load)
onUnmounted(() => controller.abort())
</script>

<template>
  <main class="page">
    <RouterLink class="back" :to="back"><ArrowLeft />Agents</RouterLink>
    <template v-if="current">
      <div class="page-title">
        <AgentIcon :id="current.id" />
        <h1>{{ current.name }}</h1>
        <span class="push"><GitCommitHorizontal />r{{ current.revision }}</span>
      </div>
      <h2>基本信息</h2>
      <AgentForm :agent="current" @saved="router.replace(back)" @cancel="router.push(back)" />
    </template>
    <div v-else-if="error" class="state" role="alert">
      <CircleAlert />{{ error }}<button class="inline-link" @click="load">重试</button>
    </div>
    <p v-else class="state" role="status">正在读取 Agent…</p>
  </main>
</template>

<style scoped>
.page { max-width: 640px }
.back, .push { display: inline-flex; align-items: center; gap: 6px; color: var(--secondary) }
.back:hover { color: var(--accent) }
.page-title { margin-top: 32px; gap: 14px }
.page-title h1 { font-size: 24px; overflow-wrap: anywhere }
h2 { font-weight: 600; font-size: 16px; margin-bottom: 20px }
</style>
