import type { components } from './openapi'

type ValidationIssue = Pick<components['schemas']['ValidationError'], 'loc' | 'msg'>

export class ApiError extends Error {
  constructor(readonly status: number, message: string, readonly issue?: ValidationIssue) {
    super(message)
  }
}

export async function requestJSON<T>(url: string, options: {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT'
  body?: object
  signal?: AbortSignal
} = {}): Promise<T> {
  const response = await fetch(url, {
    method: options.method,
    signal: options.signal,
    headers: options.body ? { 'Content-Type': 'application/json' } : undefined,
    body: JSON.stringify(options.body),
  })
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    const detail = typeof error?.detail === 'string' ? error.detail : ''
    // FastAPI 的字段校验错误是数组，只传递位置和提示，不保留原始输入。
    const first = response.status === 422 && Array.isArray(error?.detail) ? error.detail[0] : null
    const issue = Array.isArray(first?.loc) && typeof first.msg === 'string'
      ? { loc: first.loc, msg: first.msg }
      : undefined
    throw new ApiError(response.status, detail || response.statusText, issue)
  }
  return response.json()
}
