"""
新闻向量存储模块

基于 ChromaDB 实现新闻内容的向量化存储与语义检索，
为 RAG（检索增强生成）提供新闻上下文。
"""

import logging
import chromadb
from chromadb.config import Settings
from config.db_conf import CHROMA_PERSIST_DIR

# 获取当前模块的日志记录器
logger = logging.getLogger(__name__)

# 集合名称
COLLECTION_NAME = "news_embeddings"

# 内容预览最大字符数
PREVIEW_MAX_LENGTH = 200


class NewsVectorStore:
    """新闻向量存储类，封装 ChromaDB 的增、查操作。"""

    def __init__(self):
        """初始化 ChromaDB 持久化客户端并获取或创建集合。"""
        # 创建 ChromaDB 持久化客户端
        self.client = chromadb.PersistentClient(
            path=CHROMA_PERSIST_DIR,
            settings=Settings(anonymized_telemetry=False),
        )
        # 获取或创建集合，使用余弦相似度作为距离度量
        self.collection = self.client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},  # 余弦相似度
        )
        logger.info(f"ChromaDB 初始化完成，持久化目录: {CHROMA_PERSIST_DIR}")

    def add_news(self, news_id: int, title: str, content: str, embedding: list[float]) -> None:
        """
        向向量库添加一条新闻。

        Args:
            news_id: 新闻在数据库中的 ID。
            title: 新闻标题。
            content: 新闻内容文本。
            embedding: 新闻对应的向量表示。
        """
        try:
            # 使用新闻 ID 作为文档唯一标识
            doc_id = str(news_id)
            # 合并标题和内容作为可检索的文档文本
            document = f"{title}\n{content}"

            self.collection.add(
                ids=[doc_id],
                embeddings=[embedding],
                documents=[document],
                metadatas=[{"news_id": news_id, "title": title}],
            )
            logger.debug(f"新闻 {news_id} 已添加到向量库")
        except Exception as e:
            logger.error(f"添加新闻 {news_id} 到向量库失败: {e}")

    def search(self, query_embedding: list[float], top_k: int = 5) -> list[dict]:
        """
        根据查询向量检索最相似的 top_k 条新闻。

        Args:
            query_embedding: 查询文本的向量表示。
            top_k: 返回的最相似结果数量，默认 5。

        Returns:
            搜索结果列表，每项包含 id、title、content_preview 字段。
            如果检索失败则返回空列表。
        """
        try:
            # 调用 ChromaDB 的 query 方法进行语义检索
            results = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k,
            )

            # 解析搜索结果
            news_list = []
            ids = results.get("ids", [[]])[0]
            metadatas = results.get("metadatas", [[]])[0]
            documents = results.get("documents", [[]])[0]

            for doc_id, metadata, document in zip(ids, metadatas, documents):
                news_id = metadata.get("news_id", int(doc_id))
                title = metadata.get("title", "")
                # 截取内容前 N 个字符作为预览
                content_preview = document[:PREVIEW_MAX_LENGTH] if document else ""

                news_list.append({
                    "id": news_id,
                    "title": title,
                    "content_preview": content_preview,
                })

            logger.info(f"向量检索完成，返回 {len(news_list)} 条结果")
            return news_list

        except Exception as e:
            logger.error(f"向量检索失败: {e}")
            return []

    def search_with_exclude(
        self,
        query_embedding: list[float],
        exclude_ids: set[int],
        top_k: int = 10,
    ) -> list[dict]:
        """
        根据查询向量检索最相似的 top_k 条新闻，同时排除指定的新闻 ID。

        适用场景：个性化推荐时，排除用户已浏览/收藏的新闻，
        确保推荐结果不包含已消费内容。

        Args:
            query_embedding: 查询文本的向量表示。
            exclude_ids: 需要排除的新闻 ID 集合。
            top_k: 最终需要返回的结果数量，默认 10。

        Returns:
            搜索结果列表，每项包含 id、title、content_preview、distance 字段。
            如果检索失败则返回空列表。
        """
        exclude_set = {str(eid) for eid in exclude_ids}  # 统一转为字符串比较
        results: list[dict] = []
        # 初始获取量：目标数 + 排除量的 2 倍，预留过滤空间
        n_to_fetch = top_k + len(exclude_set) * 2
        # 防止无限循环的安全上限
        max_iterations = 10

        try:
            for iteration in range(max_iterations):
                # 调用 ChromaDB 查询
                query_results = self.collection.query(
                    query_embeddings=[query_embedding],
                    n_results=n_to_fetch,
                )

                ids = query_results.get("ids", [[]])[0]
                metadatas = query_results.get("metadatas", [[]])[0]
                documents = query_results.get("documents", [[]])[0]
                distances = query_results.get("distances", [[]])[0]

                # 解析并过滤
                for doc_id, metadata, document, distance in zip(ids, metadatas, documents, distances):
                    if doc_id in exclude_set:
                        continue  # 跳过已被排除的新闻
                    news_id = metadata.get("news_id", int(doc_id))
                    title = metadata.get("title", "")
                    # 截取内容前 N 个字符作为预览
                    content_preview = document[:PREVIEW_MAX_LENGTH] if document else ""

                    results.append({
                        "id": news_id,
                        "title": title,
                        "content_preview": content_preview,
                        "distance": distance,
                    })

                # 过滤后已够数，提前结束
                if len(results) >= top_k:
                    break

                # 不够数：加大获取量再查一轮
                n_to_fetch += top_k
                logger.info(
                    f"排除过滤后仅 {len(results)} 条（目标 {top_k}），"
                    f"第 {iteration + 1} 轮追加获取至 {n_to_fetch} 条"
                )

            logger.info(f"带排除向量检索完成，返回 {len(results[:top_k])} 条结果")
            return results[:top_k]

        except Exception as e:
            logger.error(f"带排除向量检索失败: {e}")
            return []
