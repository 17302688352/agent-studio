import type { components } from './openapi'
import { requestJSON } from './http'

type Schemas = components['schemas']
export type Skill = Schemas['SkillVersionSummary']
export type SkillDetail = Schemas['SkillVersionDetail']
export type SkillBinding = Schemas['AgentSkillBinding']
export type DependencyCheck = Schemas['SkillDependencyCheck']
export type SkillDraft = Schemas['SkillDraftRead']
export type SkillDraftSummary = Schemas['SkillDraftSummary']
export type SkillContent = Schemas['SkillDraftContent']
export type SkillPreview = Schemas['SkillDraftCreate']

export function previewSkill(file: File, signal?: AbortSignal) {
  return requestJSON<SkillPreview>('/api/skills/uploads/preview?filename=' + encodeURIComponent(file.name),
    { method: 'POST', body: file, signal })
}

export function previewResource(file: File) {
  return requestJSON<string>('/api/skills/uploads/resource?filename=' + encodeURIComponent(file.name),
    { method: 'POST', body: file })
}

const drafts = '/api/skills/drafts'

export function listSkillDrafts(signal?: AbortSignal) {
  return requestJSON<SkillDraftSummary[]>(drafts, { signal })
}

export function getSkillDraft(id: string, signal?: AbortSignal) {
  return requestJSON<SkillDraft>(drafts + '/' + encodeURIComponent(id), { signal })
}

export function createSkillDraft(body: Schemas['SkillDraftCreate']) {
  return requestJSON<SkillDraft>(drafts, { method: 'POST', body })
}

export function updateSkillDraft(id: string, body: Schemas['SkillDraftUpdate']) {
  return requestJSON<SkillDraft>(drafts + '/' + encodeURIComponent(id), { method: 'PUT', body })
}

// 发布只接受服务端已经保存的修订，不能携带另一份临时正文。
export function publishSkillDraft(id: string, revision: number) {
  return requestJSON<SkillDetail>(drafts + '/' + encodeURIComponent(id) + '/publish', {
    method: 'POST', body: { revision },
  })
}

const root = '/api/skills/versions'
const path = (id: string) => root + '/' + encodeURIComponent(id)

export function listSkills(page: number, signal?: AbortSignal) {
  return requestJSON<Schemas['SkillVersionPage']>(root + '?page_size=100&page=' + page, { signal })
}

export function getSkill(id: string, signal?: AbortSignal) {
  return requestJSON<SkillDetail>(path(id), { signal })
}

export function importSkill(body: Schemas['SkillVersionImport']) {
  return requestJSON<SkillDetail>(root + '/import', { method: 'POST', body })
}

export function setSkillEnabled(id: string, enabled: boolean) {
  return requestJSON<Schemas['SkillVersionPolicyRead']>(path(id) + '/enabled', {
    method: 'PUT', body: { enabled },
  })
}

export function checkSkill(id: string, agent: string, signal?: AbortSignal, proposed?: Schemas['MCPBinding'][]) {
  return requestJSON<DependencyCheck>(path(id) + '/dependencies?agent_id=' + encodeURIComponent(agent),
    proposed ? { method: 'POST', body: proposed, signal } : { signal })
}
