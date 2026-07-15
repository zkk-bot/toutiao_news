from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, func, update
from sqlalchemy.ext.asyncio import AsyncSession

from cache.news_cache import get_cached_categories, set_cache_categories, get_cache_news_list, set_cache_news_list
from models.news import Category, News
from schemas.base import NewsItemBase


async def get_categories(db: AsyncSession, skip: int = 0, limit: int = 100):
    # 1.优先读取Redis缓存
    cached_categories = await get_cached_categories()
    if cached_categories:
        return cached_categories # 缓存命中，直接返回，不走数据库

    # 2.缓存不存在：ORM查询MySQL
    stmt = select(Category).offset(skip).limit(limit)
    result = await db.execute(stmt)
    categories = result.scalars().all() # 拿到ORM模型对象列表

    # 3.查到数据→格式化→写入Redis缓存
    if categories:
        categories = jsonable_encoder(categories) # ORM对象 → List[Dict]
        await set_cache_categories(categories) # 存入Redis，有效期7200s

    # 4.返回最终数据
    return categories

async def get_news_list(db: AsyncSession, category_id: int, skip: int = 0, limit: int = 10):
    # 1.offset分页转页码：skip=(page-1)*limit → page = skip//limit +1
    page = skip // limit + 1
    # 2.按分类+页码+每页条数拼接key，读取Redis缓存
    cached_list = await get_cache_news_list(category_id, page, limit)

    # 缓存命中
    if cached_list:
        # 缓存里是字典列表，接口需要ORM对象，字典解包实例化News模型
        return [News(**item) for item in cached_list]

    # 3.缓存为空：数据库查询
    stmt = select(News).where(News.category_id == category_id).offset(skip).limit(limit)
    result = await db.execute(stmt)
    news_list = result.scalars().all()

# 写入缓存
    if news_list:
      # ORM 转成 Pydantic, 再转为 字典
      # by_alias=False 不适用别名, 保存 Python 风格, 因为 Redis 数据是给后端用的
      news_data = [NewsItemBase.model_validate(item).model_dump(mode="json", by_alias=False) for item in news_list]
      await set_cache_news_list(category_id, page, limit, news_data)
      return news_list

async def get_news_count(db: AsyncSession, category_id: int):
    # 查询的是指定分类下的新闻数量
    stmt = select(func.count(News.id)).where(News.category_id == category_id)
    result = await db.execute(stmt)
    return result.scalar_one()  # 只能有一个结果，否则报错


async def get_news_detail(db: AsyncSession, news_id: int):
    stmt = select(News).where(News.id == news_id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def increase_news_views(db: AsyncSession, news_id: int):
    stmt = update(News).where(News.id == news_id).values(views=News.views + 1)
    result = await db.execute(stmt)
    await db.commit()
    # 更新 → 检查数据库是否真的命中了数据 → 命中了返回True
    return result.rowcount > 0

async def get_related_news(db: AsyncSession, news_id: int, category_id: int, limit: int = 5):
    # order_by 排序 → 浏览量和发布时间
    stmt = select(News).where(
        News.category_id == category_id,
        News.id != news_id
    ).order_by(
        News.views.desc(),  # 默认是升序，desc 表示降序
        News.publish_time.desc()
    ).limit(limit)
    result = await db.execute(stmt)
    # return result.scalars().all()
    related_news = result.scalars().all()
    # 列表推导式 推导出新闻的核心数据，然后再 return
    return [{
        "id": news_detail.id,
        "title": news_detail.title,
        "content": news_detail.content,
        "image": news_detail.image,
        "author": news_detail.author,
        "publishTime": news_detail.publish_time,
        "categoryId": news_detail.category_id,
        "views": news_detail.views
    } for news_detail in related_news]
