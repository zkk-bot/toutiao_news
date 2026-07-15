<template>
  <van-tabbar v-model="active" route>
    <van-tabbar-item to="/home" icon="home-o">{{ $t('nav.home') }}</van-tabbar-item>
    <van-tabbar-item to="/recommend" icon="good-job-o">{{ $t('nav.recommend') || '推荐' }}</van-tabbar-item>
    <van-tabbar-item to="/aichat" icon="chat-o">{{ $t('nav.aiChat') }}</van-tabbar-item>
    <van-tabbar-item to="/my" icon="user-o">{{ $t('nav.my') }}</van-tabbar-item>
  </van-tabbar>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()
const active = ref(0)

// 根据当前路由路径设置激活的标签
const setActiveTab = () => {
  const path = route.path
  if (path.includes('/home')) {
    active.value = 0
  } else if (path.includes('/recommend')) {
    active.value = 1
  } else if (path.includes('/aichat')) {
    active.value = 2
  } else if (path.includes('/my')) {
    active.value = 3
  }
}

// 监听路由变化
watch(() => route.path, setActiveTab)

// 初始化时设置激活标签
setActiveTab()
</script>

<style scoped>
/* 自定义样式可以在这里添加 */
</style>