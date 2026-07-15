"""
用户兴趣画像分析脚本

遍历所有用户，根据历史浏览和收藏的新闻标题，调用 LLM 提取兴趣标签，
并持久化到 user_interest 表。

用法：
    cd 项目根目录
    python scripts/analyze_interest.py
"""

import sys
import asyncio
import logging
from pathlib import Path

# 将项目根目录添加到 sys.path，确保能导入项目模块
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import select, text
from config.db_conf import AsyncSessionLocal
from models.users import User
from models.history import History
from models.favorite import Favorite
from models.news import News
from models.user_interest import UserInterest
from ai.llm_client import chat_with_qwen

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# 每个用户获取的历史记录数量
HISTORY_LIMIT = 20
# 每个用户获取的收藏记录数量
FAVORITE_LIMIT = 10
# 最大兴趣标签数量
MAX_TAGS = 5


async def get_user_titles(session, user_id: int) -> str:
    """
    获取指定用户的浏览历史和收藏新闻标题，拼接为一个字符串。

    Args:
        session: 数据库异步会话。
        user_id: 用户 ID。

    Returns:
        换行符分隔的新闻标题字符串。如果用户无行为数据，返回空字符串。
    """
    titles: list[str] = []

    # 查询浏览历史中的新闻标题（JOIN news 表）
    history_query = (
        select(News.title)
        .join(History, History.news_id == News.id)
        .where(History.user_id == user_id)
        .order_by(History.view_time.desc())
        .limit(HISTORY_LIMIT)
    )
    history_result = await session.execute(history_query)
    for (title,) in history_result.all():
        if title:
            titles.append(title)

    # 查询收藏中的新闻标题（JOIN news 表）
    favorite_query = (
        select(News.title)
        .join(Favorite, Favorite.news_id == News.id)
        .where(Favorite.user_id == user_id)
        .order_by(Favorite.created_at.desc())
        .limit(FAVORITE_LIMIT)
    )
    favorite_result = await session.execute(favorite_query)
    # 去重：收藏中可能包含已浏览过的标题
    existing = set(titles)
    for (title,) in favorite_result.all():
        if title and title not in existing:
            titles.append(title)
            existing.add(title)

    return "\n".join(titles)


async def extract_tags_via_llm(titles_text: str) -> str:
    """
    调用 LLM 从标题列表中提取兴趣标签。

    Args:
        titles_text: 换行符分隔的新闻标题。

    Returns:
        逗号分隔的兴趣标签字符串，如 "人工智能,量子计算,新能源汽车"。
        如果 LLM 调用失败，返回空字符串。
    """
    prompt = (
        f"根据以下用户浏览的新闻标题，提取最多{MAX_TAGS}个兴趣标签，"
        f"用逗号分隔，只返回标签：\n{titles_text}"
    )
    messages = [
        {"role": "system", "content": "你是一个用户画像分析助手。只返回标签，不要解释。"},
        {"role": "user", "content": prompt},
    ]

    result = await chat_with_qwen(messages)

    # 如果 LLM 失败，返回空
    if result == "服务繁忙，请稍后重试":
        logger.warning("LLM 调用失败，标签为空")
        return ""

    # 清理：去掉多余空格和引号
    result = result.strip().strip('"').strip("'").strip("。")
    return result


async def upsert_user_interest(session, user_id: int, tags: str) -> None:
    """
    插入或更新用户的兴趣标签。

    使用 MySQL INSERT ... ON DUPLICATE KEY UPDATE 实现 upsert。

    Args:
        session: 数据库异步会话。
        user_id: 用户 ID。
        tags: 兴趣标签字符串。
    """
    # 先查询是否存在
    query = select(UserInterest).where(UserInterest.user_id == user_id)
    result = await session.execute(query)
    existing = result.scalar_one_or_none()

    if existing:
        existing.tags = tags
        await session.commit()
    else:
        interest = UserInterest(user_id=user_id, tags=tags)
        session.add(interest)
        await session.commit()


async def analyze_all_users():
    """遍历所有用户，分析兴趣画像并持久化。"""
    logger.info("=== 开始用户兴趣画像分析 ===")

    # 获取所有用户 ID
    async with AsyncSessionLocal() as session:
        user_query = select(User.id)
        user_result = await session.execute(user_query)
        user_ids = [row[0] for row in user_result.all()]

    total_users = len(user_ids)
    logger.info(f"共发现 {total_users} 个用户")

    success_count = 0
    skip_count = 0
    fail_count = 0

    for i, user_id in enumerate(user_ids):
        try:
            async with AsyncSessionLocal() as session:
                # Step 1: 收集用户行为标题
                titles_text = await get_user_titles(session, user_id)

                if not titles_text.strip():
                    logger.info(f"[{i + 1}/{total_users}] 用户 {user_id}: 无行为数据，跳过")
                    skip_count += 1
                    continue

                # Step 2: 调 LLM 提取标签
                tags = await extract_tags_via_llm(titles_text)

                if not tags:
                    logger.warning(f"[{i + 1}/{total_users}] 用户 {user_id}: 标签提取为空")
                    fail_count += 1
                    continue

                # Step 3: 持久化到 user_interest 表
                await upsert_user_interest(session, user_id, tags)

                success_count += 1
                logger.info(
                    f"[{i + 1}/{total_users}] 用户 {user_id}: 标签 → {tags}"
                )

                # 每处理一批后短暂休眠，避免 LLM API 限流
                if (i + 1) % 5 == 0:
                    logger.info("休眠 1 秒...")
                    await asyncio.sleep(1)

        except Exception as e:
            logger.error(f"[{i + 1}/{total_users}] 用户 {user_id} 分析失败: {e}")
            fail_count += 1

    logger.info(
        f"=== 分析完成！成功: {success_count}, 跳过(无数据): {skip_count}, "
        f"失败: {fail_count}, 总计: {total_users} ==="
    )


if __name__ == "__main__":
    asyncio.run(analyze_all_users())
