<script setup lang="ts">
import { ref, version } from 'vue'
import { Button as TButton } from 'tdesign-vue-next'
import 'tdesign-vue-next/es/button/style/index.css'

const expanded = ref(false)
const mode = import.meta.env.MODE
const origin = window.location.origin
</script>

<template>
  <main>
    <section aria-labelledby="studio-title">
      <img src="./studio.svg" width="88" height="88" alt="" />
      <h1 id="studio-title">Agent Studio</h1>
      <p>我的第一个 Agent 中台</p>
      <TButton
        theme="primary"
        size="large"
        aria-controls="environment"
        :aria-expanded="expanded"
        @click="expanded = !expanded"
      >
        {{ expanded ? '收起运行环境' : '查看运行环境' }}
      </TButton>
      <dl v-show="expanded" id="environment">
        <dt>运行模式</dt><dd>{{ mode }}</dd>
        <dt>Vue 版本</dt><dd>{{ version }}</dd>
        <dt>访问地址</dt><dd>{{ origin }}</dd>
      </dl>
    </section>
  </main>
</template>

<style scoped>
:global(body) {
  margin: 0;
  font-size: 14px;
}

main {
  display: grid;
  min-height: 100svh;
  place-items: center;
  background: radial-gradient(ellipse at 50% 35%, #f0edff, transparent 55%), #fafbff;
  color: #191933;
  font-family: system-ui, "Microsoft YaHei", sans-serif;
  text-align: center;
  --td-brand-color: #5846dc;
  --td-brand-color-hover: #6959e8;
  --td-brand-color-active: #4534be;
  --td-radius-default: 10px;
}

section {
  width: min(360px, 90vw);
  padding-block: 32px;
}

img {
  filter: drop-shadow(0 12px 14px #513ad027);
}

h1 {
  margin: 16px 0 8px;
  font-size: clamp(32px, 7vw, 44px);
  font-weight: 700;
  letter-spacing: -0.045em;
  line-height: 1.2;
}

p {
  margin: 0 0 28px;
  color: #61617a;
  font-size: 15px;
}

dl {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 14px;
  margin: 24px 0 0;
  padding: 20px;
  background: #fff;
  border: 1px solid #e6e5f4;
  border-radius: 14px;
  text-align: left;
}

dt {
  color: #61617a;
}

dd {
  margin: 0;
  font-family: ui-monospace, Consolas, monospace;
  overflow-wrap: anywhere;
  text-align: right;
}
</style>
