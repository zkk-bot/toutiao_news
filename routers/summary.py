"""
新闻摘要接口模块

对长新闻内容调用大模型生成三句话摘要，支持内存缓存避免重复调用 LLM。
"""

import logging
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config.db_conf import get_db
from models.users import User
from models.news import News
from utils.auth import get_current_user
from utils.response import success_response
from ai.llm_client import chat_with_qwen

# 获取当前模块的日志记录器
logger = logging.getLogger(__name__)

# 创建路由实例
router = APIRouter(prefix="/api/ai", tags=["summary"])

# 模块级摘要缓存：键为 news_id，值为摘要字符串
# 服务重启后自动清空，避免过期数据
_summary_cache: dict[int, str] = {}

# 原文过短时的阈值（字符数），短于此值直接返回原文
SHORT_CONTENT_THRESHOLD = 200
# 送入 LLM 的 content 最大字符数
MAX_CONTENT_LENGTH = 2000
# LLM 失败时截取原文的前 N 个字符作为降级摘要
FALLBACK_PREVIEW_LENGTH = 100


class SummaryRequest(BaseModel):
    """新闻摘要请求体"""
    news_id: int = Field(..., description="新闻 ID", gt=0)


async def _get_news_content(db: AsyncSession, news_id: int) -> str | None:
    """
    查询新闻正文内容。

    Args:
        db: 数据库异步会话。
        news_id: 新闻 ID。

    Returns:
        新闻 content 字段内容，如果新闻不存在则返回 None。
    """
    query = select(News.content).where(News.id == news_id)
    result = await db.execute(query)
    row = result.one_or_none()
    return row[0] if row else None


def _build_summary_prompt(content: str) -> list[dict]:
    """
    构建摘要生成的对话消息。

    Args:
        content: 截断后的新闻正文。

    Returns:
        符合 chat_with_qwen 参数格式的消息列表。
    """
    system_prompt = (
        "你是一个专业的新闻编辑。请用3句话总结以下新闻内容，"
        "包含核心事件和关键数据，不超过100字。"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"请总结以下新闻：\n{content}"},
    ]


@router.post("/summary")
async def ai_summary(
    request: SummaryRequest,
    user: User = Depends(get_current_user),  # 验证 Token
    db: AsyncSession = Depends(get_db),       # 数据库会话
):
    """
    新闻摘要接口 —— 调用大模型生成三句话摘要。

    流程：
        1. 接收 news_id。
        2. 查 news 表 content 字段。
        3. 如果 news_id 不存在 → 返回 404。
        4. 如果原文 < 200 字 → 直接返回原文作为摘要。
        5. 截断 content 到 2000 字。
        6. 检查模块级缓存 _summary_cache，命中则直接返回。
        7. 组装 Prompt → chat_with_qwen 生成摘要。
        8. 存入缓存。
        9. 返回统一格式 JSON 响应。

    Request Body:
        {"news_id": 123}

    Response:
        {
            "code": 200,
            "message": "success",
            "data": {
                "news_id": 123,
                "summary": "三句话摘要..."
            }
        }
    """
    news_id = request.news_id
    logger.info(f"用户 {user.id} 请求新闻 {news_id} 摘要")

    # Step 1: 查新闻内容
    content = await _get_news_content(db, news_id)
    if content is None:
        raise HTTPException(status_code=404, detail="新闻不存在")

    # Step 2: 过短内容直接返回原文，无需调 LLM
    if len(content) < SHORT_CONTENT_THRESHOLD:
        logger.info(f"新闻 {news_id} 原文仅 {len(content)} 字，直接返回")
        return success_response(
            message="success",
            data={"news_id": news_id, "summary": content},
        )

    # Step 3: 检查缓存
    if news_id in _summary_cache:
        logger.info(f"新闻 {news_id} 命中缓存，直接返回")
        return success_response(
            message="success",
            data={"news_id": news_id, "summary": _summary_cache[news_id]},
        )

    # Step 4: 截断长文本
    truncated = content[:MAX_CONTENT_LENGTH]
    if len(content) > MAX_CONTENT_LENGTH:
        logger.info(f"新闻 {news_id} 原文 {len(content)} 字，已截断至 {MAX_CONTENT_LENGTH} 字")

    # Step 5: 调用 LLM 生成摘要
    messages = _build_summary_prompt(truncated)
    summary = await chat_with_qwen(messages)

    # Step 6: LLM 调用失败时降级处理
    if summary == "服务繁忙，请稍后重试":
        logger.warning(f"新闻 {news_id} LLM 摘要生成失败，返回原文前 {FALLBACK_PREVIEW_LENGTH} 字")
        fallback = content[:FALLBACK_PREVIEW_LENGTH]
        return success_response(
            message="success",
            data={"news_id": news_id, "summary": fallback},
        )

    # Step 7: 存入缓存
    _summary_cache[news_id] = summary
    logger.info(f"新闻 {news_id} 摘要已缓存，当前缓存数量: {len(_summary_cache)}")

    # Step 8: 返回结果
    return success_response(
        message="success",
        data={"news_id": news_id, "summary": summary},
    )
