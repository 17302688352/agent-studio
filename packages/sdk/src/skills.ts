import type { components } from './openapi'
import { requestJSON } from './http'

type Schemas = components['schemas']
export type Skill = Schemas['SkillVersionSummary']
export type SkillDetail = Schemas['SkillVersionDetail']
export type SkillBinding = Schemas['AgentSkillBinding']
export type DependencyCheck = Schemas['SkillDependencyCheck']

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
