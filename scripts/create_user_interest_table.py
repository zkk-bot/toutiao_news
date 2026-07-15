"""
创建用户兴趣画像表

在 news_app 数据库中创建 user_interest 表。

用法：
    cd 项目根目录
    python scripts/create_user_interest_table.py
"""

import sys
import asyncio
from pathlib import Path

# 将项目根目录添加到 sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import text
from config.db_conf import AsyncSessionLocal

# 建表 DDL
CREATE_USER_INTEREST = """
CREATE TABLE IF NOT EXISTS `user_interest` (
    `id` INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '自增主键',
    `user_id` INT UNSIGNED NOT NULL COMMENT '用户ID',
    `tags` VARCHAR(255) NOT NULL DEFAULT '' COMMENT '兴趣标签，逗号分隔',
    `updated_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    UNIQUE INDEX `user_id_UNIQUE` (`user_id`),
    INDEX `idx_user_interest_user_id` (`user_id`),
    CONSTRAINT `fk_user_interest_user` FOREIGN KEY (`user_id`)
        REFERENCES `user` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
COMMENT='用户兴趣标签表';
"""


async def create_table():
    """执行建表 SQL。"""
    print("创建 user_interest 表...")

    async with AsyncSessionLocal() as session:
        try:
            await session.execute(text(CREATE_USER_INTEREST))
            await session.commit()
            print("user_interest 表创建完成！")
        except Exception as e:
            await session.rollback()
            print(f"建表失败: {e}")
            raise


if __name__ == "__main__":
    asyncio.run(create_table())
