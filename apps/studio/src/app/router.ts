import { createRouter, createWebHistory } from 'vue-router'
import AgentList from '../features/agents/AgentList.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/agents' },
    { path: '/agents', name: 'agents', component: AgentList, meta: { title: '智能体' } },
    {
      path: '/agents/:id', name: 'agent', props: true,
      component: () => import('../features/editor/AgentEditor.vue'),
      meta: { title: '智能体编辑器', section: 'agents', focus: true },
    },
    { path: '/debug', name: 'debug', component: () => import('../ModelDebug.vue'), meta: { title: '模型调试' } },
    { path: '/skills', name: 'skills', component: () => import('../features/skills/SkillLibrary.vue'), meta: { title: '技能' } },
    {
      path: '/skills/edit', name: 'skill-editor',
      component: () => import('../features/skills/SkillEditor.vue'),
      meta: { title: '技能编辑器', section: 'skills', focus: true },
    },
    { path: '/mcp', name: 'mcp', component: () => import('../features/mcp/McpLibrary.vue'), meta: { title: 'MCP 服务' } },
    { path: '/knowledge', name: 'knowledge', component: () => import('../features/knowledge/Library.vue'), meta: { title: '知识库' } },
    {
      path: '/knowledge/:id', name: 'knowledge-base', props: true,
      component: () => import('../features/knowledge/Workspace.vue'),
      meta: { title: '知识库详情', section: 'knowledge' },
    },
    { path: '/:pathMatch(.*)*', redirect: '/agents' },
  ],
})

router.afterEach(to => { document.title = to.meta.title + ' · Agent Studio' })
