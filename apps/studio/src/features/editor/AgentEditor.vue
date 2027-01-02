<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute } from 'vue-router'
import { Button as TButton } from 'tdesign-vue-next'
import {
  ArrowLeft, Check, ChevronDown, CircleAlert, CloudCheck, Copy, Maximize2, Minimize2,
  Orbit, Pencil, RotateCcw, SlidersHorizontal,
} from '@lucide/vue'
import type { Agent } from '@agent-studio/sdk/agents'
import type { Skill } from '@agent-studio/sdk/skills'
import KnowledgeBindings from '../knowledge/KnowledgeBindings.vue'
import SkillBindings from '../skills/SkillBindings.vue'
import McpBindings from '../mcp/McpBindings.vue'
import { useSkills } from '../skills/useSkills'
import Modal from '../../components/Modal.vue'
import AgentIcon from '../agents/AgentIcon.vue'
import AgentForm from '../agents/AgentForm.vue'
import DraftPreview from './DraftPreview.vue'
import ExecutionSettings from './ExecutionSettings.vue'
import { limitFields, defaults as limitDefaults } from './executionLimits'
import { useAgentDraft } from './useAgentDraft'
import { useCopy } from './useCopy'
import './editor.css'

const props = defineProps<{ id: string }>()
const route = useRoute()
const knowledge = ref<InstanceType<typeof KnowledgeBindings>>()
const back = computed(() => ({ name: 'agents', query: route.query }))
const {
  saved, draft, model, payload, dirty, canSave, validTokens, load, loadError, loading,
  save, saveError, saving, reset, remote, merged, resolveConflict, syncDraft,
} = useAgentDraft(props.id)
const { copy, feedback } = useCopy()
const { items: skills, byId, loading: fetchingSkills, failed: skillsFailed, load: refreshSkills } = useSkills()
const available = ref<Skill[]>([])
const focused = ref(false)
const text = ref<HTMLTextAreaElement>()
const showPreview = ref(false)
const expanded = ref(false)
const editingInfo = ref(false)
const updating = ref(false)
const confirmingReset = ref(false)
const leaving = ref(false)
const shortcut = navigator.platform.includes('Mac') ? '⌘ S' : 'Ctrl + S'
const count = computed(() => Array.from(draft.value.system_prompt).length)
const status = computed(() => {
  if (saving.value) return '保存中…'
  if (dirty.value) return '未保存'
  return saved.value?.draft ? '已保存' : '未配置'
})

function infoSaved(agent: Agent) {
  if (saved.value) saved.value.agent = agent
  editingInfo.value = false
}

function toggleFocus() {
  showPreview.value = false
  focused.value = !focused.value
  text.value?.focus()
}

function onKey(event: KeyboardEvent) {
  if (event.isComposing) return
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
    event.preventDefault()
    if (!document.querySelector('dialog[open]')) void save()
  }
  if (event.key === 'Escape' && focused.value && !document.querySelector('dialog[open]')) toggleFocus()
}

function guardUnload(event: BeforeUnloadEvent) {
  if (dirty.value || saving.value || updating.value) {
    event.preventDefault()
    event.returnValue = true
  }
}

let finishNavigation: ((allow: boolean) => void) | undefined
function guardNavigation() {
  if (saving.value || updating.value || leaving.value) return false
  if (!dirty.value) return true
  leaving.value = true
  return new Promise<boolean>(resolve => { finishNavigation = resolve })
}

function leave(allow: boolean) {
  leaving.value = false
  finishNavigation?.(allow)
  finishNavigation = undefined
}

async function saveAndLeave() {
  leave(await save())
}

onBeforeRouteLeave(guardNavigation)
onBeforeRouteUpdate((to, from) => to.params.id === from.params.id || guardNavigation())
onMounted(() => {
  window.addEventListener('keydown', onKey)
  window.addEventListener('beforeunload', guardUnload)
})
onUnmounted(() => {
  window.removeEventListener('keydown', onKey)
  window.removeEventListener('beforeunload', guardUnload)
})
</script>

<template>
  <main v-if="loading || loadError" class="state" role="status">
    <template v-if="loadError">
      <CircleAlert />{{ loadError }}
      <button class="inline-link" @click="load">重试</button>
      <RouterLink class="inline-link" :to="back">返回智能体</RouterLink>
    </template>
    <template v-else>正在读取草稿…</template>
  </main>
  <main v-else-if="saved" class="editor" :class="{ focused, 'previewing': showPreview }">
    <header class="editor-bar">
      <RouterLink :to="back" class="icon-button back" aria-label="返回智能体" title="返回智能体"><ArrowLeft /></RouterLink>
      <AgentIcon />
      <h1 :aria-label="saved.agent.name">
        <button class="identity" title="编辑基本信息" aria-label="编辑基本信息" :disabled="saving" @click="editingInfo = true">
          <span>{{ saved.agent.name }}</span><Pencil />
        </button>
      </h1>
      <div class="save-state push" role="status" :class="{ dirty }">
        <CloudCheck v-if="!dirty && saved.draft" /><i v-if="dirty"></i>
        {{ status }}<span>r{{ saved.agent.revision }}</span>
      </div>
      <button v-if="dirty" class="icon-button reset" :disabled="saving" title="放弃本次修改" aria-label="放弃本次修改" @click="confirmingReset = true">
        <RotateCcw />
      </button>
      <TButton theme="primary" :title="'保存草稿 (' + shortcut + ')'" :disabled="!canSave" :loading="saving" @click="save">
        保存草稿
      </TButton>
    </header>

    <nav v-if="!focused" class="editor-tabs" aria-label="编辑器视图">
      <button :aria-pressed="!showPreview" @click="showPreview = false">配置</button>
      <button :aria-pressed="showPreview" @click="showPreview = true">调试</button>
    </nav>
    <p v-if="saveError" class="save-error" role="alert"><CircleAlert />{{ saveError }}</p>

    <div class="editor-body">
      <section class="settings" aria-label="草稿配置">
        <div v-show="!focused" class="model-field">
          <label for="draft-model">对话模型</label>
          <div class="model-picker">
            <Orbit />
            <select id="draft-model" v-model="draft.model_key" :disabled="saving">
              <option v-if="!model" :value="draft.model_key" disabled>{{ draft.model_key || '暂无可用模型' }}</option>
              <option v-for="item in saved.models" :key="item.key" :value="item.key">{{ item.name }}</option>
            </select>
            <ChevronDown />
          </div>
          <p v-if="!model" class="problem-text" role="alert">当前模型不可用，请检查模型配置或重新选择。</p>
        </div>

        <div class="prompt-field">
          <div class="prompt-bar">
            <label for="system-prompt">系统提示词</label>
            <button v-if="!draft.system_prompt && !saving" class="inline-link" @click="draft.system_prompt = '你是一名工作助手。先明确用户目标，缺少关键信息时先追问。根据已有资料给出简洁、可核实的答复。'; text?.focus()">填入示例</button>
            <span class="push" role="status">{{ feedback }}</span>
            <button class="icon-button" title="复制提示词" aria-label="复制提示词" :disabled="!draft.system_prompt" @click="copy(draft.system_prompt)">
              <Check v-if="feedback === '已复制'" /><Copy v-else />
            </button>
            <button class="icon-button" :title="focused ? '退出专注模式 (Esc)' : '专注编辑'" :aria-label="focused ? '退出专注模式' : '专注编辑'" @click="toggleFocus">
              <Minimize2 v-if="focused" /><Maximize2 v-else />
            </button>
          </div>
          <div class="writing-area">
            <textarea id="system-prompt" ref="text" v-model="draft.system_prompt" :readonly="saving" spellcheck="false"
              placeholder="描述智能体的角色、目标、回答方式和需要遵守的规则…"></textarea>
            <div class="prompt-meta">
              <span v-if="dirty && !draft.system_prompt.trim()" class="problem-text">请输入系统提示词</span>
              <span v-else>{{ shortcut }} 保存</span>
              <span class="push">{{ count }} 字符</span>
            </div>
          </div>
        </div>

        <McpBindings v-show="!focused" v-model="draft.mcp_tools" :agent="id" :disabled="saving" @refresh="refreshSkills" />
        <SkillBindings v-show="!focused" v-model="draft.skills" :agent="id" :items="skills" v-model:tools="draft.mcp_tools"
          :loading="fetchingSkills" :failed="skillsFailed" :disabled="saving"
          @refresh="refreshSkills" @available="available = $event" />
        <KnowledgeBindings ref="knowledge" v-show="!focused" v-model="draft.knowledge_base_ids" :disabled="saving" />
        <div v-show="!focused" class="parameters">
          <button class="params-toggle" :aria-expanded="expanded" aria-controls="generation" @click="expanded = !expanded">
            <SlidersHorizontal />生成参数
            <span class="push">{{ expanded ? '' : draft.max_tokens + ' tokens' }}</span><ChevronDown />
          </button>
          <div v-show="expanded" id="generation">
            <label for="output-tokens">最大输出 Token</label>
            <input v-model.number="draft.max_tokens" type="range" min="1" max="4096" step="1" aria-label="调节最大输出 Token" :disabled="saving" />
            <input id="output-tokens" v-model.number="draft.max_tokens" type="number" step="1" min="1" max="4096"
              :disabled="saving" :aria-invalid="!validTokens" />
          </div>
          <p v-if="!validTokens" class="problem-text" role="alert">请输入 1 到 4096 之间的整数</p>
        </div>
        <ExecutionSettings v-show="!focused" v-model="draft.limits" :disabled="saving" />
      </section>
      <DraftPreview
        :agent="saved.agent" :config="payload.draft" :model-name="model?.name" :skills="available"
        :ready="!!saved.draft && !!model" :dirty="dirty" :saving="saving"
        :can-save="canSave" :save="save" :sync-draft="syncDraft"
        @configure="showPreview = false; text?.focus()"
      />
    </div>

    <Modal v-if="editingInfo" title="编辑基本信息" :busy="updating" @close="editingInfo = false">
      <AgentForm :agent="saved.agent" @saved="infoSaved" @cancel="editingInfo = false" @busy="updating = $event" />
    </Modal>
    <Modal v-if="confirmingReset" title="放弃本次修改？" @close="confirmingReset = false">
      <p>将恢复到打开或上次保存时的配置。</p>
      <footer class="editor-actions">
        <TButton theme="default" @click="confirmingReset = false">取消</TButton>
        <TButton theme="danger" @click="reset(); confirmingReset = false">放弃修改</TButton>
      </footer>
    </Modal>
    <Modal v-if="leaving" title="草稿尚未保存" :busy="saving" @close="leave(false)">
      <p>离开后，未保存的配置将丢失。</p>
      <footer class="editor-actions">
        <button class="discard" :disabled="saving" @click="leave(true)">放弃修改</button>
        <TButton theme="default" :disabled="saving" @click="leave(false)">继续编辑</TButton>
        <TButton :loading="saving" :disabled="!canSave" @click="saveAndLeave">保存并离开</TButton>
      </footer>
    </Modal>
    <Modal v-if="remote" wide title="草稿有了新版本" @close="remote = undefined">
      <p>继续编辑会保留你的修改。双方都改过的同一 MCP 授权采用最新版本，请复核后再保存。</p>
      <div class="comparison">
        <section v-for="item in [{ title: '最新版本 r' + remote.agent.revision, value: remote.draft }, { title: '继续编辑后的内容', value: merged }]" :key="item.title">
          <h3>{{ item.title }}</h3>
          <template v-if="item.value">
            <small>{{ item.value.model_key }} · {{ item.value.max_tokens }} tokens</small>
            <div v-for="skill in item.value.skills" :key="skill.version_id">
              <small>{{ byId.get(skill.version_id)?.name || skill.version_id.slice(0, 8) }}
                {{ byId.get(skill.version_id)?.version }} · {{ skill.preload ? '预加载' : '按需' }}</small>
            </div>
            <div v-if="!item.value.skills?.length"><small>未绑定技能</small></div>
            <div v-for="t in item.value.mcp_tools" :key="t.server_id + '/' + t.tool_name">
              <small>MCP · {{ t.tool_name }} · {{ t.server_id.slice(0, 8) }} / {{ t.definition_id.slice(0, 8) }} {{ t.skill_alias || '' }}</small>
            </div>
            <div v-if="!item.value.mcp_tools?.length"><small>未授权 MCP 工具</small></div>
            <div v-for="base in item.value.knowledge_base_ids" :key="base">
              <small>知识库</small>{{ knowledge?.label(base) ?? base }}
            </div>
            <div v-if="!item.value.knowledge_base_ids?.length"><small>未授权知识库</small></div>
            <dl class="limits-comparison">
              <div v-for="{ key, label, unit } in limitFields" :key="key"
                :class="{ differs: merged?.limits[key] !== (remote.draft?.limits?.[key] ?? limitDefaults[key]) }">
                <dt>{{ label }}</dt>
                <dd>{{ item.value.limits?.[key] ?? limitDefaults[key] }} {{ unit }}</dd>
              </div>
            </dl>
            <p>{{ item.value.system_prompt }}</p>
          </template>
          <p v-else>暂无草稿</p>
        </section>
      </div>
      <footer class="editor-actions">
        <TButton theme="default" @click="resolveConflict(false)">放弃本地修改</TButton>
        <TButton theme="primary" @click="resolveConflict(true)">保留修改并继续编辑</TButton>
      </footer>
    </Modal>
  </main>
</template>
