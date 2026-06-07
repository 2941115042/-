import os
from pathlib import Path

import pymysql
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

def init_database():
    """初始化数据库和表"""
    
    # 连接到MySQL服务器（不指定数据库）
    conn = pymysql.connect(
        host=os.getenv('DB_HOST', 'localhost'),
        port=int(os.getenv('DB_PORT', 3306)),
        user=os.getenv('DB_USER', 'root'),
        password=os.getenv('DB_PASSWORD', ''),
        charset='utf8mb4'
    )
    
    try:
        cursor = conn.cursor()
        
        # 创建数据库
        db_name = os.getenv('DB_NAME', 'ecommerce_price_comparison')
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS {db_name} DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        print(f"[OK] database '{db_name}' ready")
        
        # 选择数据库
        conn.select_db(db_name)
        
        # 创建商品表
        create_products_table = """
        CREATE TABLE IF NOT EXISTS products (
            id INT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',
            product_id VARCHAR(100) NOT NULL COMMENT '商品ID（平台内部ID）',
            platform VARCHAR(50) NOT NULL COMMENT '平台：taobao/jingdong/pinduoduo/suning',
            title VARCHAR(500) NOT NULL COMMENT '商品标题',
            main_image VARCHAR(500) COMMENT '主图URL',
            shop_name VARCHAR(200) COMMENT '店铺名',
            product_url VARCHAR(1000) NOT NULL COMMENT '商品链接',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
            UNIQUE KEY uk_platform_product (platform, product_id) COMMENT '平台+商品ID唯一索引',
            INDEX idx_platform (platform),
            INDEX idx_title (title(255))
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='商品基础信息表'
        """
        cursor.execute(create_products_table)
        print("[OK] table products")
        
        # 创建价格历史表
        create_price_history_table = """
        CREATE TABLE IF NOT EXISTS price_history (
            id BIGINT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',
            product_id INT NOT NULL COMMENT '关联products表的ID',
            price DECIMAL(10, 2) NOT NULL COMMENT '现价',
            original_price DECIMAL(10, 2) COMMENT '原价',
            discount DECIMAL(10, 2) COMMENT '优惠',
            sales_volume VARCHAR(100) COMMENT '销量',
            good_rate VARCHAR(50) COMMENT '好评率',
            record_date DATE NOT NULL COMMENT '记录日期',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            UNIQUE KEY uk_product_date (product_id, record_date) COMMENT '商品+日期唯一索引',
            INDEX idx_product_id (product_id),
            INDEX idx_record_date (record_date),
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='价格历史记录表'
        """
        cursor.execute(create_price_history_table)
        print("[OK] table price_history")
        
        # 创建Cookie池表
        create_cookie_pool_table = """
        CREATE TABLE IF NOT EXISTS cookie_pool (
            id INT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',
            platform VARCHAR(50) NOT NULL COMMENT '平台',
            cookie_text TEXT NOT NULL COMMENT 'Cookie文本',
            is_valid BOOLEAN DEFAULT TRUE COMMENT '是否有效',
            last_used TIMESTAMP NULL COMMENT '最后使用时间',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间'
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Cookie池表'
        """
        cursor.execute(create_cookie_pool_table)
        print("[OK] table cookie_pool")
        
        # 创建代理池表
        create_proxy_pool_table = """
        CREATE TABLE IF NOT EXISTS proxy_pool (
            id INT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',
            ip VARCHAR(50) NOT NULL COMMENT 'IP地址',
            port INT NOT NULL COMMENT '端口',
            protocol VARCHAR(20) DEFAULT 'http' COMMENT '协议：http/https',
            is_valid BOOLEAN DEFAULT TRUE COMMENT '是否有效',
            success_count INT DEFAULT 0 COMMENT '成功次数',
            fail_count INT DEFAULT 0 COMMENT '失败次数',
            last_used TIMESTAMP NULL COMMENT '最后使用时间',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间'
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='代理池表'
        """
        cursor.execute(create_proxy_pool_table)
        print("[OK] table proxy_pool")

        create_crawl_tasks_table = """
        CREATE TABLE IF NOT EXISTS crawl_tasks (
            id INT AUTO_INCREMENT PRIMARY KEY COMMENT '任务ID',
            keyword VARCHAR(500) NOT NULL COMMENT '搜索关键词',
            platforms_json TEXT NOT NULL COMMENT '平台列表(JSON数组)',
            max_pages INT NOT NULL DEFAULT 2 COMMENT '每平台最大页数',
            status VARCHAR(32) NOT NULL DEFAULT 'pending' COMMENT 'pending/running/success/failed',
            error_message TEXT COMMENT '失败原因',
            result_summary_json LONGTEXT COMMENT '结果摘要JSON',
            progress_json LONGTEXT COMMENT '各平台采集进度',
            celery_task_id VARCHAR(64) COMMENT 'Celery异步任务ID',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间'
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='异步采集任务'
        """
        cursor.execute(create_crawl_tasks_table)
        print("[OK] table crawl_tasks")

        try:
            cursor.execute(
                "ALTER TABLE crawl_tasks MODIFY COLUMN result_summary_json LONGTEXT COMMENT '结果摘要JSON'"
            )
        except Exception as ale:
            err = str(ale)
            if "Unknown column" not in err and "1054" not in err:
                print(f"[WARN] LONGTEXT result_summary_json: {ale}")
        try:
            cursor.execute(
                "ALTER TABLE crawl_tasks MODIFY COLUMN progress_json LONGTEXT COMMENT '各平台采集进度'"
            )
        except Exception as ale:
            err = str(ale)
            if "Unknown column" not in err and "1054" not in err:
                print(f"[WARN] LONGTEXT progress_json: {ale}")

        create_users_table = """
        CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(64) NOT NULL UNIQUE,
            password_hash VARCHAR(256) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """
        cursor.execute(create_users_table)
        print("[OK] table users")

        create_subscriptions_table = """
        CREATE TABLE IF NOT EXISTS subscriptions (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            product_id INT NOT NULL,
            keyword VARCHAR(500) NOT NULL,
            last_price DECIMAL(10, 2) NULL,
            last_notified_price DECIMAL(10, 2) NULL COMMENT '用户上次在订阅页确认已读时的价格快照',
            last_direction VARCHAR(16) NULL,
            last_check_at TIMESTAMP NULL,
            target_price DECIMAL(10, 2) NULL COMMENT '目标价，达到后可提醒',
            notify_on_target TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否启用目标价提醒',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uk_user_product_sub (user_id, product_id),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """
        cursor.execute(create_subscriptions_table)
        print("[OK] table subscriptions")

        create_browse_history_table = """
        CREATE TABLE IF NOT EXISTS browse_history (
            id BIGINT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            product_id INT NOT NULL,
            viewed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_user (user_id),
            INDEX idx_product (product_id),
            INDEX idx_browse_user_time (user_id, viewed_at),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户浏览记录'
        """
        cursor.execute(create_browse_history_table)
        print("[OK] table browse_history")

        create_categories_table = """
        CREATE TABLE IF NOT EXISTS categories (
            id INT AUTO_INCREMENT PRIMARY KEY COMMENT '主键',
            parent_id INT NOT NULL DEFAULT 0 COMMENT '父分类ID，0为一级',
            level TINYINT NOT NULL COMMENT '层级：1一级 2二级 3三级',
            name VARCHAR(50) NOT NULL COMMENT '分类名称',
            listing_domain VARCHAR(32) NULL COMMENT '上架域 fresh_produce/book/gaming 等',
            keywords TEXT COMMENT '分类关键词（逗号分隔，用于自动匹配）',
            sort_order INT NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            INDEX idx_parent (parent_id),
            INDEX idx_level (level)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='三级分类'
        """
        cursor.execute(create_categories_table)
        print("[OK] table categories")

        create_product_categories_table = """
        CREATE TABLE IF NOT EXISTS product_categories (
            id INT AUTO_INCREMENT PRIMARY KEY,
            product_id INT NOT NULL COMMENT '商品ID',
            category_id INT NOT NULL COMMENT '分类ID',
            match_score DECIMAL(5, 2) NOT NULL DEFAULT 1.0 COMMENT '匹配置信度',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            UNIQUE KEY uk_product_category (product_id, category_id),
            INDEX idx_category (category_id),
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
            FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='商品分类关联'
        """
        cursor.execute(create_product_categories_table)
        print("[OK] table product_categories")

        try:
            cursor.execute(
                "ALTER TABLE categories ADD COLUMN listing_domain VARCHAR(32) NULL "
                "COMMENT '上架域 fresh_produce/book/gaming 等，空则按路径推断'"
            )
        except Exception as ale:
            err = str(ale)
            if "1060" not in err and "Duplicate column" not in err:
                print(f"[WARN] categories.listing_domain alter: {ale}")

        try:
            cursor.execute(
                "ALTER TABLE subscriptions ADD COLUMN last_notified_price DECIMAL(10, 2) NULL "
                "COMMENT '用户上次在订阅页确认已读时的价格快照'"
            )
        except Exception as ale:
            err = str(ale)
            if "1060" not in err and "Duplicate column" not in err:
                print(f"[WARN] last_notified_price alter: {ale}")

        try:
            cursor.execute(
                "ALTER TABLE subscriptions ADD COLUMN target_price DECIMAL(10, 2) NULL "
                "COMMENT '目标价，达到后可提醒'"
            )
        except Exception as ale:
            err = str(ale)
            if "1060" not in err and "Duplicate column" not in err:
                print(f"[WARN] target_price alter: {ale}")

        try:
            cursor.execute(
                "ALTER TABLE subscriptions ADD COLUMN notify_on_target TINYINT(1) NOT NULL DEFAULT 1"
            )
        except Exception as ale:
            err = str(ale)
            if "1060" not in err and "Duplicate column" not in err:
                print(f"[WARN] notify_on_target alter: {ale}")

        try:
            cursor.execute(
                "ALTER TABLE crawl_tasks ADD COLUMN progress_json TEXT NULL COMMENT '各平台采集进度'"
            )
        except Exception as ale:
            err = str(ale)
            if "1060" not in err and "Duplicate column" not in err:
                print(f"[WARN] progress_json alter: {ale}")
        
        # 插入示例数据（可选）
        print("\n[OK] Database init finished.")
        print("Next: python spider_manager.py --keyword 'iPhone 15'")
        print("  or: python app.py")
        
    except Exception as e:
        print(f"[FAIL] Database init: {e}")
    finally:
        conn.close()

if __name__ == '__main__':
    init_database()

