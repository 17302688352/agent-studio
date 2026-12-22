<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ id: string }>()
const colors = ['#117c83', '#4e68c9', '#b5612a', '#6254d9', '#ab5289']
const ink = computed(() => colors[parseInt(props.id.slice(0, 2), 16) % colors.length] ?? colors[3])
</script>

<template>
  <span class="agent-icon" :style="{ color: ink }" aria-hidden="true">
    <svg width="25" height="25" viewBox="0 0 32 32" fill="currentColor">
      <path d="M15 2.6a2 2 0 0 1 2 0l10 5.7-11 6.3L5 8.3z" opacity=".58" />
      <path d="M4 10l11 6.35v12.8L5 23.4a2 2 0 0 1-1-1.74z" opacity=".8" />
      <path d="M28 10l-11 6.35v12.8l10-5.75a2 2 0 0 0 1-1.74z" />
    </svg>
  </span>
</template>

<style scoped>
.agent-icon { width: 42px; height: 42px; border-radius: 12px; display: grid; place-items: center; background: color-mix(in srgb, currentColor 10%, white); flex: none }
</style>
