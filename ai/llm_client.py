"""
阿里云通义千问 LLM 对话模块

调用阿里云 DashScope qwen3-max-preview API，实现大模型对话生成。
"""

import logging
import httpx
from config.db_conf import QWEN_API_KEY, QWEN_BASE_URL, QWEN_MODEL

# 获取当前模块的日志记录器
logger = logging.getLogger(__name__)

# 请求超时时间（秒），LLM 推理耗时较长，设置 60 秒
REQUEST_TIMEOUT = 60

# API 调用失败时的默认回复
FALLBACK_MESSAGE = "服务繁忙，请稍后重试"


async def chat_with_qwen(messages: list[dict]) -> str:
    """
    调用阿里云通义千问大模型进行对话生成。

    Args:
        messages: 对话消息列表，格式为 [{"role": "system"|"user"|"assistant", "content": "..."}]。

    Returns:
        str: 模型生成的回复文本。如果调用失败，返回 "服务繁忙，请稍后重试"。
    """
    # 构建请求 URL（兼容 OpenAI 格式的 chat completions 端点）
    url = f"{QWEN_BASE_URL}/chat/completions"

    # 构建请求头
    headers = {
        "Authorization": f"Bearer {QWEN_API_KEY}",
        "Content-Type": "application/json",
    }

    # 构建请求体
    payload = {
        "model": QWEN_MODEL,
        "messages": messages,
        "temperature": 0.7,  # 控制生成随机性
        "max_tokens": 2000,  # 限制最大输出长度
    }

    try:
        # 使用 httpx 异步客户端发送请求
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            response = await client.post(url, json=payload, headers=headers)

        # 检查 HTTP 状态码
        if response.status_code == 200:
            data = response.json()
            # 从响应中提取模型回复内容
            answer = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            logger.info(f"LLM 调用成功，回复长度: {len(answer)}")
            return answer
        else:
            logger.error(f"LLM API 返回错误状态码 {response.status_code}: {response.text}")
            return FALLBACK_MESSAGE

    except httpx.TimeoutException:
        logger.error("LLM API 请求超时")
        return FALLBACK_MESSAGE
    except httpx.RequestError as e:
        logger.error(f"LLM API 请求异常: {e}")
        return FALLBACK_MESSAGE
    except Exception as e:
        logger.error(f"调用 LLM 时发生未知错误: {e}")
        return FALLBACK_MESSAGE
