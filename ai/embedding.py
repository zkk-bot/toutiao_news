"""
阿里云文本嵌入（Embedding）模块

调用阿里云 DashScope text-embedding-v3 API，将文本转换为向量表示。
"""

import logging
import httpx
from config.db_conf import   QWEN_API_KEY,QWEN_BASE_URL, EMBEDDING_MODEL

# 获取当前模块的日志记录器
logger = logging.getLogger(__name__)

# 文本最大字符数限制（超出部分截断）
MAX_TEXT_LENGTH = 8000
# 请求超时时间（秒）
REQUEST_TIMEOUT = 30


async def get_embedding(text: str) -> list[float]:
    """
    调用阿里云 text-embedding-v3 API，获取文本的向量表示。

    Args:
        text: 待向量化的文本内容，超过 8000 字符将自动截断。

    Returns:
        向量列表（list[float]），如果调用失败则返回空列表。
    """
    # 截断过长文本，防止超出 API 限制
    if len(text) > MAX_TEXT_LENGTH:
        text = text[:MAX_TEXT_LENGTH]
        logger.warning(f"文本过长，已截断至 {MAX_TEXT_LENGTH} 字符")

    # 构建请求 URL
    url = f"{QWEN_BASE_URL}/embeddings"

    # 构建请求头
    headers = {
        "Authorization": f"Bearer {QWEN_API_KEY}",
        "Content-Type": "application/json",
    }

    # 构建请求体
    payload = {
        "model": EMBEDDING_MODEL,
        "input": text,
    }

    try:
        # 使用 httpx 异步客户端发送请求
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            response = await client.post(url, json=payload, headers=headers)

        # 检查 HTTP 状态码
        if response.status_code == 200:
            data = response.json()
            # 从响应中提取 embedding 向量
            embedding = data.get("data", [{}])[0].get("embedding", [])
            logger.info(f"成功获取 embedding，向量维度: {len(embedding)}")
            return embedding
        else:
            logger.error(f"Embedding API 返回错误状态码 {response.status_code}: {response.text}")
            return []

    except httpx.TimeoutException:
        logger.error("Embedding API 请求超时")
        return []
    except httpx.RequestError as e:
        logger.error(f"Embedding API 请求异常: {e}")
        return []
    except Exception as e:
        logger.error(f"获取 embedding 时发生未知错误: {e}")
        return []
