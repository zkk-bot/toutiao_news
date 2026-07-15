"""
创建 / 迁移 AI 聊天相关数据库表

在 news_app 数据库中：
1. 创建 ai_chat_sessions 表（如果不存在）
2. 创建 / 迁移 ai_chat 表，确保包含 session_id 字段（兼容旧表结构）

用法：
    cd 项目根目录
    python scripts/create_ai_tables.py
"""

import sys
import asyncio
from pathlib import Path

# 将项目根目录添加到 sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import text
from config.db_conf import AsyncSessionLocal

# ==================== 建表 DDL ====================

# ai_chat_sessions 表：全新创建
CREATE_AI_CHAT_SESSIONS = """
CREATE TABLE IF NOT EXISTS `ai_chat_sessions` (
    `session_id` VARCHAR(36) NOT NULL COMMENT '会话唯一标识',
    `user_id` INT UNSIGNED NOT NULL COMMENT '用户ID',
    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '会话创建时间',
    PRIMARY KEY (`session_id`),
    INDEX `idx_ai_chat_sessions_user_id` (`user_id`),
    CONSTRAINT `fk_ai_chat_sessions_user` FOREIGN KEY (`user_id`)
        REFERENCES `user` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
COMMENT='AI 聊天会话表';
"""

# ai_chat 表：完整版本（含 session_id + 外键）
CREATE_AI_CHAT = """
CREATE TABLE IF NOT EXISTS `ai_chat` (
    `id` INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '自增主键',
    `session_id` VARCHAR(36) NOT NULL COMMENT '会话唯一标识',
    `user_id` INT UNSIGNED NOT NULL COMMENT '用户ID',
    `message` TEXT NOT NULL COMMENT '用户消息',
    `response` TEXT NOT NULL COMMENT 'AI 回复内容',
    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '消息创建时间',
    PRIMARY KEY (`id`),
    INDEX `idx_ai_chat_session_id` (`session_id`),
    INDEX `idx_ai_chat_user_id` (`user_id`),
    CONSTRAINT `fk_ai_chat_session` FOREIGN KEY (`session_id`)
        REFERENCES `ai_chat_sessions` (`session_id`) ON DELETE CASCADE,
    CONSTRAINT `fk_ai_chat_user` FOREIGN KEY (`user_id`)
        REFERENCES `user` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
COMMENT='AI 聊天记录表';
"""

# ==================== 迁移 DDL ====================

# 为存量 ai_chat 表补充 session_id 字段
ALTER_ADD_SESSION_ID = """
ALTER TABLE `ai_chat`
    ADD COLUMN `session_id` VARCHAR(36) NOT NULL DEFAULT '' COMMENT '会话唯一标识'
    AFTER `id`;
"""

# 为存量 ai_chat 表的 session_id 添加索引
ALTER_ADD_SESSION_ID_INDEX = """
ALTER TABLE `ai_chat`
    ADD INDEX `idx_ai_chat_session_id` (`session_id`);
"""

# 为存量 ai_chat 表添加外键（如果 ai_chat_sessions 已存在）
ALTER_ADD_SESSION_FK = """
ALTER TABLE `ai_chat`
    ADD CONSTRAINT `fk_ai_chat_session`
    FOREIGN KEY (`session_id`)
    REFERENCES `ai_chat_sessions` (`session_id`) ON DELETE CASCADE;
"""


async def column_exists(session, table: str, column: str) -> bool:
    """检查表中某字段是否已存在。"""
    sql = text(
        "SELECT COUNT(*) FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() "
        "AND TABLE_NAME = :table AND COLUMN_NAME = :column"
    )
    result = await session.execute(sql, {"table": table, "column": column})
    return result.scalar_one() > 0


async def index_exists(session, table: str, index: str) -> bool:
    """检查表中某索引是否已存在。"""
    sql = text(
        "SELECT COUNT(*) FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = DATABASE() "
        "AND TABLE_NAME = :table AND INDEX_NAME = :index"
    )
    result = await session.execute(sql, {"table": table, "index": index})
    return result.scalar_one() > 0


async def create_tables():
    """创建 / 迁移 AI 聊天相关表。"""
    print("=== AI 聊天表创建 / 迁移 ===\n")

    async with AsyncSessionLocal() as session:
        try:
            # ---------- 1. ai_chat_sessions（始终是全新创建） ----------
            print("[1/3] 创建 ai_chat_sessions 表...")
            await session.execute(text(CREATE_AI_CHAT_SESSIONS))
            await session.commit()
            print("  -> ai_chat_sessions 就绪")

            # ---------- 2. ai_chat：处理存量表迁移 ----------
            print("[2/3] 检查 ai_chat 表...")
            session_id_exists = await column_exists(session, "ai_chat", "session_id")

            if session_id_exists:
                print("  -> session_id 字段已存在，跳过迁移")
            else:
                # 检查表本身是否存在
                table_exists_sql = text(
                    "SELECT COUNT(*) FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'ai_chat'"
                )
                result = await session.execute(table_exists_sql)
                table_exists = result.scalar_one() > 0

                if table_exists:
                    # 存量表：ALTER 添加 session_id
                    print("  -> 检测到旧版 ai_chat 表（缺少 session_id），开始迁移...")
                    await session.execute(text(ALTER_ADD_SESSION_ID))
                    await session.commit()
                    print("  -> session_id 字段已添加")
                else:
                    # 新表：直接创建
                    print("  -> ai_chat 表不存在，创建新表...")
                    await session.execute(text(CREATE_AI_CHAT))
                    await session.commit()
                    print("  -> ai_chat 表已创建")
                    # 新表已含 session_id 和外键，后续步骤跳过
                    print("[3/3] 跳过索引和外键（新表已包含）")
                    print("\n=== 完成 ===")
                    return

            # ---------- 3. 补索引和外键（存量表迁移场景） ----------
            print("[3/3] 检查索引和外键...")

            # 3a. session_id 索引
            idx_exists = await index_exists(session, "ai_chat", "idx_ai_chat_session_id")
            if idx_exists:
                print("  -> idx_ai_chat_session_id 索引已存在")
            else:
                await session.execute(text(ALTER_ADD_SESSION_ID_INDEX))
                await session.commit()
                print("  -> idx_ai_chat_session_id 索引已添加")

            # 3b. 外键（先查 information_schema 确认）
            fk_check_sql = text(
                "SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE "
                "WHERE TABLE_SCHEMA = DATABASE() "
                "AND TABLE_NAME = 'ai_chat' "
                "AND CONSTRAINT_NAME = 'fk_ai_chat_session'"
            )
            fk_result = await session.execute(fk_check_sql)
            fk_exists = fk_result.scalar_one() > 0

            if fk_exists:
                print("  -> fk_ai_chat_session 外键已存在")
            else:
                try:
                    await session.execute(text(ALTER_ADD_SESSION_FK))
                    await session.commit()
                    print("  -> fk_ai_chat_session 外键已添加")
                except Exception as e:
                    # 如果 ai_chat_sessions 表为空或数据不匹配，外键可能失败
                    print(f"  -> [警告] 外键添加失败（可忽略）: {e}")

            print("\n=== 完成 ===")

        except Exception as e:
            await session.rollback()
            print(f"\n[错误] {e}")
            raise


if __name__ == "__main__":
    asyncio.run(create_tables())
