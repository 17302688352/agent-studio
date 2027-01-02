import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  ApiError, getAgent, getDraft, listModels, saveDraft,
  type Agent, type Draft, type ModelOption,
} from '@agent-studio/sdk/agents'
import { defaults as limitDefaults, limitFields, mergeLimits, validLimits, type Limits } from './executionLimits'

import type { MCPBinding } from '@agent-studio/sdk/mcp'
type EditableDraft = Draft & { limits: Limits, skills: NonNullable<Draft['skills']>, mcp_tools: MCPBinding[], knowledge_base_ids: string[] }

const grantKey = (t: MCPBinding) => JSON.stringify([t.server_id, t.tool_name])
const equal = (a?: MCPBinding, b?: MCPBinding) =>
  a?.definition_id === b?.definition_id && (a?.skill_alias ?? null) === (b?.skill_alias ?? null)

// 按服务和原名做三方合并。双方都改过同一授权时采用服务端版本，不能复活已撤销的权限。
function mergeTools(base: MCPBinding[], local: MCPBinding[], remote: MCPBinding[]) {
  const index = (list: MCPBinding[]) => new Map(list.map(t => [grantKey(t), t]))
  const [before, edited, merged] = [base, local, remote].map(index)
  for (const key of new Set([...before.keys(), ...edited.keys()])) {
    const item = edited.get(key)
    if (equal(before.get(key), item) || !equal(before.get(key), merged.get(key))) continue
    if (item) merged.set(key, item)
    else merged.delete(key)
  }
  return [...merged.values()]
}

// 绑定顺序决定提前加载顺序，换版、排序与切换加载模式都属于编辑。
function sameSkills(a: EditableDraft['skills'], b: EditableDraft['skills']) {
  return a.length === b.length && a.every((v, i) => v.version_id === b[i].version_id && v.preload === b[i].preload)
}

interface Snapshot {
  agent: Agent
  draft: Draft | null
  models: ModelOption[]
}

function defaults(snapshot?: Snapshot): EditableDraft {
  const draft = snapshot?.draft
  return {
    model_key: draft?.model_key ?? snapshot?.models[0]?.key ?? '',
    system_prompt: draft?.system_prompt ?? '',
    max_tokens: draft?.max_tokens ?? 1024,
    limits: { ...limitDefaults, ...draft?.limits },
    // PUT 会替换整份草稿，修改提示词时也要原样带上绑定及预加载设置。
    skills: draft?.skills?.map(binding => ({ ...binding })) ?? [],
    knowledge_base_ids: [...(draft?.knowledge_base_ids ?? [])],
    mcp_tools: draft?.mcp_tools?.map(tool => ({ ...tool })) ?? [],
  }
}

export function useAgentDraft(id: string) {
  const saved = ref<Snapshot>()
  const remote = ref<Snapshot>()
  const draft = ref(defaults())
  const loading = ref(true)
  const saving = ref(false)
  const loadError = ref('')
  const saveError = ref('')
  const controller = new AbortController()
  const model = computed(() => saved.value?.models.find(m => m.key === draft.value.model_key))
  const validTokens = computed(() => {
    const n = draft.value.max_tokens
    return Number.isInteger(n) && n >= 1 && n <= 4096
  })
  const dirty = computed(() => {
    if (!saved.value) return false
    const original = defaults(saved.value)
    return original.model_key !== draft.value.model_key ||
      original.system_prompt !== draft.value.system_prompt ||
      original.max_tokens !== draft.value.max_tokens ||
      !sameSkills(original.skills, draft.value.skills) ||
      original.knowledge_base_ids.length !== draft.value.knowledge_base_ids.length ||
      original.knowledge_base_ids.some(id => !draft.value.knowledge_base_ids.includes(id)) ||
      original.mcp_tools.length !== draft.value.mcp_tools.length ||
      original.mcp_tools.some(t => !equal(t, draft.value.mcp_tools.find(v => grantKey(v) === grantKey(t)))) ||
      limitFields.some(({ key }) => original.limits[key] !== draft.value.limits[key])
  })
  const valid = computed(() => !!model.value && !!draft.value.system_prompt.trim() &&
    validTokens.value && validLimits(draft.value.limits))
  const canSave = computed(() => dirty.value && valid.value && !saving.value)
  const payload = computed(() => ({
    revision: saved.value?.agent.revision ?? 0,
    draft: { ...draft.value, system_prompt: draft.value.system_prompt.trim() },
  }))

  async function read(): Promise<Snapshot> {
    const { signal } = controller
    const [agent, result, models] = await Promise.all([
      getAgent(id, signal), getDraft(id, signal), listModels(signal),
    ])
    // 基本信息和草稿共用 revision，不能把不同修订的响应拼到一起。
    if (agent.revision !== result.revision) throw new ApiError(409, '加载时数据已变更，请重试。')
    return { agent, draft: result.draft, models }
  }

  function reset() {
    if (saved.value) draft.value = defaults(saved.value)
    saveError.value = ''
  }

  async function load() {
    loading.value = true
    loadError.value = ''
    try {
      saved.value = await read()
      reset()
    } catch (cause) {
      const status = cause instanceof ApiError && cause.status
      loadError.value = status === 404 || status === 422 ? '此智能体不存在' : '暂时无法加载配置，请重试'
    } finally {
      loading.value = false
    }
  }

  async function save() {
    if (!saved.value || !canSave.value || remote.value) return false
    saving.value = true
    saveError.value = ''
    try {
      const result = await saveDraft(id, payload.value)
      saved.value.agent.revision = result.revision
      saved.value.draft = result.draft
      reset()
      return true
    } catch (cause) {
      const status = cause instanceof ApiError && cause.status
      if (status === 409) {
        try {
          remote.value = await read()
        } catch {
          saveError.value = '检测到版本冲突，暂时无法读取最新配置。已保留本地修改，请重试。'
        }
      } else if (status === 422) {
        const issue = cause instanceof ApiError ? cause.issue : undefined
        saveError.value = issue?.loc[2] === 'skills' || issue?.loc[2] === 'mcp_tools' || issue?.loc[2] === 'knowledge_base_ids'
          ? `${issue.msg}。本地修改已保留。`
          : '配置未通过校验，请检查模型、生成参数、执行限制和技能绑定。'
      } else if (status === 404) {
        saveError.value = '智能体不存在，请先复制提示词。'
      } else {
        saveError.value = '保存失败，已保留本地修改。请检查网络后重试。'
      }
      return false
    } finally {
      saving.value = false
    }
  }

  // 调试请求返回 409 时，读取期间用户仍可能在左栏继续编辑。
  async function syncDraft() {
    if (saving.value || remote.value) return false
    saveError.value = ''
    try {
      const latest = await read()
      if (saving.value || remote.value || latest.agent.revision < (saved.value?.agent.revision ?? 0)) return false
      if (dirty.value) {
        remote.value = latest
        return false
      }
      saved.value = latest
      reset()
      return true
    } catch {
      saveError.value = '暂时无法同步最新草稿，请重试。'
      return false
    }
  }

  // 只带入本地实际修改的字段。用户确认后更新编辑基线，仍需手动保存。
  const merged = computed(() => {
    if (!saved.value || !remote.value) return
    const original = defaults(saved.value)
    const latest = defaults(remote.value)
    const local = draft.value
    // 只重放本地增删，避免修改提示词时把远端已撤销的授权带回来。
    const bases = new Set(latest.knowledge_base_ids)
    for (const id of original.knowledge_base_ids) if (!local.knowledge_base_ids.includes(id)) bases.delete(id)
    for (const id of local.knowledge_base_ids) if (!original.knowledge_base_ids.includes(id)) bases.add(id)
    return {
      knowledge_base_ids: [...bases],
      model_key: local.model_key === original.model_key ? latest.model_key : local.model_key,
      system_prompt: local.system_prompt === original.system_prompt ? latest.system_prompt : local.system_prompt,
      max_tokens: local.max_tokens === original.max_tokens ? latest.max_tokens : local.max_tokens,
      limits: mergeLimits(original.limits, local.limits, latest.limits),
      // 将有序绑定视为一个字段，避免逐项合并出同名的两个版本。
      skills: sameSkills(original.skills, local.skills) ? latest.skills : local.skills,
      mcp_tools: mergeTools(original.mcp_tools, local.mcp_tools, latest.mcp_tools),
    }
  })

  function resolveConflict(keepLocal: boolean) {
    if (!remote.value || !merged.value) return
    const next = keepLocal ? merged.value : defaults(remote.value)
    saved.value = remote.value
    draft.value = { ...next, limits: { ...next.limits }, skills: next.skills.map(v => ({ ...v })) }
    remote.value = undefined
  }

  watch(draft, () => { saveError.value = '' }, { deep: true })
  onMounted(load)
  onUnmounted(() => controller.abort())

  return {
    saved, draft, model, payload, validTokens, dirty, canSave,
    load, loadError, loading, save, saveError, saving, reset,
    remote, merged, resolveConflict, syncDraft,
  }
}
