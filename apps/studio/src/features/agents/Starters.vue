<script setup lang="ts">
import { ArrowUpRight } from '@lucide/vue'

defineEmits<{ choose: [value: { name: string; description: string }] }>()
const ideas = [
  { name: '代码审查助手', description: '检查代码改动，定位潜在风险并给出修改建议。', label: '发现风险，改进代码', art: 'orbit' },
  { name: '文案创作助手', description: '根据受众和产品特点，撰写不同风格的推广文案。', label: '从创意到成稿', art: 'fold' },
  { name: '研报分析助手', description: '梳理研究报告，提炼核心观点、数据与待验证的假设。', label: '提炼关键信息', art: 'wave' },
]
</script>

<template>
  <section class="starters" aria-label="快速创建">
    <header><h2>快速创建</h2><span>选择示例，预填名称和描述</span></header>
    <div class="ideas">
      <button v-for="idea in ideas" :key="idea.name" :class="idea.art"
        @click="$emit('choose', { name: idea.name, description: idea.description })">
        <span>{{ idea.name }}<ArrowUpRight /></span>
        <small>{{ idea.label }}</small>
        <svg aria-hidden="true" viewBox="0 0 150 140" fill="none" stroke="currentColor" stroke-width="1.15">
          <g v-if="idea.art === 'orbit'" transform="translate(77 72) rotate(-32)">
            <ellipse v-for="n in 38" :key="n" :rx="24 + n * 0.16" ry="49" :transform="'rotate(' + n * 4.7 + ') translate(17 0)'" />
          </g>
          <g v-else-if="idea.art === 'fold'" transform="translate(79 77) rotate(16)">
            <rect v-for="n in 36" :key="n" x="-44" y="-40" width="86" height="80" rx="6"
              :transform="'translate(0 ' + (n - 18) * 1.43 + ') scale(1 .54) rotate(' + (n - 18) * 2.6 + ')'" />
          </g>
          <g v-else transform="translate(78 75) rotate(-24)">
            <path v-for="n in 25" :key="n" d="M -54 0 C -54 -58 9 -58 9 0 S 56 58 56 0 S -9 -58 -9 0 S -54 58 -54 0"
              :transform="'translate(0 ' + (n - 13) * 1.15 + ') rotate(' + (n - 13) * 1.8 + ')'" />
          </g>
        </svg>
      </button>
    </div>
  </section>
</template>

<style scoped>
.starters { margin-top: clamp(36px, 6vh, 64px) }
header { display: flex; align-items: baseline; gap: 14px; margin-bottom: 18px }
h2 { font-size: 19px; font-weight: 600; letter-spacing: -.5px }
header span { color: var(--muted); font-size: 13px }
.ideas { display: grid; gap: 16px; grid-template-columns: repeat(3, minmax(0, 1fr)) }
button { position: relative; isolation: isolate; overflow: hidden; min-height: 134px; background: var(--paper); padding: 22px; border-radius: 16px; flex-direction: column; align-items: flex-start; gap: 7px; text-align: left }
.orbit { --paper: #eef1fc; --tint: #697fd1 }
.fold { --paper: #fcf0e7; --tint: #e18446 }
.wave { --paper: #e8f5f0; --tint: #2fa38b }
button span { display: flex; align-items: center; gap: 6px; font-size: 16px; font-weight: 600; letter-spacing: -.3px }
small { font-size: 13px; color: var(--secondary) }
.lucide { width: 15px; height: 15px; opacity: 0; transition: opacity .2s }
svg:not(.lucide) { position: absolute; width: min(43%, 156px); right: -6%; bottom: -22%; color: var(--tint); z-index: -1; transition: transform .45s cubic-bezier(.2,.7,.2,1) }
button:is(:hover, :focus-visible) svg:not(.lucide) { transform: translate(-4%, -4%) rotate(9deg) }
button:is(:hover, :focus-visible) .lucide { opacity: 1 }
@media (max-width: 1170px) {
  .ideas { gap: 12px }
  button { padding: 17px; justify-content: flex-start; min-height: 147px }
  svg:not(.lucide) { width: 114px; bottom: -31px }
}
@media (max-width: 940px) {
  .ideas { grid-template-columns: 1fr; gap: 10px }
  button { min-height: 92px; justify-content: center; padding-inline: 20px }
  svg:not(.lucide) { right: 0; bottom: -22px; width: 122px }
  header { flex-wrap: wrap; gap: 4px 12px; margin-bottom: 14px }
  header span { font-size: 12px }
}
</style>
