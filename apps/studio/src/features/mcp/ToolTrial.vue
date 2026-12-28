<script setup lang="ts">
import { computed, ref } from 'vue'
import { Button as TButton } from 'tdesign-vue-next'
import { Check, Copy, Play, SquareTerminal } from '@lucide/vue'
import { ApiError, trialTool, type Server, type Tool, type Trial } from '@agent-studio/sdk/mcp'
import Modal from '../../components/Modal.vue'
import { useCopy } from '../editor/useCopy'
import { conflicts, message } from './useMcp'

const props = defineProps<{ server: Server; tool: Tool }>()
const emit = defineEmits<{ close: []; reload: [] }>()
const { copy, feedback } = useCopy()
const schema = props.tool.input_schema
const properties = (schema.properties ?? {}) as Record<string, Record<string, unknown> | undefined>

// 仅按公开定义填充必填参数；嵌套对象、可选字段和组合约束交给 JSON 编辑与服务端校验。
function example(key: string) {
  let field = properties[key] ?? {}
  // Pydantic 常把枚举提到 $defs。只解一层本地引用，不发请求或递归展开。
  const ref = field.$ref
  if (typeof ref === 'string' && ref.startsWith('#/$defs/')) {
    const defs = schema.$defs as Record<string, unknown> | undefined
    const name = ref.slice('#/$defs/'.length)
    if (defs && Object.hasOwn(defs, name)) field = { ...defs[name] as object, ...field }
  }
  const defaults: Record<string, unknown> = { integer: 0, number: 0, object: {}, boolean: false, array: [] }
  return field.default ?? (Array.isArray(field.enum) ? field.enum[0] : undefined) ?? defaults[String(field.type)] ?? ''
}
const required = Array.isArray(schema.required) ? schema.required.filter(k => typeof k === 'string') : []
const initial = JSON.stringify(Object.fromEntries(required.map(key => [key, example(key)])), null, 2)
const input = ref(initial)
const busy = ref(false)
const stale = ref(false)
const error = ref('')
const request = ref('')
const result = ref<Trial>()
const confirmed = ref(false)
const submitted = ref(initial)
const dirty = computed(() => submitted.value !== input.value)
const output = computed(() => JSON.stringify(result.value?.data, null, 2))
const showSchema = ref(false)
const discarding = ref(false)

function clearResult() {
  confirmed.value = discarding.value = false
  result.value = undefined
  if (!stale.value) error.value = request.value = ''
}

function close() {
  if (busy.value) return
  if (dirty.value && !discarding.value) discarding.value = true
  else if (stale.value) emit('reload')
  else emit('close')
}

// 只在用户确认后真正分发。没有收到结果时也不能自动补发可能有副作用的调用。
async function run() {
  if (!confirmed.value || busy.value || stale.value) return
  let args: Record<string, unknown>
  try {
    args = JSON.parse(input.value)
    if (!args || typeof args !== 'object' || Array.isArray(args)) throw new Error()
  } catch { error.value = '请输入有效的 JSON 对象。'; return }
  busy.value = true
  error.value = request.value = ''
  result.value = undefined
  submitted.value = input.value
  try {
    result.value = await trialTool(props.server.id, {
      revision: props.server.revision, definition_id: props.tool.definition_id, tool_name: props.tool.name,
      arguments: args, confirm: true,
    })
    request.value = result.value.request_id
    showSchema.value = false
  } catch (e) {
    stale.value = conflicts(e) || (e instanceof ApiError && e.status === 409)
    error.value = e instanceof ApiError && e.problem ? message(e) : '连接中断，执行结果未知。请核实远端记录后再操作。'
    if (e instanceof ApiError) request.value = e.problem?.request_id ?? ''
  } finally { busy.value = confirmed.value = false }
}
defineExpose({ busy, dirty })
</script>

<template>
  <Modal title="试调工具" wide :busy="busy" @close="close">
    <div class="context">{{ server.name }} <span>/</span> <strong>{{ tool.name }}</strong></div>
    <div class="panes">
      <div>
        <div class="bar"><label for="trial-input">输入参数</label><button :disabled="busy || stale" @click="input = submitted = initial; clearResult()">重置</button></div>
        <textarea id="trial-input" v-model="input" spellcheck="false" :disabled="busy || stale" @input="clearResult" />
      </div>
      <div>
        <div class="bar"><button :aria-pressed="!showSchema" @click="showSchema = false">运行结果</button>
          <button :aria-pressed="showSchema" @click="showSchema = true">Schema</button>
          <button v-if="result && !showSchema" class="icon-button" aria-label="复制结果" @click="copy(output)"><Check v-if="feedback === '已复制'" /><Copy v-else /></button>
        </div>
        <pre v-if="showSchema">{{ JSON.stringify(schema, null, 2) }}</pre>
        <pre v-else-if="result">{{ output }}</pre>
        <div v-else class="empty" role="status"><SquareTerminal />{{ busy ? '正在调用远端工具…' : error ? '未获得结果' : '执行后在这里查看结果' }}</div>
      </div>
    </div>
    <p v-if="error" class="problem-text" role="alert">{{ error }}</p>
    <p v-if="request" class="receipt" role="status"><strong v-if="result">调用成功 · {{ result.duration_ms }} ms · RPC #{{ result.rpc_id }}</strong> 请求 {{ request }}</p>
    <footer v-if="discarding">
      <span>放弃尚未执行的参数？</span>
      <TButton theme="default" @click="discarding = false">继续编辑</TButton><TButton theme="danger" @click="close">放弃参数</TButton>
    </footer>
    <footer v-else-if="stale"><TButton @click="emit('reload')">重新加载服务</TButton></footer>
    <footer v-else>
      <label><input v-model="confirmed" type="checkbox" :disabled="busy" />我确认调用真实工具，可能修改远端数据</label>
      <TButton :disabled="!confirmed" :loading="busy" @click="run"><Play />执行一次</TButton>
    </footer>
  </Modal>
</template>

<style scoped>
.context { color: var(--secondary); overflow-wrap: anywhere; font-size: 13px }
.context strong { color: var(--ink); font-weight: 550 }
.context span { margin-inline: 6px; color: #aaa }
.panes { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; margin: 12px 0 }
.bar, footer, footer label { display: flex; align-items: center; gap: 10px; font-size: 13px }
.bar { height: 36px; font-weight: 550 }
.bar button { color: var(--muted); font-size: 12px }
.bar label + button, .bar .icon-button { margin-left: auto }
.bar button[aria-pressed=true] { color: var(--ink); font-size: 13px }
textarea, pre, .empty { height: clamp(160px, 33vh, 340px); margin: 0; padding: 14px; width: 100%; border-radius: 12px; background: var(--canvas); overflow: auto; border: 0; resize: none }
textarea, pre { font: 12px/1.7 Consolas, monospace; display: block; white-space: pre-wrap; overflow-wrap: anywhere; tab-size: 2 }
.empty { display: grid; place-content: center; justify-items: center; gap: 9px; font-size: 13px; color: var(--muted) }
.empty svg { width: 25px; height: 25px; opacity: .6 }
.receipt { line-height: 1.8; font-size: 12px; color: var(--muted); overflow-wrap: anywhere }
.receipt strong { color: #13735b; font-weight: 550; margin-right: 10px }
footer { justify-content: flex-end; flex-wrap: wrap; margin-top: 22px }
footer label, footer span { margin-right: auto; color: var(--secondary) }
footer input { margin: 0; accent-color: var(--ink); cursor: pointer }
@media(max-width: 670px) {
  .panes { grid-template-columns: 100%; gap: 6px }
  textarea, pre, .empty { height: 145px }
}
</style>
