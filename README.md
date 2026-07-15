# 今日头条 — 新闻聚合后端

基于 **FastAPI** 构建的新闻聚合平台后端，提供新闻浏览、用户认证、收藏、阅读历史、AI 智能问答（RAG）、AI 新闻摘要及个性化推荐等功能。

## 技术栈

| 层级 | 技术 |
|---|---|
| **Web 框架** | FastAPI (异步) |
| **ASGI 服务器** | Uvicorn |
| **ORM** | SQLAlchemy 2.0+ (异步, aiomysql) |
| **数据库** | MySQL |
| **缓存** | Redis |
| **向量数据库** | ChromaDB (余弦相似度) |
| **大模型** | 阿里通义千问 (Qwen3-Max, DashScope API) |
| **嵌入模型** | text-embedding-v3 |
| **密码哈希** | bcrypt (passlib) |
| **数据校验** | Pydantic 2.x |
| **HTTP 客户端** | httpx (异步) |
| **容器化** | Docker (python:3.13-slim) |

## 项目结构

```
toutiao_backend/
├── main.py                  # 应用入口，路由注册，CORS 配置
├── requirements.txt         # Python 依赖
├── Dockerfile               # Docker 镜像构建
├── .env.example             # 环境变量模板
├── config/                  # 配置模块
│   ├── db_conf.py           # MySQL 异步引擎、AI 配置
│   └── cache_conf.py        # Redis 客户端及缓存工具函数
├── models/                  # SQLAlchemy ORM 模型
│   ├── user.py              # 用户、Token
│   ├── news.py              # 新闻、分类
│   ├── favorite.py          # 收藏
│   ├── history.py           # 阅读历史
│   ├── ai_chat.py           # AI 对话会话与消息
│   └── user_interest.py     # 用户兴趣标签
├── schemas/                 # Pydantic 数据校验模型
│   ├── base.py              # 新闻公共字段
│   ├── users.py             # 用户请求/响应
│   ├── favorite.py          # 收藏请求/响应
│   └── history.py           # 历史请求/响应
├── crud/                    # 数据库操作层
│   ├── users.py             # 用户注册、登录、信息更新、密码修改
│   ├── news.py              # 新闻分类、列表、详情、浏览量、相关新闻
│   ├── news_cache.py        # 带 Redis 缓存的新闻查询
│   ├── favorite.py          # 收藏增删查
│   └── history.py           # 历史记录增删查
├── routers/                 # API 路由
│   ├── users.py             # /api/user/*
│   ├── news.py              # /api/news/*
│   ├── news_cache.py        # /api/news/* (Redis 缓存版)
│   ├── favorite.py          # /api/favorite/*
│   ├── history.py           # /api/history/*
│   ├── ai.py                # /api/ai/chat    (RAG 问答)
│   ├── recommend.py         # /api/ai/recommend (个性化推荐)
│   └── summary.py           # /api/ai/summary  (AI 摘要)
├── ai/                      # AI 模块
│   ├── embedding.py         # 文本向量化 (DashScope API)
│   ├── llm_client.py        # 大模型对话客户端 (Qwen)
│   └── vector_store.py      # ChromaDB 向量存储封装
├── cache/                   # 缓存模块
│   └── news_cache.py        # 新闻 Redis 缓存策略
├── utils/                   # 工具模块
│   ├── security.py          # 密码哈希/验证
│   ├── auth.py              # Token 认证依赖注入
│   ├── response.py          # 统一响应格式
│   ├── exception.py         # 全局异常处理器
│   └── exception_handlers.py # 异常处理器注册
└── scripts/                 # 运维脚本
    ├── import_news.py       # 新闻向量化导入 ChromaDB
    ├── create_ai_tables.py  # AI 对话表创建/迁移
    ├── create_user_interest_table.py  # 用户兴趣表创建
    └── analyze_interest.py  # 用户兴趣分析批处理
```

## 快速开始

### 环境要求

- Python 3.13+
- MySQL 8.0+
- Redis 7.0+

### 1. 克隆项目

```bash
git clone <repo-url>
cd toutiao_backend
```

### 2. 创建虚拟环境

```bash
python -m venv .venv
source .venv/bin/activate   # Linux/macOS
.venv\Scripts\activate      # Windows
```

### 3. 安装依赖

```bash
pip install -r requirements.txt
```

### 4. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env` 文件，填入实际配置：

```env
# 数据库配置
ASYNC_DATABASE_URL=mysql+aiomysql://用户名:密码@主机:端口/数据库名?charset=utf8mb4

# AI 配置
QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
QWEN_API_KEY=your-api-key-here
QWEN_MODEL=qwen3-max-preview
EMBEDDING_MODEL=text-embedding-v3
CHROMA_PERSIST_DIR=./chroma_db
```

### 5. 初始化数据库表

```bash
# 创建 AI 对话相关表
python scripts/create_ai_tables.py

# 创建用户兴趣表
python scripts/create_user_interest_table.py
```

### 6. 导入新闻向量数据

```bash
python scripts/import_news.py
```

### 7. 启动服务

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

启动后访问 [http://localhost:8000](http://localhost:8000)，交互式 API 文档位于 [http://localhost:8000/docs](http://localhost:8000/docs)。

### Docker 部署

```bash
docker build -t toutiao-backend .
docker run -d -p 8000:8000 \
  -e ASYNC_DATABASE_URL=... \
  -e QWEN_API_KEY=... \
  -v $(pwd)/chroma_db:/app/chroma_db \
  toutiao-backend
```

## API 接口

> 所有响应格式：`{"code": 200, "message": "...", "data": {...}}`

### 用户模块 `/api/user`

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| POST | `/register` | 否 | 用户注册，返回 Token + 用户信息 |
| POST | `/login` | 否 | 用户登录，返回 Token + 用户信息 |
| GET | `/info` | Bearer Token | 获取当前用户信息 |
| PUT | `/update` | Bearer Token | 更新用户资料（昵称、头像、性别、简介、手机号） |
| PUT | `/password` | Bearer Token | 修改密码（需提供旧密码） |

### 新闻模块 `/api/news`

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/categories` | 否 | 获取新闻分类列表 |
| GET | `/list?categoryId=&page=&pageSize=` | 否 | 分页获取分类下的新闻列表 |
| GET | `/detail?id=` | 否 | 新闻详情（自动增加浏览量，返回相关新闻） |

### 收藏模块 `/api/favorite`

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/check?newsId=` | Bearer Token | 检查新闻是否已收藏 |
| POST | `/add` | Bearer Token | 添加收藏 |
| DELETE | `/remove?newsId=` | Bearer Token | 取消收藏 |
| GET | `/list?page=&pageSize=` | Bearer Token | 分页获取收藏列表 |
| DELETE | `/clear` | Bearer Token | 清空所有收藏 |

### 历史记录模块 `/api/history`

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| POST | `/add` | Bearer Token | 添加阅读记录（存在则更新浏览时间） |
| GET | `/list?page=&pageSize=` | Bearer Token | 分页获取历史记录 |
| DELETE | `/delete/{history_id}` | Bearer Token | 删除单条记录 |
| DELETE | `/clear` | Bearer Token | 清空所有历史 |

### AI 模块 `/api/ai`

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| POST | `/chat` | Bearer Token | 基于 RAG 的多轮 AI 问答（通过 `session_id` 管理会话） |
| POST | `/recommend` | Bearer Token | 基于用户行为的个性化新闻推荐 |
| POST | `/summary` | Bearer Token | AI 生成三段式新闻摘要 |

## 核心功能说明

### RAG 智能问答

```
用户提问 → 文本向量化 → ChromaDB 检索 Top 5 相关新闻
    → 结合对话历史（最近 10 条） → Qwen 大模型生成回答 → 持久化存储
```

- 通过 `session_id`（UUID）管理多轮对话上下文
- 对话记录持久化到 `ai_chat_sessions` 和 `ai_chat` 表

### 个性化推荐

```
用户历史（10 条）+ 收藏（5 条）→ 标题拼接 → 向量化
    → ChromaDB 语义检索（排除已消费内容） → 返回推荐结果及理由
```

### 新闻缓存策略

- 新闻分类：Redis 缓存 2 小时，Key: `news:categories`
- 新闻列表：Redis 缓存 30 分钟，Key: `news_list:{category_id}:{page}:{size}`
- 模式：Cache-Aside（先查缓存，未命中再查库并回填）

### 用户兴趣分析

运行 `scripts/analyze_interest.py` 批处理脚本，自动分析每位用户的浏览历史和收藏，通过大模型提取最多 5 个兴趣标签，存入 `user_interest` 表供推荐系统使用。

## 认证机制

- 采用 **Bearer Token** 无状态认证
- 注册/登录时生成 UUIDv4 Token，有效期 7 天
- 请求头携带 `Authorization: Bearer <token>`

## 脚本说明

| 脚本 | 用途 |
|---|---|
| `import_news.py` | 批量将 MySQL 新闻数据向量化并导入 ChromaDB（每 10 条休眠 1 秒） |
| `create_ai_tables.py` | 创建/迁移 AI 对话表 |
| `create_user_interest_table.py` | 创建用户兴趣标签表 |
| `analyze_interest.py` | 批量分析用户兴趣标签（每 5 个用户休眠 1 秒） |
