<script setup lang="ts">
import { coverFor } from './cover'
defineProps<{ id: string }>()
</script>

<template>
  <img class="agent-icon" alt="" :src="coverFor(id)" />
</template>

<style scoped>
.agent-icon { width: 46px; height: 46px; object-fit: cover; object-position: 72%; border-radius: 12px }
</style>
