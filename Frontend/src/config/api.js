/**
 * API配置文件
 * 包含API基础URL和AI问答功能所需的API参数
 */

// API基础URL配置
export const apiConfig = {
  // 后端API基础URL
  baseURL: 'http://127.0.0.1:8000',
}

// AI聊天配置（改为调后端接口）
export const aiChatConfig = {
  // 后端AI问答接口
  apiEndpoint: 'http://127.0.0.1:8000/api/ai/chat',

  // 不需要API Key，由后端处理
  apiKey: null,

  // 不需要指定模型，由后端处理
  model: null
}