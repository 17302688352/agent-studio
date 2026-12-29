import type { components } from './openapi'

type ValidationIssue = Pick<components['schemas']['ValidationError'], 'loc' | 'msg'>

export class ApiError extends Error {
  constructor(readonly status: number, message: string, readonly issue?: ValidationIssue,
    readonly problem?: components['schemas']['Problem']) {
    super(message)
  }
}

export async function requestJSON<T>(url: string, options: {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  body?: object | Blob
  signal?: AbortSignal
} = {}): Promise<T> {
  const file = options.body instanceof Blob ? options.body : undefined
  const response = await fetch(url, {
    method: options.method,
    signal: options.signal,
    headers: options.body ? { 'Content-Type': file ? 'application/octet-stream' : 'application/json' } : undefined,
    body: file ?? JSON.stringify(options.body),
  })
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    const detail = typeof error?.detail === 'string' ? error.detail : ''
    // FastAPI 的字段校验错误是数组，只传递位置和提示，不保留原始输入。
    const first = response.status === 422 && Array.isArray(error?.detail) ? error.detail[0] : null
    const issue = Array.isArray(first?.loc) && typeof first.msg === 'string'
      ? { loc: first.loc, msg: first.msg }
      : undefined
    const problem = typeof error?.detail?.code === 'string' && typeof error.detail.message === 'string'
      ? error.detail as components['schemas']['Problem'] : undefined
    throw new ApiError(response.status, problem?.message || detail || response.statusText, issue, problem)
  }
  if (response.status === 204) return undefined as T
  return response.json()
}
