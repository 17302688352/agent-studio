import type { components } from './openapi'
import { requestJSON as send } from './http'
export { ApiError } from './http'

type S = components['schemas']
export type ServerConfig = S['ServerCreate']
export type Server = S['ServerRead']
export type Summary = S['ServerSummary']
export type Detail = S['ServerDetail']
export type Tool = S['ToolRead']
export type Reference = S['ToolReference']
export type Discovery = S['Discovery']
export type Trial = S['TrialResult']
export type MCPBinding = S['MCPBinding']
export type MCPOption = S['MCPOption']
export type MCPOptions = S['MCPOptions']

export const getMcpOptions = (agent: string, signal: AbortSignal) =>
  requestJSON<MCPOptions>('/api/agents/' + encodeURIComponent(agent) + '/mcp-options', { signal })

const root = '/api/mcp/servers'
const path = (id: string) => root + '/' + encodeURIComponent(id)

// 后端发现与试调各有 15 秒预算，额外留出连接清理和网络时间。超时不重放写请求。
function requestJSON<T>(url: string, options: Parameters<typeof send>[1]) {
  return send<T>(url, { ...options, signal: options?.signal ?? AbortSignal.timeout(45000) })
}

export const listServers = (page: number, signal?: AbortSignal) =>
  requestJSON<S['ServerPage']>(root + '?page_size=100&page=' + page, { signal })

export const getServer = (id: string, signal?: AbortSignal) =>
  requestJSON<Detail>(path(id), { signal })

export const getReferences = (id: string, signal?: AbortSignal) =>
  requestJSON<Reference[]>(path(id) + '/references', { signal })

export const createServer = (body: ServerConfig) =>
  requestJSON<Server>(root, { method: 'POST', body })

export const editServer = (id: string, body: S['ServerUpdate']) =>
  requestJSON<Server>(path(id), { method: 'PUT', body })

export const setEnabled = ({ id, revision }: Server, enabled: boolean) =>
  requestJSON<Server>(path(id) + '/enabled', { method: 'PATCH', body: { enabled, revision } })

export const deleteServer = ({ id, revision }: Server) =>
  requestJSON<void>(path(id) + '?revision=' + revision, { method: 'DELETE' })

// 预览不写库。提交只传打开预览时的修订号，服务端重新拉取可信定义。
export const testServer = ({ id, revision }: Server) =>
  requestJSON<S['ConnectionCheck']>(path(id) + '/test', { method: 'POST', body: { revision } })

export const discover = ({ id, revision }: Server) =>
  requestJSON<Discovery>(path(id) + '/discover', { method: 'POST', body: { revision } })

export const refreshCatalog = ({ id, revision }: Server) =>
  requestJSON<S['RefreshResult']>(path(id) + '/refresh', { method: 'POST', body: { revision } })

export const trialTool = (id: string, body: S['ToolTrial']) =>
  requestJSON<Trial>(path(id) + '/trial', { method: 'POST', body })
