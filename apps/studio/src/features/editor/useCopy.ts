import { onUnmounted, ref } from 'vue'

export function useCopy() {
  const feedback = ref('')
  let timer: number | undefined

  async function copy(value: string) {
    try {
      await navigator.clipboard.writeText(value)
      feedback.value = '已复制'
    } catch {
      feedback.value = '请手动复制'
    }
    window.clearTimeout(timer)
    timer = window.setTimeout(() => { feedback.value = '' }, 1800)
  }

  onUnmounted(() => window.clearTimeout(timer))
  return { copy, feedback }
}
