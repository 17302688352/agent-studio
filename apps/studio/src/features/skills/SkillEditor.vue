<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ArrowLeft, Check, FileText, Link2, Plus, Upload, X, SlidersHorizontal, ChevronDown } from '@lucide/vue'
import { ApiError } from '@agent-studio/sdk/agents'
import { previewResource } from '@agent-studio/sdk/skills'
import { Button as TButton } from 'tdesign-vue-next'
import { followSkillLink, markdown } from './skillMarkdown'
import Modal from '../../components/Modal.vue'
import SkillMark from './SkillMark.vue'
import { useSkillEditor } from './useSkillEditor'

const { name, content, required, optional, draft, fromVersion, dirty, loading, failed, busy, error,
  uploading, confirming, savedTime, load, submit } = useSkillEditor()
const picker = ref<HTMLInputElement>()
const toolsOpen = ref(false)
const file = ref('')
const preview = ref(false)
const adding = ref(false)
const path = ref('')
const pathError = ref('')
const remove = ref('')
const textarea = ref<HTMLTextAreaElement>()
const files = computed(() => Object.keys(content.value.resources))
const body = computed({
  get: () => file.value ? content.value.resources[file.value] ?? '' : content.value.instructions,
  set: text => {
    if (file.value) content.value.resources[file.value] = text
    else content.value.instructions = text
  },
})
const rendered = computed(() => markdown.render(body.value))
watch(loading, () => { file.value = ''; preview.value = false; toolsOpen.value = false })
const toolCount = computed(() => (required.value + ',' + optional.value).split(/[\s,，]+/).filter(Boolean).length)

// 先校验整批资料，全部通过才写入本地工作副本，不覆盖同名文件。
async function uploadFiles() {
  const batch = Array.from(picker.value?.files ?? [])
  if (picker.value) picker.value.value = ''
  if (!batch.length || uploading.value) return
  uploading.value = true
  error.value = ''
  try {
    if (batch.length + files.value.length > 50) throw Error('最多添加 50 份引用资料。')
    const keys = new Set(files.value.map(k => k.toLowerCase()))
    const pending: Record<string, string> = {}
    for (const item of batch) {
      const key = 'references/' + item.name
      if (keys.has(key.toLowerCase())) throw Error(item.name + ' 已存在，请更名后上传。')
      if (item.size > 256 * 1024) throw Error(item.name + ' 超过 256 KiB。')
      keys.add(key.toLowerCase())
      pending[key] = await previewResource(item)
    }
    Object.assign(content.value.resources, pending)
    file.value = Object.keys(pending)[0]!
    preview.value = false
  } catch (e) {
    error.value = e instanceof ApiError ? e.issue?.msg || e.message
      : e instanceof Error ? e.message : '未添加资料，请重试。'
  } finally { uploading.value = false }
}

function addFile() {
  const raw = path.value.trim().replace(/^references\//, '')
  const key = 'references/' + raw + (/\.md$/i.test(raw) ? '' : '.md')
  if (!raw || raw.toLowerCase() === '.md' || /[\\:*?"<>|()#%\[\]\s]/.test(raw) || raw.split('/').some(p => !p || p === '.' || p === '..')) {
    pathError.value = '使用相对文件名，例如 guide/checklist.md，不含空格或括号。'
    return
  }
  if (files.value.some(f => f.toLowerCase() === key.toLowerCase())) {
    pathError.value = '已存在同名资料。'
    return
  }
  content.value.resources[key] = ''
  file.value = key
  adding.value = preview.value = false
  nextTick(() => textarea.value?.focus())
}

function deleteFile() {
  delete content.value.resources[remove.value]
  if (file.value === remove.value) file.value = ''
  remove.value = ''
}

// 从资料面板插入引用时回到指令，已有链接不重复添加。
function reference(key: string) {
  const text = content.value.instructions
  if (!text.includes('](' + key + ')')) {
    content.value.instructions = text + (text ? '\n\n' : '') + '[' + key.slice(11, -3) + '](' + key + ')'
  }
  file.value = ''
  preview.value = false
  nextTick(() => {
    const el = textarea.value
    el?.focus()
    if (el) el.setSelectionRange(el.value.length, el.value.length)
  })
}

function follow(event: MouseEvent) {
  followSkillLink(event, files.value, key => {
    if (key) file.value = key
    else error.value = '引用资料不存在，请先添加对应文件。'
  })
}
</script>

<template>
  <main class="author">
    <header>
      <RouterLink class="return" :to="{ name: 'skills' }"><ArrowLeft />技能库</RouterLink>
      <span class="status push" role="status">
        <template v-if="uploading">正在检查资料…</template>
        <template v-else-if="busy">正在提交…</template>
        <template v-else-if="dirty">未保存</template>
        <template v-else-if="draft"><Check />已保存 {{ savedTime }}</template>
        <template v-else-if="fromVersion">基于 v{{ fromVersion }}</template>
      </span>
      <TButton theme="default" :disabled="uploading || busy || loading || failed || (!!draft && !dirty)" @click="submit()">保存草稿</TButton>
      <TButton :disabled="uploading || busy || loading || failed || !name.trim()" @click="confirming = true">发布版本</TButton>
    </header>
    <p v-if="error" class="problem-text warning" role="alert">{{ error }}<button aria-label="关闭提示" @click="error = ''"><X /></button></p>
    <div v-if="loading || failed" class="state">
      {{ failed ? '找不到此草稿或版本，请刷新技能库。' : '读取中…' }}
      <button v-if="failed" class="inline-link" @click="load">重新加载</button>
    </div>
    <fieldset v-else :disabled="busy || uploading">
      <aside>
        <div class="group">技能文件
          <button class="icon-button push" title="新建引用资料" aria-label="新建引用资料" :disabled="files.length >= 50" @click="adding = true; path = pathError = ''"><Plus /></button>
        </div>
        <nav aria-label="技能文件">
          <button class="main-file" :aria-pressed="!file" @click="file = ''"><FileText />SKILL.md <small>主文件</small></button>
          <div class="folder">引用资料 <small>{{ files.length }}</small></div>
          <div v-for="key in files" :key="key" class="asset" :class="{ active: key === file }">
            <button class="filename" :aria-pressed="key === file" :title="key" @click="file = key"><FileText /><span>{{ key.slice(11) }}</span></button>
          </div>
          <input ref="picker" type="file" accept=".md" multiple hidden aria-label="选择资料文件" @change="uploadFiles" />
          <button class="upload" :disabled="files.length >= 50" @click="picker?.click()"><Upload />上传资料</button>
        </nav>
        <p v-if="!files.length">可添加模板或清单，供模型按需读取。</p>
        <button class="config" :aria-expanded="toolsOpen" @click="toolsOpen = !toolsOpen"><SlidersHorizontal />工具依赖
          <small>{{ toolCount || '可选' }}</small><ChevronDown class="push" /></button>
        <section v-if="toolsOpen" class="tools-config">
          <p>填写工具名，多个用逗号分隔。智能体需另外授权。</p>
          <label>必需工具<input v-model="required" placeholder="如 list_branches" spellcheck="false" /></label>
          <label>可选工具<input v-model="optional" placeholder="如 list_commits" spellcheck="false" /></label>
        </section>
      </aside>
      <section class="writing">
        <div class="identity">
          <SkillMark :name="name || 'new-skill'" />
          <input v-model="name" aria-label="技能名称" :readonly="!!draft || !!fromVersion" maxlength="64"
            spellcheck="false" placeholder="技能名称" />
          <label class="version">v<input v-model="content.version" aria-label="版本号" placeholder="1.0.0" maxlength="32" /></label>
        </div>
        <p v-if="!draft && !fromVersion" class="hint">使用小写英文、数字和短横线，例如 gitlab-brief。首次保存后名称固定。</p>
        <textarea v-if="!file" v-model="content.description" rows="2" class="description" maxlength="1024" aria-label="技能描述"
          placeholder="描述这个技能的用途和触发时机，帮助模型判断何时使用。" />
        <div v-else class="file-actions">
          <button @click="reference(file)"><Link2 />{{ content.instructions.includes('](' + file + ')') ? '查看指令中的引用' : '插入到执行指令' }}</button>
          <button @click="remove = file">移除资料</button>
        </div>
        <div class="bar">
          <strong :title="file || 'SKILL.md'">{{ file || 'SKILL.md' }}</strong>
          <small v-if="!file">执行指令</small>
          <div class="switch push">
            <button :aria-pressed="!preview" @click="preview = false">编辑</button>
            <button :aria-pressed="preview" @click="preview = true">预览</button>
          </div>
        </div>
        <article v-if="preview && body" :key="file" class="reader" @click="follow" v-html="rendered"></article>
        <p v-else-if="preview" class="empty">还没有可预览的内容</p>
        <textarea v-else :key="'edit' + file" ref="textarea" v-model="body" class="paper" spellcheck="false"
          :maxlength="file ? 100000 : 200000" :aria-label="file ? '资料正文' : '执行指令'"
          :placeholder="file ? '在这里编写引用资料…' : '写下工作步骤、工具使用规则和预期输出…'" />
        <div class="foot"><span>Markdown</span><span>{{ body.length }} 字符</span></div>
      </section>
    </fieldset>
    <Modal v-if="adding" title="添加引用资料" @close="adding = false">
      <form @submit.prevent="addFile">
        <label>文件名<input v-model="path" autofocus placeholder="checklist.md" maxlength="180" /></label>
        <p class="note">资料保存在 references/ 下，写好后点「插入到执行指令」。</p>
        <p v-if="pathError" class="problem-text" role="alert">{{ pathError }}</p>
        <footer><TButton theme="default" @click="adding = false">取消</TButton><TButton type="submit">添加</TButton></footer>
      </form>
    </Modal>
    <Modal v-if="remove" title="移除引用资料？" @close="remove = ''">
      <p class="note">{{ remove }} 将从草稿移除。请同步修改正文中用到它的链接。</p>
      <footer><TButton theme="default" @click="remove = ''">取消</TButton><TButton theme="danger" @click="deleteFile">移除</TButton></footer>
    </Modal>
    <Modal v-if="confirming" title="发布技能版本？" @close="confirming = false">
      <strong class="target">{{ name }} · v{{ content.version }}</strong>
      <p class="note">{{ dirty || !draft ? '将先保存当前编辑。' : '' }}发布后内容固定，已有智能体仍使用原版本。</p>
      <footer><TButton theme="default" @click="confirming = false">取消</TButton><TButton @click="submit(true)">确认发布</TButton></footer>
    </Modal>
  </main>
</template>

<style scoped src="./library.css"></style>
<style scoped src="./author.css"></style>
