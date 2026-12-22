import { createRouter, createWebHistory } from 'vue-router'
import AgentList from '../features/agents/AgentList.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/agents' },
    { path: '/agents', name: 'agents', component: AgentList, meta: { title: '智能体' } },
    {
      path: '/agents/:id', name: 'agent', props: true,
      component: () => import('../features/agents/AgentDetails.vue'),
      meta: { title: '基本信息', section: 'agents' },
    },
    { path: '/debug', name: 'debug', component: () => import('../ModelDebug.vue'), meta: { title: '模型调试' } },
    { path: '/:pathMatch(.*)*', redirect: '/agents' },
  ],
})

router.afterEach(to => { document.title = to.meta.title + ' · Agent Studio' })
