import { computed, onMounted, onUnmounted, ref } from 'vue'
import { listSkills, type Skill } from '@agent-studio/sdk/skills'

// 两个入口只加载摘要，搜索覆盖所有版本，正文在选中后单独读取。
export function useSkills() {
  const items = ref<Skill[]>([])
  const loading = ref(true)
  const failed = ref(false)
  const query = ref('')
  const byId = computed(() => new Map(items.value.map(s => [s.id, s])))
  const matches = computed(() => {
    const term = query.value.trim().toLowerCase()
    return items.value.filter(s => [s.name, s.description, s.version].some(v => v.toLowerCase().includes(term)))
  })
  let controller: AbortController | undefined

  async function load() {
    controller?.abort()
    controller = new AbortController()
    const { signal } = controller
    loading.value = true
    failed.value = false
    try {
      const found = new Map<string, Skill>()
      for (let page = 1; ; page++) {
        const result = await listSkills(page, signal)
        for (const item of result.items) found.set(item.id, item)
        if (!result.items.length || page * result.page_size >= result.total) break
      }
      if (!signal.aborted) items.value = [...found.values()]
    } catch {
      if (!signal.aborted) failed.value = true
    } finally {
      if (!signal.aborted) loading.value = false
    }
  }
  onMounted(load)
  onUnmounted(() => controller?.abort())
  return { items, matches, byId, loading, failed, query, load }
}
