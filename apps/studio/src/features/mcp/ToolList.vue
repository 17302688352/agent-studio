<script setup lang="ts">
import { computed, ref } from 'vue'
import { Braces, Check, ChevronRight, Copy, Play, Search } from '@lucide/vue'
import type { Tool } from '@agent-studio/sdk/mcp'
import { useCopy } from '../editor/useCopy'

const props = defineProps<{ tools: Tool[]; disabled: boolean }>()
defineEmits<{ trial: [tool: Tool] }>()
const { feedback, copy } = useCopy()
const open = ref('')
const query = ref('')
const matches = computed(() => props.tools.filter(t => (t.name + ' ' + t.description).toLowerCase().includes(query.value.trim().toLowerCase())))
const schema = (t: Tool) => JSON.stringify(t.input_schema, null, 2)
</script>

<template>
  <label v-if="tools.length > 1" class="find"><Search /><input v-model="query" type="search" placeholder="搜索工具名称或描述" aria-label="搜索工具" /></label>
  <div v-if="!matches.length" class="state">没有匹配的工具</div>
  <article v-for="t in matches" :key="t.definition_id">
    <div class="row">
      <button class="tool" :aria-expanded="open === t.name" @click="open = open === t.name ? '' : t.name">
        <ChevronRight /><span>{{ t.name }}</span>
      </button>
      <button class="play" :aria-label="'试调 ' + t.name" :disabled="disabled" @click="$emit('trial', t)"><Play />试调</button>
    </div>
    <p v-if="t.description" :class="{ excerpt: open !== t.name }">{{ t.description }}</p>
    <div v-if="open === t.name" class="schema">
      <div><Braces />输入 Schema <button aria-label="复制 Schema" class="push icon-button" @click="copy(schema(t))"><Check v-if="feedback === '已复制'" /><Copy v-else /></button></div>
      <pre tabindex="0">{{ schema(t) }}</pre>
    </div>
  </article>
</template>

<style scoped>
.find, .row, .schema div { display: flex; align-items: center; gap: 8px }
.find { margin: 14px 0 0; background: var(--canvas); border-radius: 10px; padding: 9px 12px; color: var(--muted) }
.find input { width: 100%; outline: none; border: none; background: transparent }
.find:focus-within { outline: 1px solid #8791a0 }
article { padding: 16px 0 19px }
article + article { border-top: 1px solid var(--line) }
.tool { flex: 1; min-width: 0; gap: 7px; justify-content: start; text-align: left; font-weight: 550; line-height: 1.5; min-height: 32px; overflow-wrap: anywhere; font-size: 15px }
.tool svg { width: 15px; color: var(--muted); transition: transform .15s }
.tool[aria-expanded=true] svg { transform: rotate(90deg) }
.play { border-radius: 8px; padding: 6px 10px; gap: 6px; font-size: 13px; background: var(--canvas); flex: none }
.play svg { width: 13px; height: 13px; stroke-width: 2 }
.play:enabled:hover { background: #eaeae8 }
.play:disabled { opacity: .4 }
p { margin: 4px 0 0 22px; font-size: 13px; line-height: 1.75; color: var(--secondary); overflow-wrap: anywhere; white-space: pre-line }
.excerpt { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; white-space: normal }
.schema { margin: 14px 0 0 22px; background: #f8f8f7; padding: 11px 15px 15px; border-radius: 12px }
.schema div { color: var(--secondary); font-size: 12px }
pre { margin: 8px 0 0; max-height: 330px; overflow: auto; font: 12px/1.7 Consolas,monospace; white-space: pre-wrap; overflow-wrap: anywhere }
</style>
