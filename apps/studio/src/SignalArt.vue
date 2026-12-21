<script setup lang="ts">
// Two families of contours meet behind the studio mark.
function wave(i: number) {
  const k = i / 31
  return [
    'M -15 ' + (70 + k * 85),
    'C 122 ' + (15 + k * 200) + ' 196 ' + (205 - k * 175) + ' 331 ' + (114 - k * 24),
    'S 476 ' + (44 + k * 105) + ' 586 ' + (97 + k * 38),
    'S 756 ' + (190 - k * 192) + ' 915 ' + (76 + k * 82),
  ].join(' ')
}
</script>

<template>
  <div class="art" aria-hidden="true">
    <svg class="wave" viewBox="0 0 900 210" preserveAspectRatio="none" fill="none">
      <defs>
        <linearGradient id="spectrum">
          <stop stop-color="#a58afa" stop-opacity="0"/>
          <stop offset=".19" stop-color="#9477fa"/>
          <stop offset=".45" stop-color="#957afa" stop-opacity=".26"/>
          <stop offset=".61" stop-color="#7265fa" stop-opacity=".44"/>
          <stop offset=".81" stop-color="#7298fc"/>
          <stop offset="1" stop-color="#76a1fe" stop-opacity="0"/>
        </linearGradient>
      </defs>
      <g stroke="url(#spectrum)" stroke-width=".95" opacity=".38">
        <path v-for="i in 32" :key="i" :d="wave(i - 1)" />
      </g>
    </svg>
    <svg class="mark" viewBox="0 0 224 160" fill="none">
      <defs>
        <linearGradient id="bottom" x2=".75" y2="1">
          <stop stop-color="#927aff"/><stop offset="1" stop-color="#4e35dc"/>
        </linearGradient>
        <linearGradient id="glass" x2="1" y2=".65">
          <stop stop-color="#d8caff"/><stop offset=".55" stop-color="#9176ff"/><stop offset="1" stop-color="#6b68ff"/>
        </linearGradient>
        <linearGradient id="edge" x2="1" y2="0">
          <stop stop-color="#a0a0ff"/><stop offset=".45" stop-color="#7053ed"/><stop offset="1" stop-color="#5350e8"/>
        </linearGradient>
        <path id="facet" d="M103 15Q112 11 121 15L164 36Q174 41 164 47L121 69Q112 74 103 69L60 47Q50 41 60 36Z"/>
        <path id="shine" d="M0 -11Q2 -2 10 0Q2 2 0 11Q-2 2 -10 0Q-2 -2 0 -11"/>
        <radialGradient id="shadow">
          <stop stop-color="#8b7aea" stop-opacity=".36"/><stop offset="1" stop-color="#a39afa" stop-opacity="0"/>
        </radialGradient>
      </defs>
      <ellipse cx="112" cy="135" rx="76" ry="13" fill="url(#shadow)"/>
      <use href="#facet" y="53" fill="#4026be"/>
      <use href="#facet" y="47" fill="url(#bottom)" stroke="#c8baff"/>
      <use href="#facet" y="29" fill="url(#edge)"/>
      <use href="#facet" y="24" fill="url(#glass)" stroke="white" stroke-width="1.6"/>
      <use href="#facet" y="6" fill="url(#edge)"/>
      <use href="#facet" fill="url(#glass)" stroke="white" stroke-width="1.4"/>
      <path d="M112 24C116 35 121 38 134 41C121 44 116 47 112 58C108 47 103 44 90 41C103 38 108 35 112 24Z" fill="white"/>
      <use href="#shine" transform="translate(29 51) scale(.9)" fill="#ad8aff"/>
      <use href="#shine" transform="translate(185 86) scale(.72)" fill="#86a1ff"/>
      <use href="#shine" transform="translate(169 12) scale(.43)" fill="#b6a3ff"/>
      <circle cx="9" cy="94" r="2.5" fill="#b2a0ff"/>
      <circle cx="202" cy="50" r="3" fill="#afbdff"/>
    </svg>
  </div>
</template>

<style scoped>
.art { height: clamp(112px, 17vh, 158px); width: 100%; position: relative; isolation: isolate }
.art::before { content: ''; position: absolute; inset: -36% 8% -28%; background: radial-gradient(ellipse, #efeaff 0%, #f4f3ff99 35%, transparent 72%); z-index: -1 }
.wave { position: absolute; inset: 0; width: 100%; height: 100% }
.mark { height: 100%; position: relative; filter: drop-shadow(0 9px 12px #7167d32b) }
</style>
