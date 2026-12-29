import { diffLines } from 'diff'
import type { SkillDetail } from '@agent-studio/sdk/skills'

// 工具是集合，资料按路径比较。路径独立存储，避免和正文的字段名冲突。
export function compareSkills(before: SkillDetail, after: SkillDetail) {
  const list = (values: string[]) => [...values].sort().join('\n')
  const sections: [string, string | undefined, string | undefined][] = [
    ['描述', before.description, after.description],
    ['必需工具', list(before.required_tools), list(after.required_tools)],
    ['可选工具', list(before.optional_tools), list(after.optional_tools)],
    ['执行指令', before.instructions, after.instructions],
  ]
  const paths = new Set([...Object.keys(before.resources), ...Object.keys(after.resources)])
  for (const path of [...paths].sort()) sections.push([path, before.resources[path], after.resources[path]])
  return sections.filter(([, a, b]) => a !== b).map(([name, a, b]) => {
    // 大文件完全重写时限制比较开销，直接展示前后内容。
    const changes = diffLines(a ?? '', b ?? '', { maxEditLength: 500, timeout: 60 })
      ?? [{ removed: true, added: false, value: a }, { added: true, removed: false, value: b }]
    return {
      name, label: a === undefined ? '新增' : b === undefined ? '移除' : '修改',
      lines: changes.filter(c => c.added || c.removed)
        .map(c => ({ added: c.added, text: c.value?.replace(/\n$/, '') })),
    }
  })
}
