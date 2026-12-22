<script setup lang="ts">
import { computed, ref } from 'vue'
import { Button as TButton, Input as TInput, Textarea as TTextarea } from 'tdesign-vue-next'
import { ApiError, createAgent, updateAgent, type Agent } from '@agent-studio/sdk/agents'

const props = defineProps<{ agent?: Agent; initial?: { name: string; description: string } }>()
const emit = defineEmits<{ saved: [agent: Agent]; cancel: []; busy: [value: boolean] }>()
const name = ref(props.agent?.name ?? props.initial?.name ?? '')
const description = ref(props.agent?.description ?? props.initial?.description ?? '')
const saving = ref(false)
const error = ref('')
const touched = ref(false)
const nameLength = computed(() => [...name.value.trim()].length)
const dirty = computed(() => name.value.trim() !== (props.agent?.name ?? '') ||
  description.value.trim() !== (props.agent?.description ?? ''))
const valid = computed(() => nameLength.value > 0 && nameLength.value <= 100)

async function submit() {
  if (saving.value || !valid.value || !dirty.value) return
  saving.value = true
  emit('busy', true)
  error.value = ''
  const body = { name: name.value.trim(), description: description.value.trim() || null }
  try {
    const result = props.agent
      ? await updateAgent(props.agent.id, { ...body, revision: props.agent.revision })
      : await createAgent(body)
    emit('saved', result)
  } catch (cause) {
    const status = cause instanceof ApiError && cause.status
    if (status === 409) error.value = '此 Agent 已在其他位置修改。请复制你的改动，刷新后再编辑。'
    else if (status === 404) error.value = '此 Agent 已归档或不存在。'
    else error.value = '保存失败，请检查网络或 API 服务后重试。'
  } finally {
    saving.value = false
    emit('busy', false)
  }
}
</script>

<template>
  <form @submit.prevent="submit">
    <div class="field">
      <label class="field-label">名称</label>
      <TInput
        v-model="name"
        :autofocus="!agent"
        placeholder="为 Agent 命名"
        :disabled="saving"
        :status="!valid && touched ? 'error' : 'default'"
        @blur="touched = true"
      />
      <p v-if="nameLength > 100 || (touched && !nameLength)" role="alert" class="problem-text">
        {{ nameLength > 100 ? '名称不能超过 100 个字符' : '请输入 Agent 名称' }}
      </p>
    </div>
    <div class="field">
      <label class="field-label">描述 <small>选填</small></label>
      <TTextarea
        v-model="description"
        :disabled="saving"
        :autosize="{ minRows: 3, maxRows: 6 }"
        placeholder="简要描述它能做什么"
      />
    </div>
    <p v-if="error" role="alert" class="problem-text">{{ error }}</p>
    <footer>
      <TButton theme="default" type="button" :disabled="saving" @click="emit('cancel')">取消</TButton>
      <TButton type="submit" theme="primary" :loading="saving" :disabled="!valid || !dirty || saving">{{ agent ? '保存更改' : '创建' }}</TButton>
    </footer>
  </form>
</template>

<style scoped>
.field { display: grid; gap: 8px }
.field + .field { margin-top: 18px }
.field-label { font-weight: 500 }
small { font-weight: 400; margin-left: 4px; color: var(--muted) }
:deep(.t-input),
:deep(.t-textarea__inner) {
  border-radius: 10px;
  border-color: transparent;
  background: var(--canvas);
  padding-inline: 13px;
}
:deep(.t-input) { height: 43px }
:deep(.t-textarea__inner) { padding-block: 12px }
:deep(.t-input:focus-within),
:deep(.t-textarea__inner:focus) {
  background: white;
  border-color: #969799;
  box-shadow: none;
}
:deep(.t-input__inner:focus-visible),
:deep(.t-textarea__inner:focus-visible) {
  outline: none;
}
p { margin-top: 2px }
footer { display: flex; justify-content: flex-end; gap: 10px; margin-top: 24px }
</style>
