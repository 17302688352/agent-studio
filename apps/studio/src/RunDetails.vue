<script setup lang="ts">
import { computed } from 'vue'
import { Activity, ArrowDownLeft, ArrowUpRight, Clock3, Coins, Radio, SquareTerminal, Zap } from '@lucide/vue'
import type { ReplyDone } from './chat-stream'

const props = defineProps<{
  phase: 'idle' | 'streaming' | 'complete' | 'error' | 'stopped'
  elapsed: number
  firstText: number | null
  fragments: number
  result: ReplyDone | null
}>()
const status = { idle: '等待请求', streaming: '接收中', complete: '已完成', error: '失败', stopped: '已停止' }
const usage = computed(() => props.result?.usage)
const split = computed(() => {
  const u = usage.value
  if (!u?.total_tokens) return ''
  const ratio = 100 * u.prompt_tokens / u.total_tokens
  return 'conic-gradient(#7258ed ' + ratio + '%, #50bdb0 0)'
})
</script>

<template>
  <aside class="details card" aria-label="运行详情">
    <header class="card-head">
      <h2><Activity />运行详情</h2>
      <div class="summary">
        <span class="status" :class="phase" role="status"><i />{{ status[phase] }}</span>
        <slot />
      </div>
    </header>
    <div class="detail-scroll">
      <section>
        <h3>响应性能</h3>
        <div class="timings">
          <div>
            <span title="从发送请求到首个包含非空白正文的事件"><Zap />首段延迟</span>
            <b>{{ firstText ?? '—' }}</b> ms
          </div>
          <div>
            <span><Clock3 />总耗时</span>
            <b>{{ phase === 'idle' ? '—' : (elapsed / 1000).toFixed(2) }}</b> s
          </div>
        </div>
        <div class="line"><span>正文片段</span><strong>{{ fragments }} <small>个</small></strong></div>
      </section>
      <section>
        <h3><Coins />Token 用量</h3>
        <div class="tokens">
          <div class="ring" :style="{ background: split }">
            <div><b>{{ usage?.total_tokens ?? '—' }}</b><small>总计</small></div>
          </div>
          <div class="legend">
            <div class="line"><span><i />输入 <ArrowDownLeft /></span><strong>{{ usage?.prompt_tokens ?? '—' }}</strong></div>
            <div class="line"><span><i />输出 <ArrowUpRight /></span><strong>{{ usage?.completion_tokens ?? '—' }}</strong></div>
          </div>
        </div>
      </section>
      <section>
        <h3><SquareTerminal />请求信息</h3>
        <div class="endpoint"><b>POST</b>/api/chat/stream</div>
        <div class="line"><span>传输协议</span><strong class="protocol"><Radio />SSE</strong></div>
        <div class="line"><span>模型</span><strong :title="result?.model">{{ result?.model ?? '服务端配置' }}</strong></div>
        <div class="line"><span>结束原因</span><strong>{{ result?.finish_reason ?? '—' }}</strong></div>
      </section>
    </div>
  </aside>
</template>

<style scoped>
.details { display:flex; flex-direction:column; font-variant-numeric:tabular-nums }
h2, h3 { display:flex; align-items:center; gap:9px; margin:0; font-size:15px; font-weight:600 }
h2 { font-size:16px }
h2 svg { color:var(--accent); width:19px }
h3 svg { width:17px; color:#767d92 }
.detail-scroll { overflow:auto; padding:0 24px; flex:1 }
.summary { display:flex; align-items:center; gap:10px }
.status { display:flex; align-items:center; gap:6px; padding:5px 10px; font-size:12px; border-radius:24px; color:#747b8d; background:#f3f4f8 }
.status i { width:6px; height:6px; background:currentColor; border-radius:50% }
.complete { color:#138475; background:#e8f8f3 }
.streaming { color:var(--accent); background:#efedff }
.error { color:#bd4758; background:#fff0f1 }
section { padding:clamp(18px, 3.1vh, 30px) 0 }
section + section { border-top:1px solid var(--line) }
.timings { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-top:16px }
.timings div { padding:14px; border-radius:12px; background:#f5f3ff; font-size:12px; color:#777a91 }
.timings div+div { background:#eff6ff }
.timings span { display:flex; align-items:center; gap:5px; color:#54596d; font-size:13px; white-space:nowrap; margin-bottom:10px }
.timings svg { width:15px; height:16px; color:var(--accent) }
.timings div+div svg { color:#427ce5 }
.timings b, .ring b { font-size:23px; color:var(--text); font-weight:600; margin-right:2px; line-height:1.2 }
.line { display:flex; justify-content:space-between; align-items:center; gap:18px; font-size:13px; margin-top:17px }
.line span { color:var(--muted); white-space:nowrap }
.line strong { font-weight:500; overflow-wrap:anywhere; text-align:right; color:#373e54 }
small { font-size:12px; font-weight:400; color:var(--muted) }
.tokens { display:flex; align-items:center; gap:12%; margin-top:18px }
.ring { width:clamp(92px,12vh,115px); aspect-ratio:1; border-radius:50%; padding:9px; background:#efeff8 }
.ring div { width:100%; height:100%; background:white; border-radius:50%; display:grid; place-content:center; text-align:center; gap:2px }
.ring b { font-size:20px; margin:0 }
.legend { flex:1 }
.legend .line { margin:0 }
.legend .line + .line { margin-top:19px }
.legend span, .protocol { display:flex; align-items:center; gap:6px }
.legend svg { width:13px; height:13px; color:#999fb1 }
.legend i { width:8px; height:8px; border-radius:3px; background:#7258ed; margin-right:2px }
.legend .line+.line i { background:#50bdb0 }
.endpoint { display:flex; align-items:center; gap:10px; font:13px ui-monospace, Consolas, monospace; background:#f6f7fa; border:1px solid #eff1f5; padding:11px 12px; margin:16px 0 18px; border-radius:9px }
.endpoint b { font-size:11px; color:#147862; background:#dcf4eb; border-radius:5px; padding:4px 6px }
.protocol svg { width:15px; height:15px; color:var(--accent) }
@media(max-height:780px) and (min-width:901px) {
  section { padding:15px 0 }
  .timings, .tokens, .line { margin-top:12px }
  .timings div { padding:11px }
  .ring { width:85px }
  .endpoint { margin:12px 0 }
}
</style>
