"""
AI 问答接口模块（支持多轮对话）

提供基于 RAG（检索增强生成）的 AI 问答能力，支持 session_id 实现多轮对话。
流程：用户问题 → 向量化 → 检索相关新闻 → 加载历史上下文 → LLM 生成回答 → 持久化。
"""

import uuid
import logging
from typing import Optional
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from config.db_conf import get_db
from models.users import User
from models.ai_chat import AiChat, AiChatSession
from utils.auth import get_current_user
from utils.response import success_response
from ai.embedding import get_embedding
from ai.llm_client import chat_with_qwen
from ai.vector_store import NewsVectorStore

# 获取当前模块的日志记录器
logger = logging.getLogger(__name__)

# 创建路由实例
router = APIRouter(prefix="/api/ai", tags=["ai"])

# 全局向量存储实例（模块加载时初始化一次）
vector_store = NewsVectorStore()

# 检索返回的新闻条数
TOP_K = 5
# 上下文历史最大消息条数（≈ 5 轮对话）
MAX_HISTORY_MESSAGES = 10


# ==================== 请求/响应模型 ====================


class ChatRequest(BaseModel):
    """AI 问答请求体"""
    session_id: Optional[str] = Field(
        None, description="会话 ID，首次对话不传或传 null，后续对话传入上次返回的 session_id"
    )
    question: str = Field(..., description="用户提问内容", min_length=1, max_length=2000)


class SourceItem(BaseModel):
    """检索到的新闻来源信息"""
    id: int = Field(..., description="新闻 ID")
    title: str = Field(..., description="新闻标题")


# ==================== 数据库操作 ====================


async def _upsert_session(db: AsyncSession, session_id: str, user_id: int) -> None:
    """
    创建或更新会话记录。已存在则忽略（ON DUPLICATE KEY 语义由 ORM 实现）。

    Args:
        db: 数据库异步会话。
        session_id: 会话唯一标识。
        user_id: 用户 ID。
    """
    # 先检查是否已存在
    existing = await db.get(AiChatSession, session_id)
    if existing:
        return  # 已存在，无需重复插入
    session = AiChatSession(session_id=session_id, user_id=user_id)
    db.add(session)
    await db.commit()
    logger.info(f"创建新会话: session_id={session_id}, user_id={user_id}")


async def _validate_session(db: AsyncSession, session_id: str, user_id: int) -> bool:
    """
    验证 session_id 是否属于当前用户。

    Args:
        db: 数据库异步会话。
        session_id: 待验证的会话 ID。
        user_id: 当前用户 ID。

    Returns:
        True 表示会话属于当前用户，False 表示不属于或不存在。
    """
    session = await db.get(AiChatSession, session_id)
    if session is None:
        return False
    return session.user_id == user_id


async def _save_user_message(
    db: AsyncSession, session_id: str, user_id: int, message: str
) -> AiChat:
    """
    保存用户消息到 ai_chat 表，response 字段初始为空。

    Args:
        db: 数据库异步会话。
        session_id: 会话 ID。
        user_id: 用户 ID。
        message: 用户消息内容。

    Returns:
        新创建的 AiChat 记录。
    """
    chat = AiChat(session_id=session_id, user_id=user_id, message=message, response="")
    db.add(chat)
    await db.commit()
    await db.refresh(chat)
    return chat


async def _update_response(db: AsyncSession, chat_id: int, response: str) -> None:
    """
    更新 ai_chat 记录的 response 字段。

    Args:
        db: 数据库异步会话。
        chat_id: AiChat 记录的主键 ID。
        response: AI 生成的回复内容。
    """
    stmt = update(AiChat).where(AiChat.id == chat_id).values(response=response)
    await db.execute(stmt)
    await db.commit()


async def _get_session_history(
    db: AsyncSession, session_id: str
) -> list[AiChat]:
    """
    查询指定会话的最近 N 条历史记录，按创建时间降序。

    Args:
        db: 数据库异步会话。
        session_id: 会话 ID。

    Returns:
        历史记录列表，按 created_at 降序（最新的在前）。
    """
    stmt = (
        select(AiChat)
        .where(AiChat.session_id == session_id)
        .order_by(AiChat.created_at.desc())
        .limit(MAX_HISTORY_MESSAGES)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


# ==================== Prompt 构建 ====================


def _build_system_prompt() -> str:
    """构建系统角色提示词（不含 RAG 上下文）。"""
    return (
        "你是一个专业的新闻问答助手。我会从新闻数据库中检索与你问题相关的文章，"
        "并将这些检索结果提供给你。请严格依据这些从数据库检索到的新闻内容回答问题，"
        "不要编造信息。如果检索内容不足以回答问题，请如实告知。"
    )


def _build_rag_context(sources: list[dict]) -> str:
    """
    将检索到的新闻组装为 RAG 上下文文本。

    Args:
        sources: 检索到的新闻列表。

    Returns:
        格式化的参考新闻上下文字符串。
    """
    context_parts = []
    for i, source in enumerate(sources, start=1):
        context_parts.append(
            f"【参考新闻 {i}】标题：{source['title']}\n内容：{source['content_preview']}"
        )
    return "\n\n".join(context_parts)


def _build_messages(
    sources: list[dict],
    question: str,
    history: list[AiChat],
) -> list[dict]:
    """
    组装发送给 LLM 的完整 messages 列表。

    结构：
        [system] → 新闻助手角色设定
        [user]   → 历史消息 1（最早）
        [assistant] → 历史回复 1
        ...（最多 MAX_HISTORY_MESSAGES 条，即 5 轮）
        [user]   → RAG 新闻上下文 + 当前问题（最新）

    Args:
        sources: 向量检索到的新闻列表。
        question: 当前用户问题。
        history: 历史消息记录，按 created_at 降序（需反转为时间正序）。

    Returns:
        可直接传入 chat_with_qwen 的消息列表。
    """
    messages = []

    # 1) 系统角色提示词（不含 RAG 上下文，上下文放到当前轮 user 消息中）
    messages.append({"role": "system", "content": _build_system_prompt()})

    # 2) 历史对话：反转列表为时间正序（最早在前），交替插入 user / assistant
    # history 按 created_at DESC 返回，反转为 ASC 后 user 和 assistant 自然配对
    for chat in reversed(history):
        # 只添加有实质内容的消息
        if chat.message:
            messages.append({"role": "user", "content": chat.message})
        if chat.response:
            messages.append({"role": "assistant", "content": chat.response})

    # 3) 当前轮：RAG 上下文 + 用户问题
    rag_context = _build_rag_context(sources)
    current_message = (
        f"【从数据库检索到的相关新闻】\n{rag_context}\n\n"
        f"【用户问题】{question}\n\n"
        f"请基于以上从数据库检索到的新闻内容回答问题。"
    )
    messages.append({"role": "user", "content": current_message})

    return messages


# ==================== 接口 ====================


@router.post("/chat")
async def ai_chat(
    request: ChatRequest,
    user: User = Depends(get_current_user),  # 验证 Token，获取当前用户
    db: AsyncSession = Depends(get_db),       # 数据库会话
):
    """
    AI 问答接口 —— 支持多轮对话的 RAG 新闻智能问答。

    流程：
        1. 验证 Token 获取 user_id。
        2. session_id 为 null/空 → 生成新 UUID，创建会话。
        3. session_id 有效 → 验证是否属于当前用户（否则返回 403）。
        4. 保存用户问题到 ai_chat 表。
        5. 查询该 session 最近 10 条历史记录。
        6. 将用户问题向量化 → ChromaDB 检索 top 5。
        7. 构建 messages 列表：system + 历史 + RAG 上下文 + 当前问题。
        8. 调用 chat_with_qwen 生成回答。
        9. 更新 ai_chat 记录的 response 字段。
        10. 返回统一格式 JSON 响应（含 session_id）。

    Request Headers:
        Authorization: token值

    Request Body:
        {"session_id": "uuid 或 null", "question": "最近有什么科技新闻？"}

    Response:
        {
            "code": 200,
            "message": "success",
            "data": {
                "session_id": "uuid字符串",
                "answer": "回答内容",
                "sources": [{"id": 123, "title": "新闻标题"}]
            }
        }
    """
    question = request.question.strip()
    session_id = request.session_id

    # Step 1: 处理 session_id —— 新建或验证
    if not session_id:
        # 首次对话：生成新 session_id
        session_id = str(uuid.uuid4())
        await _upsert_session(db, session_id, user.id)
        logger.info(f"用户 {user.id} 新建会话: {session_id}")
    else:
        # 已有 session_id：验证权限
        is_valid = await _validate_session(db, session_id, user.id)
        if not is_valid:
            raise HTTPException(
                status_code=403,
                detail="无权访问此会话",
            )
        logger.info(f"用户 {user.id} 续接会话: {session_id}")

    logger.info(f"用户 {user.id} 会话 {session_id[:8]} 提问: {question}")

    # Step 2: 保存用户消息到数据库
    chat_record = await _save_user_message(db, session_id, user.id, question)

    # Step 3: 获取会话历史（最近 10 条，按时间降序）
    history = await _get_session_history(db, session_id)

    # Step 4: 向量化问题 + 检索相关新闻
    question_embedding = await get_embedding(question)
    if not question_embedding:
        logger.error(f"用户 {user.id} 问题向量化失败")
        return success_response(
            message="success",
            data={
                "session_id": session_id,
                "answer": "抱歉，处理您的问题时遇到错误，请稍后重试。",
                "sources": [],
            },
        )

    sources = vector_store.search(question_embedding, top_k=TOP_K)
    if not sources:
        logger.warning(f"用户 {user.id} 问题未检索到相关新闻: {question}")
        return success_response(
            message="success",
            data={
                "session_id": session_id,
                "answer": "抱歉，目前没有找到与您问题相关的新闻资讯。",
                "sources": [],
            },
        )

    # Step 5: 构建 messages（含历史上下文 + RAG 上下文）
    messages = _build_messages(sources, question, history)
    logger.info(
        f"用户 {user.id} 会话 {session_id[:8]} 消息列表: "
        f"{len(messages)} 条（含 {len(history)} 条历史）"
    )

    # Step 6: 调用大模型生成回答
    answer = await chat_with_qwen(messages)

    # Step 7: 更新数据库中的 response
    await _update_response(db, chat_record.id, answer)

    # Step 8: 构造来源信息
    source_items = [
        SourceItem(id=s["id"], title=s["title"]) for s in sources
    ]

    # Step 9: 返回统一格式响应（含 session_id 供后续对话使用）
    return success_response(
        message="success",
        data={
            "session_id": session_id,
            "answer": answer,
            "sources": source_items,
        },
    )
