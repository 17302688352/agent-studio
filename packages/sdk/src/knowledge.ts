import type { components } from './openapi'
import { requestJSON } from './http'

export { ApiError } from './http'
type Schema = components['schemas']
export type KnowledgeBase = Schema['BaseSummary']
export type BaseDetail = Schema['BaseDetail']
export type DocumentSummary = Schema['DocumentSummary']
export type DocumentDetail = Schema['DocumentDetail']
export type SearchResult = Schema['SearchResult']
export type SearchHit = Schema['SearchHit']

const root = '/api/knowledge-bases'
const path = (id: string) => root + '/' + encodeURIComponent(id)

export const listBases = () => requestJSON<KnowledgeBase[]>(root)
export const getBase = (id: string) => requestJSON<BaseDetail>(path(id))
export const createBase = (body: Schema['BaseWrite']) => requestJSON<KnowledgeBase>(root, { method: 'POST', body })
export const editBase = (id: string, body: Schema['BaseWrite']) => requestJSON<void>(path(id), { method: 'PUT', body })
export const deleteBase = (base: KnowledgeBase) =>
  requestJSON<void>(path(base.id) + '?revision=' + base.revision, { method: 'DELETE' })

export const readDocument = (id: string, documentId: string) =>
  requestJSON<DocumentDetail>(path(id) + '/documents/' + encodeURIComponent(documentId))
export const saveDocument = (id: string, body: Schema['DocumentWrite']) =>
  requestJSON<Schema['BuildResult']>(path(id) + '/documents', { method: 'PUT', body })
export function removeDocument(base: KnowledgeBase, key: string) {
  const query = new URLSearchParams({ source_key: key, revision: String(base.revision) })
  return requestJSON<Schema['BuildResult']>(path(base.id) + '/documents?' + query, { method: 'DELETE' })
}

export const searchBase = (id: string, body: Schema['SearchQuery'], signal: AbortSignal) =>
  requestJSON<SearchResult>(path(id) + '/search', { method: 'POST', body, signal })
