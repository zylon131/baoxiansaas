import { createApp } from 'vue'
import { ElLoading } from 'element-plus'
import 'element-plus/dist/index.css'
import '../../shared/style.css'
import App from './App.vue'

createApp(App).directive('loading', ElLoading.directive).mount('#app')
