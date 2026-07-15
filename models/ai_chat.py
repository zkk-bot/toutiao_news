"""
AI 聊天记录与会话模型

ai_chat: 存储每轮对话的消息记录
ai_chat_sessions: 存储会话元信息，用于权限隔离
"""

import uuid
from datetime import datetime
from sqlalchemy import Index, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from models.users import User


class Base(DeclarativeBase):
    pass


class AiChat(Base):
    """
    AI 聊天记录表 ORM 模型

    每轮对话保存一条记录：用户消息 + AI 回复。
    通过 session_id 关联到同一会话，支持多轮对话上下文。
    """
    __tablename__ = "ai_chat"

    __table_args__ = (
        Index("idx_ai_chat_session_id", "session_id"),
        Index("idx_ai_chat_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, comment="自增主键")
    session_id: Mapped[str] = mapped_column(
        String(36), nullable=False, comment="会话唯一标识，UUID 格式"
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey(User.id), nullable=False, comment="用户 ID"
    )
    message: Mapped[str] = mapped_column(Text, nullable=False, comment="用户消息")
    response: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="AI 回复内容")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="消息创建时间"
    )

    def __repr__(self):
        return (
            f"<AiChat(id={self.id}, session_id='{self.session_id}', "
            f"user_id={self.user_id})>"
        )


class AiChatSession(Base):
    """
    AI 聊天会话表 ORM 模型

    每个会话由一个 session_id 标识，关联到创建该会话的用户。
    用于 session_id 的权限校验：确保用户只能访问自己的会话。
    """
    __tablename__ = "ai_chat_sessions"

    __table_args__ = (
        Index("idx_ai_chat_sessions_user_id", "user_id"),
    )

    session_id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()), comment="会话唯一标识"
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey(User.id), nullable=False, comment="用户 ID"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="会话创建时间"
    )

    def __repr__(self):
        return (
            f"<AiChatSession(session_id='{self.session_id}', "
            f"user_id={self.user_id})>"
        )
