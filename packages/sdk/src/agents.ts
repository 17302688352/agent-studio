import type { components } from './openapi'
import { requestJSON } from './http'

export { ApiError } from './http'
type Schemas = components['schemas']
export type Agent = Schemas['AgentRead']
export type AgentPage = Schemas['AgentPage']

const path = (id: string) => '/api/agents/' + encodeURIComponent(id)

export function listAgents(page: number, pageSize: number, signal?: AbortSignal) {
  const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
  return requestJSON<AgentPage>('/api/agents?' + query, { signal })
}

export function getAgent(id: string, signal?: AbortSignal) {
  return requestJSON<Agent>(path(id), { signal })
}

export function createAgent(body: Schemas['AgentCreate']) {
  return requestJSON<Agent>('/api/agents', { method: 'POST', body })
}

export function updateAgent(id: string, body: Schemas['AgentUpdate']) {
  return requestJSON<Agent>(path(id), { method: 'PATCH', body })
}

export function archiveAgent(id: string, body: Schemas['AgentArchive']) {
  return requestJSON<Agent>(path(id) + '/archive', { method: 'POST', body })
}
