<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ChevronRight, Database, Plus, RefreshCw } from '@lucide/vue'
import { Button as TButton } from 'tdesign-vue-next'
import { listBases, type KnowledgeBase } from '@agent-studio/sdk/knowledge'
import BaseForm from './BaseForm.vue'
import { failure } from './common'

const bases = ref<KnowledgeBase[]>([])
const loading = ref(false)
const error = ref('')
const creating = ref(false)

async function load() {
  loading.value = true
  error.value = ''
  try { bases.value = await listBases() }
  catch (e) { error.value = failure(e) }
  finally { loading.value = false }
}
onMounted(load)
</script>

<template>
  <main class="page">
    <header class="page-title">
      <h1>知识库</h1><span v-if="bases.length" class="badge">{{ bases.length }}</span>
      <button class="push icon-button" aria-label="刷新知识库" :disabled="loading" @click="load"><RefreshCw /></button>
      <TButton @click="creating = true"><Plus />新建知识库</TButton>
    </header>
    <div v-if="error" role="alert" class="state">{{ error }}<button class="inline-link" @click="load">重新加载</button></div>
    <div v-else-if="!bases.length" class="state"><Database />{{ loading ? '正在加载…' : '新建知识库，导入第一份 Markdown' }}</div>
    <section v-else>
      <div class="line caption"><span>名称</span><span>文档</span><span>片段</span><span>索引</span></div>
      <RouterLink v-for="b in bases" :key="b.id" class="line item" :to="{ name: 'knowledge-base', params: { id: b.id } }">
        <span class="file"><span class="resource-icon"><Database /></span>
          <span class="label"><strong>{{ b.name }}</strong><small v-if="b.description">{{ b.description }}</small></span>
        </span>
        <span>{{ b.documents }}<small class="mobile"> 份</small></span><span>{{ b.chunks }}</span>
        <span class="status"><i :class="{ live: b.chunks }" />{{ b.chunks ? '就绪 · r' + b.revision : '待导入' }}</span>
        <ChevronRight />
      </RouterLink>
    </section>
    <BaseForm v-if="creating" @close="creating = false" />
  </main>
</template>

<style scoped src="./knowledge.css"></style>
<style scoped>
.line { grid-template-columns: 1fr 12% 12% 16% 18px }
.status { display: flex; align-items: center; gap: 8px }
i { background: #bbb; width: 6px; height: 6px; border-radius: 50% }
i.live { background: #239367 }
.mobile { display: none }
@media (max-width: 700px) {
  .line { grid-template-columns: 1fr auto 16px }
  .line > :nth-child(3), .status, .caption > :nth-child(4) { display: none }
  .mobile { display: inline }
}
</style>
