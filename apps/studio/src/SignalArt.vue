<template>
  <div class="art" aria-hidden="true">
    <svg viewBox="-100 -92 200 184" fill="none" stroke-width="1.35">
      <defs>
        <linearGradient id="contour" x1="0" y1="0" x2="1" y2="1">
          <stop stop-color="#2d66b6" />
          <stop offset=".45" stop-color="#7c97d6" />
          <stop offset=".77" stop-color="#d89d93" />
          <stop offset="1" stop-color="#e9994d" />
        </linearGradient>
      </defs>
      <g stroke="url(#contour)">
        <ellipse v-for="i in 48" :key="i" rx="57" ry="29"
          :transform="'rotate(' + i * 7.5 + ') translate(24 0) rotate(' + i * 3.75 + ')'" />
      </g>
    </svg>
  </div>
</template>

<style scoped>
.art { position: relative; height: clamp(112px, 20vh, 182px); margin: 0 auto 14px; isolation: isolate }
.art::before { content: ''; position: absolute; inset: -16% 10%; background: radial-gradient(closest-side, #d9e2f68a, transparent); z-index: -1 }
svg { height: 100% }
</style>
