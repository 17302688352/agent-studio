<script setup lang="ts">
import { ref } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { Button as TButton } from 'tdesign-vue-next'
import { createBase, editBase, deleteBase, type KnowledgeBase } from '@agent-studio/sdk/knowledge'
import Modal from '../../components/Modal.vue'
import { failure } from './common'

const props = defineProps<{ base?: KnowledgeBase }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const router = useRouter()
const name = ref(props.base?.name || '')
const description = ref(props.base?.description || '')
const removing = ref(false)
const busy = ref(false)
const error = ref('')
onBeforeRouteLeave(() => !busy.value)

async function submit() {
  if (busy.value) return
  const body = { name: name.value.trim(), description: description.value.trim() }
  busy.value = true
  error.value = ''
  try {
    if (!props.base) {
      const base = await createBase(body)
      busy.value = false
      emit('close')
      await router.push({ name: 'knowledge-base', params: { id: base.id } })
    } else if (removing.value) {
      await deleteBase(props.base)
      busy.value = false
      await router.replace({ name: 'knowledge' })
    } else {
      await editBase(props.base.id, body)
      emit('saved')
    }
  } catch (e) { error.value = failure(e) }
  finally { busy.value = false }
}
</script>

<template>
  <Modal :title="removing ? '删除知识库？' : base ? '知识库设置' : '新建知识库'" :busy="busy" @close="emit('close')">
    <form @submit.prevent="submit">
      <p v-if="removing" class="warning">「{{ base?.name }}」及其中的 {{ base?.documents }} 份文档将不再可用。历史快照仍保留。</p>
      <template v-else>
        <label>名称<input v-model="name" autofocus required maxlength="120" placeholder="例如，产品帮助中心" /></label>
        <label>描述<textarea v-model="description" maxlength="2000" rows="3" placeholder="收录哪些内容（选填）" /></label>
      </template>
      <p v-if="error" role="alert" class="problem-text">{{ error }}</p>
      <footer>
        <button v-if="base && !removing" type="button" class="danger" :disabled="busy" @click="removing = true">删除知识库</button>
        <TButton class="push" theme="default" :disabled="busy" @click="emit('close')">取消</TButton>
        <TButton type="submit" :theme="removing ? 'danger' : 'primary'" :loading="busy" :disabled="!removing && !name.trim()">
          {{ removing ? '确认删除' : base ? '保存' : '创建' }}
        </TButton>
      </footer>
    </form>
  </Modal>
</template>

<style scoped src="./knowledge.css"></style>
