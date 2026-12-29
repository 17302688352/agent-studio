import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { ApiError } from '@agent-studio/sdk/agents'
import {
  createSkillDraft, getSkill, getSkillDraft, publishSkillDraft, updateSkillDraft,
  type SkillContent, type SkillDraft,
} from '@agent-studio/sdk/skills'

const blank = (): SkillContent => ({
  version: '1.0.0', description: '', instructions: '', resources: {}, required_tools: [], optional_tools: [],
})

export function useSkillEditor() {
  const router = useRouter()
  const route = useRoute()
  const name = ref('')
  const content = ref(blank())
  const required = ref('')
  const optional = ref('')
  const draft = ref<SkillDraft>()
  const fromVersion = ref('')
  const loading = ref(true)
  const failed = ref(false)
  const busy = ref(false)
  const uploading = ref(false)
  const error = ref('')
  const confirming = ref(false)
  const signature = computed(() => JSON.stringify([name.value, content.value, required.value, optional.value]))
  const baseline = ref(signature.value)
  const dirty = computed(() => !loading.value && signature.value !== baseline.value)
  const savedTime = computed(() => draft.value && new Date(draft.value.updated_at)
    .toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }))

  // 从版本开始编辑时只复制内容和依赖，不继承版本 UUID 或授权。
  async function load() {
    loading.value = true
    failed.value = false
    error.value = ''
    name.value = fromVersion.value = ''
    content.value = blank()
    draft.value = undefined
    try {
      if (route.query.draft) {
        const saved = await getSkillDraft(String(route.query.draft))
        draft.value = saved
        name.value = saved.name
        content.value = structuredClone(saved.content)
      } else if (route.query.from) {
        const v = await getSkill(String(route.query.from))
        name.value = v.name
        fromVersion.value = v.version
        const parts = v.version.split('.')
        parts[2] = String(BigInt(parts[2]!) + 1n)
        content.value = {
          version: parts.join('.'), description: v.description, instructions: v.instructions,
          resources: v.resources, required_tools: v.required_tools, optional_tools: v.optional_tools,
        }
      }
      required.value = content.value.required_tools.join(', ')
      optional.value = content.value.optional_tools.join(', ')
      baseline.value = signature.value
    } catch {
      failed.value = true
    } finally {
      loading.value = false
    }
  }
  watch(() => route.fullPath, () => {
    if (draft.value && route.query.draft === draft.value.id) return
    void load()
  }, { immediate: true })

  const parse = (text: string) => text.split(/[\s,，]+/).filter(Boolean)
  // 第一次保存将地址替换为可恢复的草稿链接。后续保存携带上次成功写入的 revision。
  async function persist() {
    if (draft.value && !dirty.value) return draft.value
    const payload = { ...content.value, required_tools: parse(required.value), optional_tools: parse(optional.value) }
    const saved = draft.value
      ? await updateSkillDraft(draft.value.id, { revision: draft.value.revision, content: payload })
      : await createSkillDraft({ name: name.value.trim(), content: payload })
    draft.value = saved
    name.value = saved.name
    baseline.value = signature.value
    if (route.query.draft !== saved.id) {
      await router.replace({ name: 'skill-editor', query: { draft: saved.id } })
    }
    return saved
  }

  async function submit(publish = false) {
    if (busy.value || uploading.value || loading.value || failed.value) return
    error.value = ''
    confirming.value = false
    if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(name.value.trim())) {
      error.value = '技能名称请使用小写英文或数字，单词间用短横线连接。'
      return
    }
    busy.value = true
    try {
      const saved = await persist()
      if (publish) {
        const result = await publishSkillDraft(saved.id, saved.revision)
        busy.value = false
        await router.replace({ name: 'skills', query: { version: result.id } })
      }
    } catch (e) {
      error.value = e instanceof ApiError && e.status < 500
        ? e.issue?.msg || e.message : '请求未完成，请检查连接并核对技能库中的最新状态。'
    } finally {
      busy.value = false
    }
  }

  const guard = () => !busy.value && (!(dirty.value || uploading.value) || window.confirm('有尚未保存的编辑，确定离开吗？'))
  onBeforeRouteLeave(guard)
  onBeforeRouteUpdate(to => (busy.value && to.query.draft === draft.value?.id) || guard())
  function unload(e: BeforeUnloadEvent) {
    if (dirty.value || busy.value) e.preventDefault()
  }
  function shortcut(e: KeyboardEvent) {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') {
      e.preventDefault()
      if (!document.querySelector('dialog[open]')) void submit()
    }
  }
  onMounted(() => {
    window.addEventListener('beforeunload', unload)
    window.addEventListener('keydown', shortcut)
  })
  onBeforeUnmount(() => {
    window.removeEventListener('beforeunload', unload)
    window.removeEventListener('keydown', shortcut)
  })
  return { name, content, required, optional, draft, fromVersion, dirty, loading, failed, busy, error,
    uploading, confirming, savedTime, load, submit }
}
