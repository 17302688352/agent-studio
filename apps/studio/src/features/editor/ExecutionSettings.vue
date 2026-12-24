<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { ChevronDown, Gauge, Minus, Plus, RotateCcw } from '@lucide/vue'
import { defaults, groups, limitError, limitFields, validLimits, type LimitKey, type Limits } from './executionLimits'

defineProps<{ disabled: boolean }>()
const limits = defineModel<Limits>({ required: true })
const expanded = ref(false)
const panel = ref<HTMLElement>()
const customized = computed(() => limitFields.some(({ key }) => limits.value[key] !== defaults[key]))
const valid = computed(() => validLimits(limits.value))

async function toggle() {
  expanded.value = !expanded.value
  await nextTick()
  if (expanded.value) panel.value?.scrollIntoView({ block: 'nearest' })
}

function update(key: LimitKey, value: number) {
  limits.value = { ...limits.value, [key]: value }
}

function adjust(key: LimitKey, delta: number) {
  const current = limits.value[key]
  if (limitError(key, current)) return update(key, defaults[key])
  const value = Number((current + delta).toFixed(8))
  if (!limitError(key, value)) update(key, value)
}

function hint(key: LimitKey, text: string) {
  const value = limits.value[key]
  const error = limitError(key, value)
  if (error) return error
  if (key === 'tool_timeout_seconds' && value > limits.value.agent_timeout_seconds) {
    return '总时限更短，工具将随本轮任务一起停止'
  }
  if (key === 'context_rounds' && value === 1) return '只发送当前提问，不带入历史问答'
  if (key === 'tool_concurrency' && value === 1) return '同一时间只执行一个工具'
  if (key === 'tool_retries' && value === 0) return '自动重试已关闭，首次失败后直接返回'
  return text
}
</script>

<template>
  <section ref="panel" class="execution" aria-label="高级执行配置">
    <button class="params-toggle" type="button" aria-controls="execution-limits"
      :aria-expanded="expanded" @click="toggle">
      <Gauge />执行限制
      <span class="push" :class="{ invalid: !valid }">
        <template v-if="!valid">请检查参数</template>
        <template v-else-if="!expanded">{{ limits.max_iterations }} 次决策 · {{ limits.agent_timeout_seconds }} 秒</template>
      </span>
      <ChevronDown />
    </button>
    <div v-show="expanded" id="execution-limits">
      <fieldset v-for="(group, index) in groups" :key="group.name" :disabled="disabled">
        <legend>{{ group.name }}</legend>
        <button v-if="index === 0" class="restore" type="button" :disabled="!customized"
          @click="limits = { ...defaults }"><RotateCcw />恢复默认</button>
        <div v-for="{ key, label, unit, hint: text } in group.fields" :key="key"
          class="limit-row" :class="{ invalid: !!limitError(key, limits[key]) }">
          <div class="caption">
            <label :for="key">{{ label }}</label>
            <p :id="key + '-hint'">{{ hint(key, text) }}</p>
          </div>
          <div class="stepper">
            <button type="button" :aria-label="'减少' + label"
              :disabled="!limitError(key, limits[key]) && !!limitError(key, limits[key] - 1)"
              @click="adjust(key, -1)"><Minus /></button>
            <input :id="key" type="number" :value="Number.isFinite(limits[key]) ? limits[key] : ''"
              :step="unit === '秒' ? 'any' : 1" :min="unit === '秒' || key === 'tool_retries' ? 0 : 1"
              :inputmode="unit === '秒' ? 'decimal' : 'numeric'"
              :aria-invalid="!!limitError(key, limits[key])" :aria-describedby="key + '-hint'"
              @input="update(key, ($event.target as HTMLInputElement).valueAsNumber)"
              @keydown.up.prevent="adjust(key, 1)" @keydown.down.prevent="adjust(key, -1)" />
            <span>{{ unit }}</span>
            <button type="button" :aria-label="'增加' + label" @click="adjust(key, 1)"><Plus /></button>
          </div>
        </div>
      </fieldset>
    </div>
  </section>
</template>

<style scoped>
.execution { container-type: inline-size; flex: none; scroll-margin-block: 14px }
fieldset { position: relative; border: 0; margin: 22px 0 0; padding: 0; min-inline-size: 0 }
legend { padding: 0; font-size: 12px; font-weight: 550; color: var(--muted); margin-bottom: 6px }
.restore { position: absolute; right: 0; top: -30px; font-size: 12px; color: var(--secondary); gap: 5px; min-height: 28px }
.restore .lucide { width: 13px; height: 13px }
.restore:enabled:hover { color: var(--ink) }
.restore:disabled { opacity: .5 }
.limit-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 9px 0 }
.caption label { font-size: 14px; color: var(--ink); font-weight: 500 }
.caption p { font-size: 12px; color: var(--muted); margin-top: 3px; line-height: 1.6 }
.stepper {
  display: flex; align-items: center; background: var(--canvas); padding: 3px;
  border-radius: 11px; color: var(--secondary); flex: none;
}
.stepper:focus-within { outline: 1px solid #a6acb6; background: #fbfbfa }
.stepper button { width: 29px; height: 30px; border-radius: 8px }
.stepper button:enabled:hover { color: var(--ink); background: #1616200a }
.stepper button:disabled { opacity: .28 }
.stepper .lucide { width: 15px; height: 15px }
.stepper input {
  text-align: center; font-variant-numeric: tabular-nums; width: 54px; color: var(--ink);
  padding: 0 2px; border: none; background: transparent; outline: none; appearance: textfield;
}
.stepper input::-webkit-inner-spin-button, .stepper input::-webkit-outer-spin-button { appearance: none; margin: 0 }
.stepper span { font-size: 12px; margin-right: 4px; color: var(--muted) }
.invalid .stepper { outline: 1px solid var(--danger) }
.invalid p, .params-toggle .invalid { color: var(--danger) }
@container (max-width: 400px) {
  .limit-row { gap: 10px }
  .stepper button { height: 34px; width: 30px }
  .stepper input { width: 46px; font-size: 16px }
  .stepper span { margin-right: 0 }
}
</style>
