<script setup lang="ts">
import { computed, ref } from 'vue'
import { Check, Copy, Braces, Eye, Cpu, SlidersHorizontal } from '@lucide/vue'
import type { Agent, Draft } from '@agent-studio/sdk/agents'
import { coverFor } from '../agents/cover'
import { useCopy } from './useCopy'

const props = defineProps<{ agent: Agent; config: Draft; modelName?: string }>()
const code = ref(false)
const json = computed(() => JSON.stringify({ revision: props.agent.revision, draft: props.config }, null, 2))
const { copy, feedback } = useCopy()
</script>

<template>
  <section class="preview" aria-label="智能体预览">
    <header>
      <button :aria-pressed="!code" @click="code = false"><Eye />外观预览</button>
      <button :aria-pressed="code" @click="code = true"><Braces />草稿 JSON</button>
      <button v-if="code" class="push" aria-label="复制草稿 JSON" @click="copy(json)">
        <Check v-if="feedback === '已复制'" /><Copy v-else />{{ feedback || '复制' }}
      </button>
    </header>
    <div v-if="!code" class="stage">
      <div class="scene" aria-hidden="true">
        <img :src="coverFor(agent.id)" alt="" />
      </div>
      <h2>{{ agent.name }}</h2>
      <p v-if="agent.description">{{ agent.description }}</p>
    </div>
    <div v-else class="json">
      <p>本次保存的请求体 · PUT</p>
      <pre>{{ json }}</pre>
    </div>
    <footer>
      <span :title="modelName"><Cpu /><span>{{ modelName || '未选择模型' }}</span></span>
      <span><SlidersHorizontal />{{ config.max_tokens || '—' }} tokens</span>
    </footer>
  </section>
</template>

<style scoped>
.preview { min-width: 0; min-height: 0; display: flex; flex-direction: column; border-radius: 19px; background: #f7f7f6; overflow: hidden }
header, button, footer, footer > span { display: flex; align-items: center }
header { margin: 18px 20px 0; gap: 4px; flex-wrap: wrap }
button { gap: 7px; color: var(--muted); font-size: 13px; padding: 8px 12px; border-radius: 10px; white-space: nowrap }
button:hover { color: var(--ink) }
button[aria-pressed=true] { background: white; color: var(--ink); font-weight: 550; box-shadow: 0 1px 3px #1515200b }
.stage, .json { flex: 1; min-height: 0; overflow: auto }
.stage { display: flex; flex-direction: column; align-items: center; text-align: center; padding: 28px; isolation: isolate }
.scene {
  position: relative; width: clamp(116px, 12vw, 172px); aspect-ratio: 1; flex: none;
  margin: auto 0 34px; border-radius: 50%;
}
.scene img { display: block; width: 100%; height: 100%; position: absolute; inset: 0; object-fit: cover; object-position: 72% center; border-radius: inherit }
.scene::before, .scene::after { content: ''; position: absolute; pointer-events: none; z-index: -1; border-radius: 50% }
.scene::before {
  inset: -60% -85%; filter: blur(16px);
  background: radial-gradient(ellipse at 65% 40%, #ffdbbf80, transparent 47%),
    radial-gradient(ellipse at 38% 50%, #b9d3fb99, transparent 55%),
    radial-gradient(ellipse at 58% 64%, #c3caebba, transparent 46%);
}
.scene::after { inset: -10%; border: 1px solid #ffffffc7; box-shadow: 0 0 0 12px #ffffff21 }
h2 { font-size: clamp(21px, 2vw, 28px); line-height: 1.35; letter-spacing: -.03em; font-weight: 650; overflow-wrap: anywhere; width: 100% }
.stage p { max-width: 370px; width: 100%; color: var(--secondary); margin-top: 10px; line-height: 1.8; overflow-wrap: anywhere; white-space: pre-wrap }
.stage > :last-child { margin-bottom: auto }
.json { padding: 30px }
.json p { color: var(--muted); font-size: 12px }
pre { color: #334159; font: 13px/1.9 ui-monospace, Consolas, monospace; white-space: pre-wrap; overflow-wrap: anywhere; user-select: text }
footer { gap: 18px; justify-content: center; margin: 18px 22px 24px; font-size: 12px; color: var(--secondary) }
footer > span { gap: 6px; min-width: 0; white-space: nowrap }
footer > span:last-child { flex: none }
footer span span { text-overflow: ellipsis; overflow: hidden }
footer .lucide { width: 14px }
@media(max-width: 600px) {
  header { margin: 12px 10px 0 }
  button { padding: 8px; gap: 4px; font-size: 12px }
  .push { font-size: 0; gap: 0 }
  .stage, .json { padding: 20px }
  footer { margin: 12px 16px 18px }
}
</style>
