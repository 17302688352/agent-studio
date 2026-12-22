<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, useId } from 'vue'
import { X } from '@lucide/vue'

defineProps<{ title: string; busy?: boolean; wide?: boolean }>()
defineEmits<{ close: [] }>()
const id = useId()
const dialog = ref<HTMLDialogElement>()
onMounted(() => dialog.value?.showModal())
onBeforeUnmount(() => dialog.value?.close())
</script>

<template>
  <dialog ref="dialog" :class="{ wide }" :aria-labelledby="id" @cancel.prevent="!busy && $emit('close')">
    <header>
      <h2 :id="id">{{ title }}</h2>
      <button class="icon-button" aria-label="关闭" :disabled="busy" @click="$emit('close')"><X /></button>
    </header>
    <slot />
  </dialog>
</template>

<style scoped>
dialog { border: none; color: var(--ink); width: min(440px, 100% - 32px); border-radius: 16px; padding: 24px; box-shadow: 0 14px 60px #1010241c }
dialog::backdrop { background: #15162442 }
dialog.wide { width: min(820px, 100% - 32px) }
header { display: flex; align-items: center; justify-content: space-between; margin: -4px -6px 20px 0 }
h2 { font-size: 18px; font-weight: 600 }
</style>
