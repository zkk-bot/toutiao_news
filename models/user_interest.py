"""
用户兴趣画像 ORM 模型

user_interest: 存储每个用户的兴趣标签（逗号分隔），由 analyze_interest.py 脚本生成。
"""

from datetime import datetime
from sqlalchemy import Index, Integer, String, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from models.users import User


class Base(DeclarativeBase):
    pass


class UserInterest(Base):
    """
    用户兴趣标签表 ORM 模型

    一个用户一条记录，tags 为逗号分隔的兴趣标签字符串。
    通过定时运行 analyze_interest.py 更新。
    """
    __tablename__ = "user_interest"

    __table_args__ = (
        UniqueConstraint("user_id", name="user_id_UNIQUE"),
        Index("idx_user_interest_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, comment="自增主键")
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey(User.id), nullable=False, comment="用户 ID"
    )
    tags: Mapped[str] = mapped_column(
        String(255), nullable=False, default="", comment="兴趣标签，逗号分隔"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间"
    )

    def __repr__(self):
        return f"<UserInterest(id={self.id}, user_id={self.user_id}, tags='{self.tags}')>"
