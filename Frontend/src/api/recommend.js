import { apiConfig } from '../config/api'

/**
 * 获取个性化推荐新闻
 * POST /api/ai/recommend
 */
export async function getRecommend() {
  const userStr = localStorage.getItem('user')
  const user = userStr ? JSON.parse(userStr) : {}
  const token = user.token || ''

  if (!token) {
    throw new Error('请先登录')
  }

  const response = await fetch(`${apiConfig.baseURL}/api/ai/recommend`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': token
    }
  })

  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(error.message || `HTTP error! status: ${response.status}`)
  }

  return response.json()
}