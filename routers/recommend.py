"""
个性化推荐接口模块

基于用户历史浏览和收藏行为，通过兴趣向量语义匹配推荐相关新闻。
核心流程：用户行为提取 → 兴趣向量化 → 语义检索（排除已消费）→ 返回推荐。
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from config.db_conf import get_db
from models.users import User
from models.news import News
from utils.auth import get_current_user
from utils.response import success_response
from ai.embedding import get_embedding
from ai.vector_store import NewsVectorStore

# 获取当前模块的日志记录器
logger = logging.getLogger(__name__)

# 创建路由实例
router = APIRouter(prefix="/api/ai", tags=["recommend"])

# 全局向量存储实例
vector_store = NewsVectorStore()

# 历史记录获取数量
HISTORY_LIMIT = 10
# 收藏记录获取数量
FAVORITE_LIMIT = 5
# 向量检索初始数量
VECTOR_SEARCH_TOP_K = 10
# 最终推荐数量
RECOMMEND_COUNT = 10
# 兜底热门推荐数量
HOT_COUNT = 5


class RecommendItem(BaseModel):
    """单条推荐新闻"""
    id: int = Field(..., description="新闻 ID")
    title: str = Field(..., description="新闻标题")
    description: Optional[str] = Field(None, description="新闻简介")
    image: Optional[str] = Field(None, description="新闻图片 URL")
    reason: str = Field(..., description="推荐理由")


class RecommendResponse(BaseModel):
    """推荐响应数据"""
    items: list[RecommendItem] = Field(..., description="推荐新闻列表")
    total: int = Field(..., description="推荐总数")


async def _get_user_behavior(
    db: AsyncSession, user_id: int
) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """
    获取用户最近的行为数据：历史浏览 + 收藏记录。

    通过 JOIN news 表获取标题（history 和 favorite 表本身无 title 字段）。

    Args:
        db: 数据库异步会话。
        user_id: 用户 ID。

    Returns:
        (history_rows, favorite_rows) 元组。
        - history_rows: [(news_id, title), ...] 按 view_time 降序，最多 10 条。
        - favorite_rows: [(news_id, title), ...] 按 created_at 降序，最多 5 条。
    """
    # 查询最近 10 条浏览历史，JOIN news 获取标题
    history_sql = text("""
        SELECT n.id, n.title
        FROM history h
        JOIN news n ON h.news_id = n.id
        WHERE h.user_id = :user_id
        ORDER BY h.view_time DESC
        LIMIT :limit
    """)
    history_result = await db.execute(
        history_sql, {"user_id": user_id, "limit": HISTORY_LIMIT}
    )
    history_rows = [(row[0], row[1]) for row in history_result.all()]

    # 查询最近 5 条收藏，JOIN news 获取标题
    favorite_sql = text("""
        SELECT n.id, n.title
        FROM favorite f
        JOIN news n ON f.news_id = n.id
        WHERE f.user_id = :user_id
        ORDER BY f.created_at DESC
        LIMIT :limit
    """)
    favorite_result = await db.execute(
        favorite_sql, {"user_id": user_id, "limit": FAVORITE_LIMIT}
    )
    favorite_rows = [(row[0], row[1]) for row in favorite_result.all()]

    return history_rows, favorite_rows


def _collect_titles(history_rows, favorite_rows) -> str:
    """
    将历史和收藏中的新闻标题拼接为一个大字符串，用于生成用户兴趣向量。

    使用换行符分隔各标题，确保 embedding 能捕捉每条标题的语义。

    Args:
        history_rows: 历史记录列表 [(news_id, title), ...]。
        favorite_rows: 收藏记录列表 [(news_id, title), ...]。

    Returns:
        拼接后的标题字符串。
    """
    titles: list[str] = []
    for _, title in history_rows:
        titles.append(title)
    for _, title in favorite_rows:
        titles.append(title)
    return "\n".join(titles)


def _collect_exclude_ids(history_rows, favorite_rows) -> set[int]:
    """
    收集用户已消费的新闻 ID 集合（历史 + 收藏），用于推荐时排除。

    Args:
        history_rows: 历史记录列表 [(news_id, title), ...]。
        favorite_rows: 收藏记录列表 [(news_id, title), ...]。

    Returns:
        需要排除的新闻 ID 集合。
    """
    exclude: set[int] = set()
    for news_id, _ in history_rows:
        exclude.add(news_id)
    for news_id, _ in favorite_rows:
        exclude.add(news_id)
    return exclude


async def _get_hot_recommend(db: AsyncSession) -> list[dict]:
    """
    兜底策略：按浏览量降序取热门新闻。

    适用场景：新用户无历史、无收藏记录时。

    Args:
        db: 数据库异步会话。

    Returns:
        热门新闻列表 [{"id", "title", "description", "image"}, ...]。
    """
    query = (
        select(News.id, News.title, News.description, News.image)
        .order_by(News.views.desc())
        .limit(HOT_COUNT)
    )
    result = await db.execute(query)
    rows = result.all()

    return [
        {"id": row.id, "title": row.title, "description": row.description, "image": row.image}
        for row in rows
    ]


@router.post("/recommend")
async def ai_recommend(
    user: User = Depends(get_current_user),  # 验证 Token，获取当前用户
    db: AsyncSession = Depends(get_db),       # 数据库会话
):
    """
    个性化推荐接口 —— 基于用户行为的新闻智能推荐。

    流程：
        1. 验证 Token 获取 user_id。
        2. 查询用户最近 10 条浏览历史 + 5 条收藏，JOIN news 获取标题。
        3. 拼接所有标题 → 调用 get_embedding 生成兴趣向量（仅 1 次 API 调用）。
        4. 收集 exclude_ids（已消费新闻），调用 search_with_exclude 检索。
        5. 根据返回的 news_id 查询 news 表获取 title、description、image。
        6. 生成推荐理由：关联最近浏览历史标题，或兜底"热门推荐"。
        7. 返回统一格式 JSON 响应。

    Request Headers:
        Authorization: token值

    Response:
        {
            "code": 200,
            "message": "success",
            "data": {
                "items": [{"id": 123, "title": "...", "description": "...", "image": "...", "reason": "..."}],
                "total": 5
            }
        }
    """
    logger.info(f"用户 {user.id} 请求个性化推荐")

    # Step 1: 获取用户历史行为和收藏
    history_rows, favorite_rows = await _get_user_behavior(db, user.id)

    # Step 2: 判断是否有行为数据（兜底策略）
    if not history_rows and not favorite_rows:
        logger.info(f"用户 {user.id} 无历史无收藏，返回热门推荐")
        hot_list = await _get_hot_recommend(db)
        items = [
            RecommendItem(
                id=item["id"],
                title=item["title"],
                description=item["description"],
                image=item.get("image"),
                reason="热门推荐",
            )
            for item in hot_list
        ]
        return success_response(
            message="success",
            data=RecommendResponse(items=items, total=len(items)),
        )

    # Step 3: 拼接标题 → 生成兴趣向量
    titles_text = _collect_titles(history_rows, favorite_rows)
    logger.info(f"用户 {user.id} 兴趣标题拼接完成，共 {len(titles_text)} 字符")

    interest_embedding = await get_embedding(titles_text)
    if not interest_embedding:
        logger.error(f"用户 {user.id} 兴趣向量生成失败，降级为热门推荐")
        hot_list = await _get_hot_recommend(db)
        items = [
            RecommendItem(
                id=item["id"],
                title=item["title"],
                description=item["description"],
                image=item.get("image"),
                reason="热门推荐",
            )
            for item in hot_list
        ]
        return success_response(
            message="success",
            data=RecommendResponse(items=items, total=len(items)),
        )

    # Step 4: 排除已消费的新闻，语义检索候选推荐
    exclude_ids = _collect_exclude_ids(history_rows, favorite_rows)
    logger.info(f"用户 {user.id} 排除 ID: {exclude_ids}")

    candidates = vector_store.search_with_exclude(
        interest_embedding, exclude_ids, top_k=VECTOR_SEARCH_TOP_K
    )

    if not candidates:
        logger.warning(f"用户 {user.id} 无候选推荐，降级为热门推荐")
        hot_list = await _get_hot_recommend(db)
        items = [
            RecommendItem(
                id=item["id"],
                title=item["title"],
                description=item["description"],
                image=item.get("image"),
                reason="热门推荐",
            )
            for item in hot_list
        ]
        return success_response(
            message="success",
            data=RecommendResponse(items=items, total=len(items)),
        )

    # Step 5: 取 top 5 候选，查询 news 表获取 title、description、image
    top_candidates = candidates[:RECOMMEND_COUNT]
    candidate_ids = [c["id"] for c in top_candidates]

    news_query = select(News.id, News.title, News.description, News.image).where(
        News.id.in_(candidate_ids)
    )
    news_result = await db.execute(news_query)
    news_rows = news_result.all()

    # 构建 id → (title, description, image) 映射，保持候选顺序
    news_map: dict[int, tuple[str, str | None, str | None]] = {}
    for row in news_rows:
        news_map[row.id] = (row.title, row.description, row.image)

    # Step 6: 生成推荐理由
    # 取最近浏览历史的前 3 条标题，体现多条历史关联
    if history_rows:
        history_titles = [row[1] for row in history_rows[:3]]
        if len(history_titles) == 1 and len(history_rows) == 1:
            reason_template = f"基于您浏览的《{history_titles[0]}》"
        else:
            reason_template = f"基于您浏览的《{history_titles[0]}》等{len(history_rows)}条新闻"
    else:
        # 仅有收藏无历史时，取最近收藏标题
        latest_fav_title = favorite_rows[0][1]
        reason_template = f"基于您收藏的《{latest_fav_title}》"

    # Step 7: 组装响应
    items: list[RecommendItem] = []
    for candidate in top_candidates:
        news_data = news_map.get(candidate["id"])
        if news_data:
            title, description, image = news_data
        else:
            # 向量库有但 MySQL 查不到（极端情况），用向量库中的数据
            title = candidate.get("title", "")
            description = candidate.get("content_preview", "")
            image = candidate.get("image", "")

        items.append(
            RecommendItem(
                id=candidate["id"],
                title=title,
                description=description,
                image=image,
                reason=reason_template,
            )
        )

    logger.info(f"用户 {user.id} 推荐完成，返回 {len(items)} 条")
    return success_response(
        message="success",
        data=RecommendResponse(items=items, total=len(items)),
    )