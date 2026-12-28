import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ApiError, getReferences, getServer, listServers,
  type Detail, type Reference, type Server, type Summary,
} from '@agent-studio/sdk/mcp'

export const label = (s: Pick<Server, 'transport'>) => s.transport === 'http' ? 'Streamable HTTP' : 'stdio'
export const target = (s: Server) => s.transport === 'http' ? s.target : '内置依赖查询'
export const status = (s: Server) => !s.enabled ? '已停用' : s.last_error ? '刷新失败' : s.discovered_at ? '已发现' : '待发现'
export function message(err: unknown) {
  if (err instanceof ApiError) {
    if (err.problem) return err.problem.message
    if (err.status === 422) return '参数格式不正确，请检查服务配置或工具输入。'
  }
  return '暂时无法连接 Studio API，请检查服务后重试。'
}
export const conflicts = (err: unknown) =>
  err instanceof ApiError && (err.status === 404 || err.problem?.code === 'MCP_REVISION_CONFLICT')

export function useMcp() {
  const router = useRouter()
  const route = useRoute()
  const query = ref('')
  const filter = ref('all')
  const loading = ref(true)
  const listError = ref('')
  const items = shallowRef<Summary[]>([])
  const selected = computed(() => typeof route.query.server === 'string' ? route.query.server : '')
  const matches = computed(() => {
    const term = query.value.trim().toLowerCase()
    return items.value.filter(s => [s.name, target(s), label(s)].some(str => str.toLowerCase().includes(term))
      && (filter.value === 'all' || (filter.value === 'error' ? !!s.last_error : s.enabled === (filter.value === 'enabled'))))
  })
  const active = computed(() => matches.value.find(s => s.id === selected.value)?.id ?? matches.value[0]?.id)
  const detail = shallowRef<Detail>()
  const refs = shallowRef<Reference[]>()
  const readError = ref('')
  const refsError = ref('')
  let controller: AbortController | undefined

  function resetSearch() {
    query.value = ''
    filter.value = 'all'
  }

  function select(id?: string) {
    return router.replace({ name: 'mcp', query: id ? { server: id } : {} })
  }

  // 只在列表中缓存摘要。所有分页读完才替换，避免搜索时遗漏第二页的服务。
  async function load(focus?: string) {
    controller?.abort()
    controller = new AbortController()
    const { signal } = controller
    loading.value = true
    listError.value = ''
    try {
      const found = new Map<string, Summary>()
      for (let page = 1; ; page++) {
        const result = await listServers(page, AbortSignal.any([signal, AbortSignal.timeout(12000)]))
        for (const item of result.items) found.set(item.id, item)
        if (!result.items.length || result.page_size * page >= result.total) break
      }
      if (signal.aborted) return
      items.value = [...found.values()]
      if (focus !== undefined) {
        resetSearch()
        await select(focus || undefined)
      } else if (selected.value && !found.has(selected.value)) await select()
    } catch (e) {
      if (!signal.aborted) listError.value = message(e)
    } finally {
      if (!signal.aborted) loading.value = false
    }
  }

  // 切换服务、刷新或离开页面时丢弃旧响应，引用失败不妨碍读取已保存目录。
  watch([active, loading, listError], ([id, pending, failed], _, cleanup) => {
    detail.value = undefined
    refs.value = undefined
    refsError.value = readError.value = ''
    if (!id || pending || failed) return
    const read = new AbortController()
    const signal = AbortSignal.any([read.signal, AbortSignal.timeout(12000)])
    cleanup(() => read.abort())
    void getServer(id, signal).then(data => {
      if (!read.signal.aborted) {
        detail.value = data
        const { tools, ...server } = data
        items.value = items.value.map(s => s.id === id ? { ...server, tool_count: tools.length } : s)
      }
    }).catch(e => { if (!read.signal.aborted) readError.value = message(e) })
    void getReferences(id, signal).then(data => {
      if (!read.signal.aborted) refs.value = data
    }).catch(e => { if (!read.signal.aborted) refsError.value = message(e) })
  })
  onMounted(() => load())
  onUnmounted(() => controller?.abort())
  return { query, filter, matches, active, selected, items, detail, refs, refsError, loading, listError,
    readError, load, resetSearch, select }
}
