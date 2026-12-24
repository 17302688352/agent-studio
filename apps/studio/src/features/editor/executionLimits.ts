import type { Draft } from '@agent-studio/sdk/agents'

export type Limits = NonNullable<Draft['limits']>
export type LimitKey = keyof Limits

export const defaults: Readonly<Limits> = {
  max_iterations: 5,
  context_rounds: 6,
  agent_timeout_seconds: 60,
  tool_timeout_seconds: 10,
  tool_concurrency: 2,
  tool_retries: 1,
}

export const limitFields = [
  { key: 'max_iterations', label: '最大决策次数', unit: '次', hint: '每次请求模型计一次，工具重试不计入' },
  { key: 'context_rounds', label: '上下文轮数', unit: '轮', hint: '含当前提问，仅带入已完成的历史问答' },
  { key: 'agent_timeout_seconds', label: 'Agent 总时限', unit: '秒', hint: '包含排队、模型请求、工具执行和退避' },
  { key: 'tool_timeout_seconds', label: '单次工具超时', unit: '秒', hint: '每次尝试单独计时，受本轮剩余时间限制' },
  { key: 'tool_concurrency', label: '工具并发数', unit: '个', hint: '同一轮中可同时执行的工具数量' },
  { key: 'tool_retries', label: '工具重试次数', unit: '次', hint: '仅重试只读工具的临时故障，填 0 关闭' },
] as const satisfies readonly { key: LimitKey; label: string; unit: string; hint: string }[]

export const groups = [
  { name: '模型与对话', fields: limitFields.slice(0, 3) },
  { name: '工具调用', fields: limitFields.slice(3) },
]

export function limitError(key: LimitKey, value: number) {
  if (key.endsWith('_seconds')) return Number.isFinite(value) && value > 0 ? '' : '请输入大于 0 的秒数'
  const min = key === 'tool_retries' ? 0 : 1
  return Number.isSafeInteger(value) && value >= min ? '' : '请输入不小于 ' + min + ' 的整数'
}

export function validLimits(limits: Limits) {
  return limitFields.every(({ key }) => !limitError(key, limits[key]))
}

// 保留本地明确修改的字段，让其他字段跟随最新修订。
export function mergeLimits(base: Limits, local: Limits, latest: Limits) {
  const result = { ...latest }
  for (const { key } of limitFields) {
    if (local[key] !== base[key]) result[key] = local[key]
  }
  return result
}
