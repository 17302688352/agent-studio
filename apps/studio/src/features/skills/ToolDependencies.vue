<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { Select as TSelect, Option as TOption } from 'tdesign-vue-next'
import { listSkillTools } from '@agent-studio/sdk/skills'

const required = defineModel<string[]>('required', { required: true })
const optional = defineModel<string[]>('optional', { required: true })
const catalog = ref<Awaited<ReturnType<typeof listSkillTools>>>([])
const loading = ref(true)
const failed = ref(false)
const controller = new AbortController()

onMounted(async () => {
  try { catalog.value = await listSkillTools(AbortSignal.any([controller.signal, AbortSignal.timeout(10000)])) }
  catch { failed.value = !controller.signal.aborted }
  finally { loading.value = false }
})
onUnmounted(() => controller.abort())

// 一个依赖名只列一次，显示可用来源。保留外部包自定义的映射名。
const options = computed(() => {
  const names = new Map<string, string[]>()
  for (const { name, source } of catalog.value) {
    if (!/^[A-Za-z_][A-Za-z0-9_-]{0,63}$/.test(name) || /^(mcp_|read_skill$|read_skill_resource$)/.test(name)) continue
    if (!names.has(name)) names.set(name, [])
    names.get(name)!.push(source)
  }
  for (const name of [...required.value, ...optional.value]) {
    if (!names.has(name)) names.set(name, [])
  }
  return [...names].map(([name, sources]) => ({ name, source: sources.join('、') }))
})
// 仅在目录没有匹配项时允许新增别名，避免把半截搜索词当作工具。
const requiredQuery = ref('')
const optionalQuery = ref('')
function choices(query: string) {
  const name = query.trim()
  if (!/^[A-Za-z_][A-Za-z0-9_-]{0,63}$/.test(name) || /^(mcp_|read_skill$|read_skill_resource$)/.test(name)
      || options.value.some(t => t.name.toLowerCase().includes(name.toLowerCase()))) return options.value
  return [...options.value, { name, source: '自定义' }]
}
const popupProps = { overlayClassName: 'skill-tool-options' }
</script>

<template>
  <section class="dependencies">
    <div>必需工具</div>
    <TSelect v-model="required" multiple filterable @input-change="requiredQuery = $event" :loading="loading" :popup-props="popupProps"
      placeholder="选择或输入工具名" aria-label="必需工具">
      <TOption v-for="t in choices(requiredQuery)" :key="t.name" :label="t.name" :value="t.name" :disabled="optional.includes(t.name)">
        {{ t.name }} <small>{{ t.source }}</small>
      </TOption>
    </TSelect>
    <div>可选工具</div>
    <TSelect v-model="optional" multiple filterable @input-change="optionalQuery = $event" :loading="loading" :popup-props="popupProps"
      placeholder="选择或输入工具名" aria-label="可选工具">
      <TOption v-for="t in choices(optionalQuery)" :key="t.name" :label="t.name" :value="t.name" :disabled="required.includes(t.name)">
        {{ t.name }} <small>{{ t.source }}</small>
      </TOption>
    </TSelect>
    <small v-if="failed" role="alert">目录读取失败，可输入工具名</small>
  </section>
</template>

<style scoped>
.dependencies { display: grid; min-width: 0; grid-template-columns: minmax(0, 1fr); gap: 7px; padding: 0 8px; font-size: 13px; color: var(--secondary) }
.dependencies > div:not(:first-child) { margin-top: 6px }
.dependencies :deep(.t-input) { border-radius: 8px; min-height: 36px; font-size: 13px; border-color: var(--line) }
.dependencies :deep(.t-tag) { max-width: 100% }
small { font-size: 12px; color: var(--muted); margin-left: 6px }
:global(.skill-tool-options) { min-width: min(350px, 85vw) }
</style>
