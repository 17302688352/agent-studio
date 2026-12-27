<script setup lang="ts">
import { computed } from 'vue'
import { Braces, FileText, Layers, Orbit, Waypoints } from '@lucide/vue'

const props = defineProps<{ name: string }>()
const marks = [
  [Braces, '#5163ce'], [FileText, '#137c71'], [Waypoints, '#aa5e34'], [Orbit, '#8151ab'], [Layers, '#346eaf'],
] as const
const mark = computed(() => marks[Array.from(props.name).reduce((n, c) => n + c.charCodeAt(0), 0) % marks.length]!)
</script>

<template>
  <span class="skill-mark" :style="{ color: mark[1] }" aria-hidden="true"><component :is="mark[0]" /></span>
</template>

<style scoped>
.skill-mark { width: 36px; height: 36px; flex: none; display: grid; place-items: center; position: relative; isolation: isolate }
.skill-mark::before, .skill-mark::after { content: ''; position: absolute; z-index: -1; inset: 1px 4px 5px 3px; background: currentColor; opacity: .28; border-radius: 8px; transform: rotate(-10deg) }
.skill-mark::after { inset: 4px 0 0 5px; transform: none; opacity: 1; background: linear-gradient(145deg, color-mix(in srgb,currentColor 9%,white), color-mix(in srgb,currentColor 24%,white)) }
.skill-mark .lucide { margin: 4px 0 0 5px; width: 54%; height: 54%; stroke-width: 2 }
</style>
