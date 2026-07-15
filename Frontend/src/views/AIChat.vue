<template>
  <div class="ai-chat-container">
    <van-nav-bar title="AI问答" fixed>
      <template #right>
        <van-button size="small" type="default" @click="clearChat">清空</van-button>
      </template>
    </van-nav-bar>

    <div class="chat-content">
      <div class="messages-container" ref="messagesContainer">
        <div
          v-for="(message, index) in messages"
          :key="index"
          :class="['message', message.role === 'user' ? 'user-message' : 'ai-message']"
        >
          <div class="message-content">
            <div v-if="message.role === 'assistant' && message.content === ''" class="typing-indicator">
              <span></span>
              <span></span>
              <span></span>
            </div>
            <div v-else v-html="formatMessage(message.content)"></div>
          </div>
        </div>
      </div>

      <div class="input-container">
        <van-field
          v-model="userInput"
          rows="1"
          autosize
          type="textarea"
          placeholder="请输入问题..."
          class="chat-input"
          @keypress.enter.prevent="sendMessage"
        />
        <van-button
          type="primary"
          class="send-button"
          :disabled="isLoading || !userInput.trim()"
          @click="sendMessage"
        >
          发送
        </van-button>
      </div>
    </div>

    <tab-bar />
  </div>
</template>

<script setup>
import { ref, onMounted, nextTick, watch } from 'vue';
import TabBar from '../components/TabBar.vue';
import { showToast } from 'vant';
import * as marked from 'marked';
import DOMPurify from 'dompurify';
import { aiChatConfig } from '../config/api';

// ==================== 用户隔离 ====================

/**
 * 获取当前登录用户的唯一标识
 * 从 user.userInfo.id 获取，兼容不同字段名
 */
const getUserId = () => {
  const userStr = localStorage.getItem('user');
  const user = userStr ? JSON.parse(userStr) : {};

  // 优先从 userInfo.id 获取（实际字段）
  if (user.userInfo && user.userInfo.id) {
    return user.userInfo.id;
  }

  // 兼容其他可能的字段名
  return user.userId || user.id || user.user_id || 'anonymous';
};

/**
 * 获取当前用户的 localStorage key
 * 每个用户有独立的 key，实现数据隔离
 */
const getStorageKey = (suffix) => {
  const userId = getUserId();
  return `${suffix}_${userId}`;
};

// ==================== 状态初始化 ====================

const userId = getUserId();

// 从 localStorage 加载当前用户的聊天记录
const savedMessages = localStorage.getItem(getStorageKey('chat_messages'));
const initialMessages = savedMessages ? JSON.parse(savedMessages) : [
  { role: 'assistant', content: '你好！我是AI助手，有什么可以帮助你的吗？' }
];

// 从 localStorage 加载当前用户的 session_id
const savedSessionId = localStorage.getItem(getStorageKey('chat_session_id'));

// 聊天消息列表
const messages = ref(initialMessages);
const userInput = ref('');
const messagesContainer = ref(null);
const isLoading = ref(false);

// 会话ID（多轮对话用，按用户隔离）
const sessionId = ref(savedSessionId || null);

// ==================== 方法 ====================

/**
 * 格式化消息内容（支持Markdown渲染）
 */
const formatMessage = (content) => {
  if (!content) return '';
  return DOMPurify.sanitize(marked.parse(content));
};

/**
 * 保存聊天记录到 localStorage（按用户隔离）
 */
const saveToLocal = () => {
  const messagesKey = getStorageKey('chat_messages');
  const sessionKey = getStorageKey('chat_session_id');

  localStorage.setItem(messagesKey, JSON.stringify(messages.value));
  localStorage.setItem(sessionKey, sessionId.value || '');
};

/**
 * 发送消息
 */
const sendMessage = async () => {
  if (!userInput.value.trim() || isLoading.value) return;

  // 获取当前用户 token
  const userStr = localStorage.getItem('user');
  const user = userStr ? JSON.parse(userStr) : {};
  const token = user.token || '';

  if (!token) {
    showToast('请先登录');
    return;
  }

  // 添加用户消息
  const userMessage = userInput.value.trim();
  messages.value.push({ role: 'user', content: userMessage });
  userInput.value = '';

  // 添加AI消息占位
  messages.value.push({ role: 'assistant', content: '' });

  // 滚动到底部
  await nextTick();
  scrollToBottom();

  // 发送请求
  isLoading.value = true;
  try {
    await fetchAIResponse(userMessage, token);
  } catch (error) {
    console.error('Error fetching AI response:', error);
    messages.value[messages.value.length - 1].content = `发生错误: ${error.message || '请检查网络连接'}`;
  } finally {
    isLoading.value = false;
    await nextTick();
    scrollToBottom();
  }
};

/**
 * 获取AI响应（调后端接口）
 */
const fetchAIResponse = async (userMessage, token) => {
  try {
    const response = await fetch(aiChatConfig.apiEndpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': token
      },
      body: JSON.stringify({
        session_id: sessionId.value,
        question: userMessage
      })
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.message || `HTTP error! status: ${response.status}`);
    }

    const data = await response.json();

    if (data.code !== 200) {
      // 处理无权访问会话的情况
      if (data.code === 403) {
        // session 不属于当前用户，重置会话
        sessionId.value = null;
        localStorage.removeItem(getStorageKey('chat_session_id'));
        throw new Error('会话已过期，请重新提问');
      }
      throw new Error(data.message || '请求失败');
    }

    // 保存 session_id
    sessionId.value = data.data.session_id;

    // 更新AI消息
    messages.value[messages.value.length - 1].content = data.data.answer;

    // 保存到 localStorage（按用户隔离）
    saveToLocal();

    // 如果有引用来源，追加显示
    if (data.data.sources && data.data.sources.length > 0) {
      const sourcesText = '\n\n**参考来源：**\n' +
        data.data.sources.map(s => `• ${s.title}`).join('\n');
      messages.value[messages.value.length - 1].content += sourcesText;
      saveToLocal(); // 再次保存
    }

    await nextTick();
    scrollToBottom();

  } catch (error) {
    console.error('Fetch error:', error);
    throw error;
  }
};

/**
 * 清空当前用户的对话
 */
const clearChat = () => {
  messages.value = [{ role: 'assistant', content: '你好！我是AI助手，有什么可以帮助你的吗？' }];
  sessionId.value = null;

  // 只清除当前用户的数据
  localStorage.removeItem(getStorageKey('chat_messages'));
  localStorage.removeItem(getStorageKey('chat_session_id'));

  showToast('对话已清空');
};

/**
 * 滚动到底部
 */
const scrollToBottom = () => {
  if (messagesContainer.value) {
    messagesContainer.value.scrollTop = messagesContainer.value.scrollHeight;
  }
};

// ==================== 生命周期 ====================

// 监听消息变化，自动滚动
watch(messages, () => {
  nextTick(scrollToBottom);
}, { deep: true });

// 组件挂载时
onMounted(() => {
  // 检查当前用户是否变化（如果用户重新登录了）
  const currentUserId = getUserId();
  const savedUserId = localStorage.getItem('chat_last_user_id');

  if (savedUserId && savedUserId !== currentUserId) {
    // 用户切换了，重新加载新用户的数据
    const newMessages = localStorage.getItem(getStorageKey('chat_messages'));
    const newSessionId = localStorage.getItem(getStorageKey('chat_session_id'));

    if (newMessages) {
      messages.value = JSON.parse(newMessages);
    } else {
      messages.value = [{ role: 'assistant', content: '你好！我是AI助手，有什么可以帮助你的吗？' }];
    }

    sessionId.value = newSessionId || null;
  }

  // 保存当前用户ID
  localStorage.setItem('chat_last_user_id', currentUserId);

  scrollToBottom();
});
</script>

<style scoped>
.ai-chat-container {
  display: flex;
  flex-direction: column;
  height: 100vh;
  padding-top: 46px;
  padding-bottom: 50px;
  box-sizing: border-box;
}

.chat-content {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.messages-container {
  flex: 1;
  overflow-y: auto;
  padding: 10px;
}

.message {
  margin-bottom: 10px;
  max-width: 80%;
}

.user-message {
  margin-left: auto;
}

.ai-message {
  margin-right: auto;
}

.message-content {
  padding: 10px;
  border-radius: 10px;
  word-break: break-word;
}

.user-message .message-content {
  background-color: #007aff;
  color: white;
}

.ai-message .message-content {
  background-color: #f2f2f2;
  color: #333;
}

.input-container {
  display: flex;
  padding: 10px;
  border-top: 1px solid #eee;
  background-color: #fff;
}

.chat-input {
  flex: 1;
  margin-right: 10px;
}

.send-button {
  align-self: flex-end;
}

/* Markdown 样式 */
.message-content pre {
  background-color: #f8f8f8;
  padding: 10px;
  border-radius: 5px;
  overflow-x: auto;
}

.message-content code {
  background-color: rgba(0, 0, 0, 0.05);
  padding: 2px 4px;
  border-radius: 3px;
}

.message-content img {
  max-width: 100%;
}

/* 打字指示器 */
.typing-indicator {
  display: flex;
  padding: 5px;
}

.typing-indicator span {
  height: 8px;
  width: 8px;
  background-color: #999;
  border-radius: 50%;
  margin: 0 2px;
  display: inline-block;
  animation: bounce 1.5s infinite ease-in-out;
}

.typing-indicator span:nth-child(2) {
  animation-delay: 0.2s;
}

.typing-indicator span:nth-child(3) {
  animation-delay: 0.4s;
}

@keyframes bounce {
  0%, 60%, 100% {
    transform: translateY(0);
  }
  30% {
    transform: translateY(-5px);
  }
}

/* Markdown样式 */
:deep(pre) {
  background-color: #f0f0f0;
  padding: 10px;
  border-radius: 4px;
  overflow-x: auto;
}

:deep(code) {
  font-family: monospace;
  background-color: #f0f0f0;
  padding: 2px 4px;
  border-radius: 4px;
}

:deep(p) {
  margin: 8px 0;
}

:deep(ul), :deep(ol) {
  padding-left: 20px;
}

:deep(a) {
  color: #1989fa;
  text-decoration: none;
}
</style>