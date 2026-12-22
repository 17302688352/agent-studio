export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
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
    throw new ApiError(response.status, detail || response.statusText)
  }
  return response.json()
}
