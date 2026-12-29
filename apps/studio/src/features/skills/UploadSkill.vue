<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { Button as TButton } from 'tdesign-vue-next'
import { ArrowRight, CloudUpload, FileText, FolderOpen, FileArchive } from '@lucide/vue'
import { ApiError } from '@agent-studio/sdk/agents'
import { createSkillDraft, previewSkill, type SkillPreview, type SkillDraftSummary, type Skill } from '@agent-studio/sdk/skills'
import Modal from '../../components/Modal.vue'
import { followSkillLink, markdown } from './skillMarkdown'
import SkillMark from './SkillMark.vue'

const props = defineProps<{ drafts: SkillDraftSummary[]; versions: Skill[] }>()
const emit = defineEmits<{ close: []; legacy: []; edit: [draft: SkillDraftSummary] }>()
const picker = ref<HTMLInputElement>()
const selected = ref('')
const preview = ref<SkillPreview>()
const name = ref('')
const file = ref('')
const error = ref('')
const busy = ref(false)
const reading = ref(false)
const hovering = ref(false)
const active = computed(() => props.drafts.find(d => d.name === name.value.trim()))
const published = computed(() => props.versions.filter(s => s.name === name.value.trim()))
const duplicate = computed(() => published.value.some(s => s.version === preview.value?.content.version))
const resources = computed(() => Object.keys(preview.value?.content.resources ?? {}))
const body = computed(() => file.value ? preview.value?.content.resources[file.value] : preview.value?.content.instructions)
const controller = new AbortController()
onBeforeUnmount(() => controller.abort())

function message(e: unknown) {
  return e instanceof ApiError && e.status < 500 ? e.issue?.msg || e.message : '暂时无法处理文件，请检查连接后重试。'
}

// 预览只发送一次文件。切换文档使用已校验的文本，不重新下载外部内容。
async function choose(files: FileList | null | undefined) {
  hovering.value = false
  if (busy.value || reading.value || !files?.length) return
  const source = files[0]!
  if (files.length !== 1) { error.value = '一次选择一个技能包即可。'; return }
  if (source.size > 2 * 1024 * 1024) { error.value = '文件超过 2 MiB，请精简后重试。'; return }
  error.value = file.value = ''
  selected.value = source.name
  reading.value = true
  try {
    preview.value = await previewSkill(source, controller.signal)
    name.value = preview.value.name
  } catch (e) { error.value = message(e) }
  finally { reading.value = false }
}
function picked() {
  void choose(picker.value?.files)
  if (picker.value) picker.value.value = ''
}

async function confirm() {
  if (!preview.value || busy.value || active.value) return
  if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(name.value.trim())) {
    error.value = '使用小写英文、数字和短横线为草稿命名。'
    return
  }
  busy.value = true
  error.value = ''
  try {
    emit('edit', await createSkillDraft({ name: name.value.trim(), content: preview.value.content }))
  } catch (e) { error.value = message(e) }
  finally { busy.value = false }
}
</script>

<template>
  <Modal :title="preview ? '检查技能内容' : '导入技能'" :wide="!!preview" :busy="busy" @close="emit('close')">
    <input ref="picker" hidden type="file" accept=".md,.zip" aria-label="选择技能文件" @change="picked" />
    <template v-if="!preview">
      <button class="drop" :class="{ hovering }" :disabled="reading" @click="picker?.click()"
        @dragover.prevent="hovering = true" @dragleave="hovering = false" @drop.prevent="choose($event.dataTransfer?.files)">
        <CloudUpload />
        <strong>{{ reading ? '正在检查 ' + selected : '点击选择或拖入技能文件' }}</strong>
        <span>SKILL.md 或 ZIP 技能包 · 最大 2 MiB</span>
      </button>
      <p>含引用资料时，请将 SKILL.md 和 references 文件夹一起压缩。仅导入 Markdown 文本。</p>
      <details><summary>查看 SKILL.md 示例</summary>
        <pre>---
name: weekly-brief
description: 整理本周工作进展
metadata:
  version: "1.0.0"
---

按成果、风险和下周计划整理。</pre>
      </details>
    </template>
    <template v-else>
      <div class="lead">
        <SkillMark :name="preview.name" />
        <label>草稿名称<input v-model="name" maxlength="64" :disabled="busy" @input="error = ''" /></label>
        <span>v{{ preview.content.version }}</span>
      </div>
      <p>{{ preview.content.description }}</p>
      <p v-if="active" class="warn">已有同名草稿。请改名导入，或<button class="inline-link" @click="emit('edit', active)">打开已有草稿</button>。</p>
      <p v-else-if="published.length" class="warn">{{ duplicate ? '此版本已发布，发布新版前需更改版本号。' : '将为同名技能新建草稿。' }}已有版本保持不变。</p>
      <div class="split">
        <nav aria-label="包内文件">
          <span><FileArchive />{{ selected }}</span>
          <button :aria-pressed="!file" @click="file = ''"><FileText />SKILL.md</button>
          <button v-for="key in resources" :key="key" :aria-pressed="file === key" @click="file = key"><FileText />{{ key }}</button>
        </nav>
        <article :key="file" class="reader" @click="followSkillLink($event, resources, key => file = key)" v-html="markdown.render(body ?? '')"></article>
      </div>
      <p v-if="preview.content.required_tools.length">必需工具 · {{ preview.content.required_tools.join('、') }}</p>
      <p v-if="preview.content.optional_tools.length">可选工具 · {{ preview.content.optional_tools.join('、') }}</p>
      <p v-if="!preview.content.required_tools.length && !preview.content.optional_tools.length">未声明工具依赖</p>
      <p>仅创建草稿。请在发布前核对外部指令，工具仍需在智能体中单独授权。</p>
    </template>
    <p v-if="error" class="problem-text" role="alert">{{ error }}</p>
    <footer v-if="preview">
      <button class="inline-link" :disabled="busy" @click="preview = undefined; error = ''">重新选择</button>
      <TButton class="push" :loading="busy" :disabled="!!active || !name.trim()" @click="confirm">导入为草稿<ArrowRight /></TButton>
    </footer>
    <button v-else class="legacy" :disabled="reading" @click="emit('legacy')"><FolderOpen />从服务端目录导入版本</button>
  </Modal>
</template>

<style scoped src="./library.css"></style>
<style scoped>
.drop { width: 100%; padding: 34px 12px; border-radius: 14px; flex-direction: column; background: var(--canvas); gap: 6px }
.drop > * { pointer-events: none }
.drop:hover, .drop.hovering { background: #eef2fb }
.drop svg { color: #436abb; margin-bottom: 8px; width: 32px; height: 32px; stroke-width: 1.45 }
.drop span, .legacy, summary, .lead span { font-size: 13px; color: var(--secondary) }
.legacy { gap: 7px; margin-top: 20px }
summary { cursor: pointer; margin-top: 12px }
details pre { background: var(--canvas); padding: 12px; border-radius: 10px; white-space: pre-wrap }
p { margin-top: 10px; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere }
p:not(.problem-text) { color: var(--secondary) }
p.warn { color: #925b18 }
.lead { display: flex; align-items: center; gap: 14px }
label { flex: 1; min-width: 0; color: var(--muted); font-size: 12px }
label input { display: block; width: 100%; padding: 5px 0; font-size: 16px; font-weight: 600; border: 0; border-bottom: 1px solid var(--line); color: var(--ink) }
.split { display: grid; grid-template-columns: 31% minmax(0,1fr); margin-block: 18px; gap: 20px; height: clamp(185px,32vh,340px) }
nav { overflow-y: auto; font-size: 13px; padding: 3px }
nav button, nav span { width: 100%; display: flex; justify-content: flex-start; align-items: center; padding: 9px; gap: 7px; overflow-wrap: anywhere; text-align: left; border-radius: 9px }
nav span { color: var(--muted); font-size: 12px }
nav button:hover, nav button[aria-pressed=true] { background: var(--canvas) }
.reader { margin: 0; padding-top: 6px }
@media(max-width: 650px) {
  .split { display: flex; flex-direction: column; height: 38vh; gap: 6px }
  nav { display: flex; flex: none; overflow-x: auto }
  nav span { display: none }
  nav button { white-space: nowrap; width: auto }
}
</style>
