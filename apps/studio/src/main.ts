import { createApp } from 'vue'
import 'tdesign-vue-next/es/style/index.css'
import 'tdesign-vue-next/es/button/style/index.css'
import 'tdesign-vue-next/es/input/style/index.css'
import 'tdesign-vue-next/es/textarea/style/index.css'
import './styles/theme.css'
import { router } from './app/router'
import App from './App.vue'

createApp(App).use(router).mount('#app')
