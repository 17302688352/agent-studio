import { ApiError } from '@agent-studio/sdk/knowledge'

export function failure(error: unknown) {
  if (error instanceof ApiError) {
    if (error.issue) return '请检查输入内容及长度'
    if (error.status < 500 || error.problem) return error.message
  }
  return '请求失败，请检查服务后重试'
}

export function location(lines: number[][]) {
  return lines.map(([a, b]) => a === b ? a : a + '–' + b).join('、')
}
