<template>
  <div class="recommend-page">
    <van-nav-bar title="为你推荐" fixed />
    
    <div class="recommend-content" ref="contentRef">
      <!-- 未登录提示 -->
      <div v-if="!isLoggedIn" class="login-tip">
        <div class="empty-box">
          <p>请先登录查看个性化推荐</p>
          <button class="login-btn" @click="goToLogin">去登录</button>
        </div>
      </div>
      
      <!-- 首次加载状态 -->
      <div v-else-if="loading && recommendList.length === 0" class="loading-state">
        <div class="spinner"></div>
        <p>正在生成推荐...</p>
      </div>
      
      <!-- 空状态 -->
      <div v-else-if="recommendList.length === 0" class="empty-state">
        <p>浏览更多新闻，获取个性化推荐</p>
      </div>
      
      <!-- 推荐列表 -->
      <div v-else>
        <div class="recommend-list">
          <news-item 
            v-for="item in recommendList" 
            :key="item.id" 
            :news="item"
          />
        </div>
        
        <!-- 加载更多 -->
        <div v-if="loadingMore" class="loading-more">
          <div class="spinner-small"></div>
          <p>加载更多推荐...</p>
        </div>
        
        <!-- 没有更多了 -->
        <div v-else-if="noMore" class="no-more">
          <p>没有更多推荐了</p>
        </div>
      </div>
    </div>
    
    <tab-bar />
  </div>
</template>

<script setup>
import { ref, onMounted, computed, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { getRecommend } from '../api/recommend'
import NewsItem from '../components/NewsItem.vue'
import TabBar from '../components/TabBar.vue'

const router = useRouter()
const contentRef = ref(null)

// 是否已登录
const isLoggedIn = computed(() => {
  const userStr = localStorage.getItem('user')
  if (!userStr) return false
  const user = JSON.parse(userStr)
  return !!user.token
})

const recommendList = ref([])
const loading = ref(false)
const loadingMore = ref(false)
const noMore = ref(false)

// 从 localStorage 加载缓存的推荐
const loadFromCache = () => {
  const cached = localStorage.getItem('recommend_cache')
  if (cached) {
    try {
      const { list, timestamp } = JSON.parse(cached)
      // 缓存 30 分钟内有效
      if (Date.now() - timestamp < 30 * 60 * 1000) {
        recommendList.value = list
        return true
      }
    } catch (e) {
      console.error('缓存解析失败:', e)
    }
  }
  return false
}

// 保存推荐到 localStorage
const saveToCache = () => {
  localStorage.setItem('recommend_cache', JSON.stringify({
    list: recommendList.value,
    timestamp: Date.now()
  }))
}

// 获取推荐
const fetchRecommend = async (isLoadMore = false) => {
  if (!isLoggedIn.value) return
  
  // 如果不是加载更多，先尝试读缓存
  if (!isLoadMore && recommendList.value.length > 0) {
    return // 已有数据，不重复请求
  }
  
  if (isLoadMore) {
    loadingMore.value = true
  } else {
    loading.value = true
  }
  
  try {
    const res = await getRecommend()
    if (res.code === 200) {
      const newItems = res.data.items || []
      
      if (newItems.length === 0) {
        noMore.value = true
      } else {
        if (isLoadMore) {
          // 加载更多：追加到列表
          const existingIds = new Set(recommendList.value.map(item => item.id))
          const filteredItems = newItems.filter(item => !existingIds.has(item.id))
          
          if (filteredItems.length === 0) {
            noMore.value = true
          } else {
            recommendList.value.push(...filteredItems)
          }
        } else {
          // 首次加载：直接赋值
          recommendList.value = newItems
        }
        
        // 保存缓存
        saveToCache()
      }
    }
  } catch (error) {
    console.error('获取推荐失败:', error)
  } finally {
    loading.value = false
    loadingMore.value = false
  }
}

// 上滑加载更多
const handleScroll = () => {
  if (loadingMore.value || noMore.value) return
  
  const scrollTop = window.scrollY || document.documentElement.scrollTop
  const windowHeight = window.innerHeight
  const documentHeight = document.documentElement.scrollHeight
  
  // 距离底部 100px 时触发加载
  if (scrollTop + windowHeight >= documentHeight - 100) {
    fetchRecommend(true)
  }
}

const goToLogin = () => {
  router.push('/login')
}

onMounted(() => {
  // 先尝试加载缓存
  const hasCache = loadFromCache()
  
  // 如果没有缓存，请求数据
  if (!hasCache) {
    fetchRecommend()
  }
  
  // 添加滚动监听
  window.addEventListener('scroll', handleScroll)
})

onBeforeUnmount(() => {
  // 移除滚动监听
  window.removeEventListener('scroll', handleScroll)
})
</script>

<style scoped>
.recommend-page {
  padding-top: 46px;
  padding-bottom: 50px;
  background-color: #f7f8fa;
  min-height: 100vh;
}

.recommend-content {
  padding: 12px;
}

.loading-state {
  text-align: center;
  padding: 60px 0;
}

.spinner {
  width: 32px;
  height: 32px;
  border: 3px solid #f3f3f3;
  border-top: 3px solid #1989fa;
  border-radius: 50%;
  animation: spin 1s linear infinite;
  margin: 0 auto 12px;
}

@keyframes spin {
  0% { transform: rotate(0deg); }
  100% { transform: rotate(360deg); }
}

.empty-state {
  text-align: center;
  padding: 60px 0;
  color: #969799;
}

.empty-box {
  text-align: center;
  padding: 60px 0;
  color: #969799;
}

.login-btn {
  margin-top: 16px;
  padding: 8px 24px;
  background: #1989fa;
  color: #fff;
  border: none;
  border-radius: 4px;
  cursor: pointer;
}

.login-tip {
  padding: 40px 0;
}

.recommend-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.loading-more {
  text-align: center;
  padding: 20px 0;
}

.spinner-small {
  width: 20px;
  height: 20px;
  border: 2px solid #f3f3f3;
  border-top: 2px solid #1989fa;
  border-radius: 50%;
  animation: spin 1s linear infinite;
  margin: 0 auto 8px;
}

.no-more {
  text-align: center;
  padding: 20px 0;
  color: #969799;
  font-size: 13px;
}
</style>