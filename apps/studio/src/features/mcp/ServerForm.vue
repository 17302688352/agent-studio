<script setup lang="ts">
import { computed, ref } from 'vue'
import { Button as TButton } from 'tdesign-vue-next'
import { Globe2, SquareTerminal } from '@lucide/vue'
import { createServer, editServer, type Server, type ServerConfig } from '@agent-studio/sdk/mcp'
import Modal from '../../components/Modal.vue'
import { conflicts, message } from './useMcp'

const props = defineProps<{ server?: Server; preset?: ServerConfig; references?: number }>()
const emit = defineEmits<{ saved: [server: Server]; close: []; reload: [] }>()
const seed = props.server ?? props.preset
const initial = { name: seed?.name ?? '', transport: seed?.transport ?? 'http',
  url: seed?.transport === 'http' ? seed.target : '', ref: seed?.credential_ref ?? '' }
const draft = ref({ ...initial })
const http = computed(() => draft.value.transport === 'http')
const busy = ref(false)
const problem = ref('')
const stale = ref(false)
const discarding = ref(false)
const confirmed = ref(false)
const dirty = computed(() => JSON.stringify(initial) !== JSON.stringify(draft.value))
const config = computed<ServerConfig>(() => ({
  name: draft.value.name.trim(), transport: draft.value.transport,
  target: http.value ? draft.value.url.trim() : 'dependencies',
  credential_ref: http.value && draft.value.ref.trim() ? draft.value.ref.trim() : null,
  enabled: props.server?.enabled ?? true,
}))
const replacing = computed(() => !!props.server && (props.server.target !== config.value.target
  || props.server.transport !== config.value.transport || props.server.credential_ref !== config.value.credential_ref))

function close() {
  if (dirty.value && !discarding.value) discarding.value = true
  else if (stale.value) emit('reload')
  else emit('close')
}

async function save() {
  if (busy.value || stale.value || discarding.value) return
  const data = config.value
  if (!data.name) { problem.value = '请输入服务名称。'; return }
  if (http.value && !/^(https:\/\/[^/?#@\s]+\/[^?#\s]*|http:\/\/127\.0\.0\.1:\d+\/mcp)$/.test(data.target)) {
    problem.value = '请填写完整 HTTPS 端点，不包含凭据、查询参数或片段。'; return
  }
  if (data.credential_ref && !/^[A-Z][A-Z0-9_]{0,63}$/.test(data.credential_ref)) {
    problem.value = '凭据引用须以大写字母开头，仅支持大写字母、数字和下划线。'; return
  }
  if (replacing.value && !confirmed.value) return
  problem.value = ''
  busy.value = true
  try {
    const saved = props.server
      ? await editServer(props.server.id, { ...data, revision: props.server.revision })
      : await createServer(data)
    emit('saved', saved)
  } catch (e) {
    stale.value = conflicts(e)
    problem.value = message(e)
  } finally { busy.value = false }
}
defineExpose({ dirty, busy })
</script>

<template>
  <Modal :title="server ? '编辑服务' : '添加 MCP 服务'" :busy="busy" @close="close">
    <form class="mcp-form" @submit.prevent="save">
      <fieldset :disabled="busy || discarding" @input="problem = ''; confirmed = false">
        <label>服务名称<input v-model="draft.name" required maxlength="100" placeholder="例如，团队文档" autofocus /></label>
        <div>连接方式</div>
        <div class="mode">
          <button type="button" :aria-pressed="http" @click="draft.transport = 'http'; confirmed = false; problem = ''"><Globe2 />远程服务 · HTTP</button>
          <button type="button" :aria-pressed="!http" @click="draft.transport = 'stdio'; confirmed = false; problem = ''"><SquareTerminal />本机工具 · stdio</button>
        </div>
        <template v-if="http">
          <label>服务地址<input v-model="draft.url" type="url" maxlength="2048" required placeholder="https://example.com/mcp" autocomplete="off" /></label>
          <details :open="!!initial.ref">
            <summary>服务需要登录或密钥？</summary>
            <label>服务端凭据名<input v-model="draft.ref" maxlength="64" placeholder="例如，DOCS" autocomplete="off" /></label>
            <p>填写后端已配置的引用名。请勿粘贴密钥，公开服务可留空。</p>
          </details>
        </template>
        <template v-else>
          <label>启动配置<select disabled><option>内置依赖查询</option></select></label>
          <p>由 API 在本机启动受信进程，提供 npm 版本和 GitHub 发布记录查询。</p>
        </template>
      </fieldset>
      <p v-if="!server">添加后点击「发现工具」，确认目录后即可在智能体中选择工具。</p>
      <label v-if="replacing" class="ack"><input v-model="confirmed" type="checkbox" :disabled="busy" />
        更换连接将清空已保存目录，{{ references ? references + ' 条' : '已有' }}引用需要重新确认。</label>
      <p v-if="problem" class="problem-text" role="alert">{{ problem }}</p>
      <template v-if="discarding">
        <p role="alert">更改尚未保存，确定放弃吗？</p>
        <footer><TButton theme="default" @click="discarding = false">继续编辑</TButton><TButton theme="danger" @click="close">放弃更改</TButton></footer>
      </template>
      <footer v-else>
        <TButton theme="default" :disabled="busy" @click="close">取消</TButton>
        <TButton v-if="stale" @click="emit('reload')">放弃更改并重新加载</TButton>
        <TButton v-else type="submit" :loading="busy" :disabled="(!!server && !dirty) || (replacing && !confirmed)">{{ server ? '保存更改' : '添加服务' }}</TButton>
      </footer>
    </form>
  </Modal>
</template>

<style scoped>
fieldset { border: 0; padding: 0; margin: 0; min-width: 0; font-weight: 500; font-size: 13px }
fieldset label { display: block; margin-bottom: 18px }
fieldset label:last-of-type { margin-bottom: 7px }
fieldset label:first-child { margin-bottom: 18px }
fieldset small { color: var(--muted); margin-left: 5px; font-weight: 400 }
fieldset input, select { display: block; font-weight: 400; padding: 0 12px; border: 1px solid #dedfe2; border-radius: 10px; height: 41px; width: 100%; margin-top: 7px; font-size: 14px }
select { background-color: var(--canvas); color: var(--ink); opacity: 1 }
fieldset p { color: var(--muted); font-weight: 400; line-height: 1.65; font-size: 12px }
form > p { margin-top: 14px }
summary { cursor: pointer; margin-bottom: 10px }
form > p:not(.problem-text) { color: var(--muted); font-size: 13px; line-height: 1.7 }
.mode { display: flex; background: var(--hover); border-radius: 11px; padding: 4px; margin: 7px 0 18px }
.mode button { flex: 1; gap: 6px; font-size: 13px; height: 33px; border-radius: 8px; color: var(--secondary); white-space: nowrap }
.mode button[aria-pressed=true] { background: white; color: var(--ink); box-shadow: 0 1px 4px #16161a10 }
.ack { display: flex; gap: 8px; margin-top: 16px; color: #915712; font-size: 13px }
.ack input { align-self: flex-start; accent-color: var(--ink) }
footer { display: flex; flex-wrap: wrap; align-items: center; margin-top: 23px; justify-content: flex-end; gap: 8px }
</style>
