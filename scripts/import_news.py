"""
批量导入新闻到 ChromaDB 向量库脚本

从 MySQL 数据库读取所有新闻，调用 embedding API 生成向量，
并批量写入 ChromaDB 持久化存储。

用法：
    cd 项目根目录
    python scripts/import_news.py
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
from models.news import News
from ai.embedding import get_embedding
from ai.vector_store import NewsVectorStore

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# 每批处理的新闻数量
BATCH_SIZE = 10


async def build_news_text(news: News) -> str:
    """
    拼接新闻的标题、简介和内容（截断），作为向量化的输入文本。

    Args:
        news: 新闻 ORM 对象。

    Returns:
        拼接后的文本字符串。
    """
    parts = []
    if news.title:
        parts.append(news.title)
    if news.description:
        parts.append(news.description)
    if news.content:
        # 取内容前 1000 字符
        parts.append(news.content[:1000])
    return " ".join(parts)


async def import_all_news():
    """批量导入所有新闻到 ChromaDB 向量库。"""
    logger.info("开始批量导入新闻到 ChromaDB...")

    # 初始化向量库
    store = NewsVectorStore()

    # 查询所有新闻
    async with AsyncSessionLocal() as session:
        stmt = select(News)
        result = await session.execute(stmt)
        news_list = result.scalars().all()

    total = len(news_list)
    logger.info(f"共发现 {total} 条新闻，开始逐条处理...")

    success_count = 0
    fail_count = 0

    for i, news in enumerate(news_list):
        try:
            # 构建新闻文本
            text = await build_news_text(news)

            # 调用 embedding API 获取向量
            embedding = await get_embedding(text)
            if not embedding:
                logger.warning(f"新闻 {news.id} ({news.title}) 向量化失败，跳过")
                fail_count += 1
                continue

            # 写入 ChromaDB
            store.add_news(
                news_id=news.id,
                title=news.title or "",
                content=text,
                embedding=embedding,
            )

            success_count += 1
            logger.info(f"[{i + 1}/{total}] 已导入: {news.title}")

            # 每处理一批后短暂休眠，避免触发 API 限流
            if (i + 1) % BATCH_SIZE == 0:
                logger.info(f"已处理 {i + 1}/{total}，休眠 1 秒...")
                await asyncio.sleep(1)

        except Exception as e:
            logger.error(f"导入新闻 {news.id} 失败: {e}")
            fail_count += 1

    logger.info(f"导入完成！成功: {success_count}，失败: {fail_count}，总计: {total}")


if __name__ == "__main__":
    asyncio.run(import_all_news())
