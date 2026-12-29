<script setup lang="ts">
import { computed, ref } from 'vue'
import { Button as TButton } from 'tdesign-vue-next'
import { Activity, ArrowUpRight, Check, CircleAlert, Globe2, Link2, ListTree, Pencil, RefreshCw, Settings2, SquareTerminal, Trash2, Unplug } from '@lucide/vue'
import {
  ApiError, deleteServer, discover, refreshCatalog, setEnabled, testServer,
  type Detail, type Discovery, type Reference, type Tool,
} from '@agent-studio/sdk/mcp'
import Modal from '../../components/Modal.vue'
import { conflicts, label, message, target } from './useMcp'
import ToolList from './ToolList.vue'
import ToolTrial from './ToolTrial.vue'

const props = defineProps<{ server: Detail; references?: Reference[]; refsError: string }>()
const emit = defineEmits<{ edit: []; deleted: []; reload: [] }>()
const tab = ref<'tools' | 'config' | 'refs'>('tools')
const action = ref<'toggle' | 'remove' | 'refresh'>()
const trial = ref<Tool>()
const dialog = ref<InstanceType<typeof ToolTrial>>()
const working = ref('')
const preview = ref<Discovery>()
const error = ref('')
const report = ref('')
const stale = ref(false)
const changes = { added: '新增', changed: '定义变化', removed: '移除', unchanged: '未变化' }
const states = { current: '使用中', changed: '需复核', removed: '已移除', disabled: '已停用', stale: '目录失效' }
const date = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })
const errors: Record<string, string> = {
  MCP_AUTH_FAILED: '服务认证失败，请检查凭据引用。', MCP_UNAVAILABLE: '无法连接服务，请检查地址或网络。',
  MCP_INVALID_CATALOG: '工具定义无效，请联系服务提供方。', MCP_TIMEOUT: '服务响应超时，请稍后重试。',
}
const affected = computed(() => props.references?.filter(r => preview.value?.diff.changed.includes(r.tool_name)
  || preview.value?.diff.removed.includes(r.tool_name)).length)
const probing = computed(() => working.value === 'test' || working.value === 'discover')
const locked = computed(() => !!working.value || !!dialog.value?.busy)
defineExpose({ guarded: computed(() => locked.value || !!dialog.value?.dirty), working: locked })

function reset() {
  report.value = error.value = ''
  stale.value = false
}

function open(kind: 'toggle' | 'remove' | 'refresh') {
  reset()
  action.value = kind
  if (kind === 'refresh') void probe('discover')
}

function close() {
  if (working.value) return
  // 刷新失败也可能推进修订号，关掉提示时同步最新目录和禁用状态。
  if (stale.value) emit('reload')
  action.value = undefined
  preview.value = undefined
  reset()
}

// 探测只回报连通性。刷新预览和正式提交分开，旧预览不能自动重试。
async function probe(kind: 'test' | 'discover') {
  if (working.value) return
  working.value = kind
  reset()
  try {
    if (kind === 'test') {
      const data = await testServer(props.server)
      report.value = '连接成功 · ' + data.duration_ms + ' ms · ' + data.tool_count + ' 个工具 · 协议 ' + data.protocol_version
    } else preview.value = await discover(props.server)
  } catch (e) {
    error.value = message(e)
    stale.value = conflicts(e)
  } finally { working.value = '' }
}

async function submit() {
  const kind = action.value
  if (!kind || working.value || stale.value) return
  const s = props.server
  working.value = kind
  reset()
  try {
    if (kind === 'remove') await deleteServer(s)
    else if (kind === 'toggle') await setEnabled(s, !s.enabled)
    else await refreshCatalog(s)
    working.value = ''
    close()
    if (kind === 'remove') emit('deleted')
    else emit('reload')
  } catch (e) {
    stale.value = conflicts(e) || (e instanceof ApiError && (e.status === 409 || !!e.problem?.revision))
    error.value = message(e)
    if (e instanceof ApiError && e.problem?.revision && kind === 'refresh' && e.status !== 409) {
      error.value += s.discovered_at ? '。已保留上一次成功的目录。' : '。尚未保存工具目录。'
    }
  } finally { working.value = '' }
}
</script>

<template>
  <div class="panel">
    <div class="meta">
      <span><Globe2 v-if="server.transport === 'http'" /><SquareTerminal v-else />{{ label(server) }}</span>
      <small>r{{ server.revision }}</small>
      <button class="enable" role="switch" :aria-checked="server.enabled" aria-label="启用服务" :disabled="locked" @click="open('toggle')">
        {{ server.enabled ? '已启用' : '已停用' }}<i />
      </button>
    </div>
    <h2 :title="server.name">{{ server.name }}</h2>
    <div class="address"><span :title="target(server)">{{ target(server) }}</span>
      <button class="icon-button" title="编辑服务" aria-label="编辑服务" :disabled="locked" @click="emit('edit')"><Pencil /></button>
    </div>
    <div class="actions">
      <button v-if="server.enabled" class="pill" :disabled="locked" @click="probe('test')">
        <Activity />{{ probing && !action ? '正在连接…' : '测试连接' }}
      </button>
      <span v-if="!server.enabled">已暂停连接与试调</span>
      <span v-else-if="report" class="ok" role="status"><Check />{{ report }}</span>
      <span v-else-if="server.discovered_at" :title="'上次刷新 ' + date.format(new Date(server.discovered_at))">目录已保存 · <RouterLink class="inline-link" :to="{ name: 'agents' }">去智能体选择工具 →</RouterLink></span>
      <span v-else>尚未保存工具目录</span>
    </div>
    <div v-if="!action && error" class="warning" role="alert"><CircleAlert />{{ error }}
      <button v-if="stale" class="inline-link" @click="emit('reload')">重新加载</button>
    </div>
    <div v-if="server.last_error" class="warning"><CircleAlert /><span>{{ report ? '连接已恢复。' : errors[server.last_error] ?? '上次刷新失败。' }}请刷新目录后再试调。</span></div>
    <nav class="tabs" aria-label="服务信息">
      <button :aria-pressed="tab === 'tools'" @click="tab = 'tools'"><ListTree />工具目录 <small>{{ server.tools.length }}</small></button>
      <button :aria-pressed="tab === 'refs'" @click="tab = 'refs'"><Link2 />引用 <small v-if="references?.length">{{ references.length }}</small></button>
      <button :aria-pressed="tab === 'config'" @click="tab = 'config'"><Settings2 />配置</button>
      <button v-if="tab === 'tools' && server.tools.length" class="refresh" :disabled="locked || !server.enabled" @click="open('refresh')"><RefreshCw />刷新目录</button>
    </nav>
    <div :key="tab" class="pane">
      <template v-if="tab === 'tools'">
        <ToolList v-if="server.tools.length" :tools="server.tools" :disabled="locked || !server.enabled || !!server.last_error" @trial="trial = $event" />
        <div v-else class="blank">
          <ListTree /><strong>{{ server.discovered_at ? '未发现可用工具' : '还没有工具' }}</strong>
          <p>{{ server.enabled ? '从服务读取工具定义，确认后保存到目录。' : '启用服务后即可发现工具。' }}</p>
          <TButton v-if="server.enabled" :disabled="locked" @click="open('refresh')">发现工具</TButton>
        </div>
      </template>
      <template v-else-if="tab === 'refs'">
        <div v-if="refsError" class="state" role="alert">{{ refsError }}<button class="inline-link" @click="emit('reload')">重试</button></div>
        <div v-else-if="!references" class="state">正在查询引用…</div>
        <div v-else-if="!references.length" class="blank"><Unplug /><strong>暂无智能体引用</strong><p>保存目录不会自动向智能体授权。</p></div>
        <RouterLink v-for="r in references" :key="r.agent_id + '/' + r.tool_name" class="reference" :to="{ name: 'agent', params: { id: r.agent_id } }">
          <span>{{ r.tool_name }}<small>智能体 · {{ r.agent_id }}</small></span>{{ states[r.state] }}<ArrowUpRight />
        </RouterLink>
      </template>
      <template v-else>
        <dl>
          <dt>服务 ID</dt><dd>{{ server.id }}</dd>
          <dt>连接方式</dt><dd>{{ label(server) }}</dd>
          <dt>{{ server.transport === 'http' ? '服务地址' : '启动配置' }}</dt><dd>{{ target(server) }}</dd>
          <template v-if="server.transport === 'http'"><dt>凭据引用</dt><dd>{{ server.credential_ref || '匿名访问' }}</dd></template>
          <dt>创建时间</dt><dd>{{ date.format(new Date(server.created_at)) }}</dd>
        </dl>
        <div class="buttons">
          <button class="pill" :disabled="locked" @click="emit('edit')"><Pencil />编辑配置</button>
          <button class="remove" :disabled="locked || !references || !!references.length" @click="open('remove')"><Trash2 />删除服务</button>
        </div>
        <p v-if="references?.length || refsError" class="note">{{ refsError ? '无法确认引用状态，暂时不可删除。' : '请先解除所有智能体引用，再删除服务。' }}</p>
      </template>
    </div>
    <ToolTrial v-if="trial" ref="dialog" :server="server" :tool="trial" @close="trial = undefined" @reload="emit('reload')" />
    <Modal v-if="action" :title="action === 'refresh' ? '确认工具目录' : action === 'remove' ? '删除服务？' : (server.enabled ? '停用服务？' : '启用服务？')" :busy="!!working" @close="close">
      <div class="subject">{{ server.name }}</div>
      <template v-if="action === 'refresh'">
        <p v-if="probing" role="status" class="note">正在获取远端工具定义…</p>
        <template v-if="preview">
          <div class="review">
            <details v-for="(title, key) in changes" v-show="preview.diff[key].length" :key="key" :open="key !== 'unchanged'">
              <summary :class="key">{{ title }} · {{ preview.diff[key].length }}</summary>
              <div v-for="name in preview.diff[key]" :key="name">{{ name }}</div>
            </details>
            <p v-if="!preview.tool_count" class="note">远端没有返回工具。</p>
          </div>
          <p v-if="affected" class="warning">{{ affected }} 条智能体引用需要复核。</p>
          <p class="note">保存时会重新发现工具。新增工具不会自动授权，定义变化后需重新确认引用。</p>
        </template>
      </template>
      <p v-else-if="action === 'remove'" class="note">将删除服务配置和 {{ server.tools.length }} 个工具定义。远端服务不会被删除。</p>
      <p v-else class="note">{{ server.enabled ? '停用后将无法连接、刷新或试调，已保存的工具与引用会保留。' : '启用后可重新测试连接、刷新目录和试调工具。' }}{{ references?.length ? '当前有 ' + references.length + ' 条引用。' : '' }}</p>
      <p v-if="error" class="problem-text" role="alert">{{ error }}</p>
      <footer>
        <TButton theme="default" :disabled="!!working" @click="close">取消</TButton>
        <TButton v-if="stale" @click="emit('reload')">重新加载服务</TButton>
        <TButton v-else-if="action === 'refresh' && !preview" :loading="probing" @click="probe('discover')">{{ probing ? '正在发现' : '重新发现' }}</TButton>
        <TButton v-else :theme="action === 'remove' ? 'danger' : 'primary'" :loading="!!working" @click="submit">
          {{ action === 'refresh' ? '保存目录' : action === 'remove' ? '确认删除' : (server.enabled ? '确认停用' : '确认启用') }}
        </TButton>
      </footer>
    </Modal>
  </div>
</template>

<style scoped src="./panel.css"></style>
