import { Blocks, BookOpen, Database, Plug, SquareTerminal } from '@lucide/vue'

// 顶层入口按用户任务分组。详情页通过 route.meta.section 归属已有入口。
export const navigation = [
  {
    title: '工作区',
    items: [
      { name: 'agents', title: '智能体', icon: Blocks },
      { name: 'debug', title: '模型调试', icon: SquareTerminal },
    ],
  },
  {
    title: '能力库',
    items: [
      { name: 'skills', title: '技能', icon: BookOpen },
      { name: 'mcp', title: 'MCP 服务', icon: Plug },
      { name: 'knowledge', title: '知识库', icon: Database },
    ],
  },
]
