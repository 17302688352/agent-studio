<script setup lang="ts">
import { ref } from 'vue'
import { Button as TButton } from 'tdesign-vue-next'
import { FolderOpen } from '@lucide/vue'
import { ApiError } from '@agent-studio/sdk/agents'
import { importSkill, type SkillDetail } from '@agent-studio/sdk/skills'
import Modal from '../../components/Modal.vue'

const emit = defineEmits<{ close: []; imported: [detail: SkillDetail] }>()
const name = ref('')
const required = ref('')
const optional = ref('')
const busy = ref(false)
const error = ref('')
function parse(value: string) {
  return value.trim().split(/[\s,，]+/).filter(Boolean)
}
async function submit() {
  if (busy.value) return
  const required_tools = parse(required.value)
  const optional_tools = parse(optional.value)
  const all = [...required_tools, ...optional_tools]
  if (new Set(all).size !== all.length) {
    error.value = '工具名称不能重复，请检查必需和可选两组工具。'
    return
  }
  busy.value = true
  error.value = ''
  try {
    emit('imported', await importSkill({ name: name.value.trim(), required_tools, optional_tools }))
  } catch (e) {
    error.value = e instanceof ApiError && e.status === 409 ? '同名版本已存在，请更新技能包版本后再导入。'
      : e instanceof ApiError && e.status === 422 ? '无法读取技能包，请检查目录、SKILL.md 和引用文件。'
      : '导入失败，请检查连接后重试。'
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <Modal title="导入技能" :busy="busy" @close="emit('close')">
    <form @submit.prevent="submit">
      <p>从服务端 <code>apps/api/skills/</code> 读取技能包。名称和版本由 SKILL.md 定义，已导入的版本不可覆盖。</p>
      <label>技能目录名
        <span><FolderOpen /><input v-model="name" required autofocus maxlength="64" pattern="[a-z0-9]+(-[a-z0-9]+)*"
          title="小写英文或数字，使用短横线分隔" placeholder="release-summary" :disabled="busy" /></span>
      </label>
      <label>必需工具<input v-model="required" placeholder="如 get_npm_latest" :disabled="busy" /></label>
      <label>可选工具<input v-model="optional" placeholder="如 get_github_release" :disabled="busy" /></label>
      <p>可留空，多个名称用逗号分隔。缺少必需工具的智能体无法绑定此版本。</p>
      <p v-if="error" role="alert" class="problem-text">{{ error }}</p>
      <footer><TButton theme="default" :disabled="busy" @click="emit('close')">取消</TButton>
        <TButton type="submit" :disabled="!name.trim()" :loading="busy">导入版本</TButton></footer>
    </form>
  </Modal>
</template>
<style scoped>
form { display: grid; gap: 16px }
label { display: grid; gap: 7px; font-weight: 550 }
input { width: 100%; border: 0; background: var(--canvas); border-radius: 10px; padding: 11px 12px; font-weight: 400 }
span { position: relative }
span .lucide { position: absolute; left: 12px; top: 13px; color: var(--muted) }
span input { padding-left: 38px }
p { color: var(--secondary); line-height: 1.7; font-size: 13px }
footer { display: flex; justify-content: end; gap: 9px }
</style>
