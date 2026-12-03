<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { formatDateTime } from './work'
import { watermarkImage } from './watermark'

// 登录后的全屏水印：账号加北京时间，每分钟更新。只用于追溯截图来源，不拦截任何点击。
const props = defineProps<{ login: string, mobile?: boolean }>()
const now = ref(new Date())
let timer: number | undefined
onMounted(() => { timer = window.setInterval(() => { now.value = new Date() }, 60_000) })
onBeforeUnmount(() => window.clearInterval(timer))
const image = computed(() => watermarkImage([props.login, formatDateTime(now.value.toISOString())], props.mobile))
</script>

<template>
  <div class="screen-watermark" :style="{ backgroundImage: image }" aria-hidden="true" />
</template>

<style scoped>
.screen-watermark {
  position: fixed;
  inset: 0;
  z-index: 9000;
  pointer-events: none;
  user-select: none;
  background-repeat: repeat;
}
</style>
