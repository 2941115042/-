SIZE: 4145
========================================================================================
-- 创建数据库
CREATE DATABASE IF NOT EXISTS ecommerce_price_comparison DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE ecommerce_price_comparison;

-- 商品表：存储所有商品的基础信息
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='商品基础信息表';

-- 价格历史表：记录商品每日价格
CREATE TABLE IF NOT EXISTS price_history (
    id BIGINT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',
    product_id INT NOT NULL COMMENT '关联products表的ID',
    price DECIMAL(10, 2) NOT NULL COMMENT '现价',
    original_price DECIMAL(10, 2) COMMENT '原价',
    discount DECIMAL(10, 2) COMMENT '优惠金额',
    sales_volume VARCHAR(100) COMMENT '销量',
    good_rate VARCHAR(50) COMMENT '好评率',
    record_date DATE NOT NULL COMMENT '记录日期',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    UNIQUE KEY uk_product_date (product_id, record_date) COMMENT '商品+日期唯一索引',
    INDEX idx_product_id (product_id),
    INDEX idx_record_date (record_date),
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='价格历史记录表';

-- Cookie池表
CREATE TABLE IF NOT EXISTS cookie_pool (
    id INT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',
    platform VARCHAR(50) NOT NULL COMMENT '平台',
    cookie_text TEXT NOT NULL COMMENT 'Cookie文本',
    is_valid BOOLEAN DEFAULT TRUE COMMENT '是否有效',
    last_used TIMESTAMP NULL COMMENT '最后使用时间',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Cookie池表';

-- 代理池表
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='代理池表';

-- 异步采集任务（API / Celery / 后台线程）
CREATE TABLE IF NOT EXISTS crawl_tasks (
    id INT AUTO_INCREMENT PRIMARY KEY COMMENT '任务ID',
    keyword VARCHAR(500) NOT NULL COMMENT '搜索关键词',
    platforms_json TEXT NOT NULL COMMENT '平台列表(JSON数组)',
    max_pages INT NOT NULL DEFAULT 2 COMMENT '每平台最大页数',
    status VARCHAR(32) NOT NULL DEFAULT 'pending' COMMENT 'pending/running/success/failed',
    error_message TEXT COMMENT '失败原因',
    result_summary_json LONGTEXT COMMENT '各平台抓取条数(JSON)',
    celery_task_id VARCHAR(64) COMMENT 'Celery异步任务ID',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='异步采集任务表';

-- 外部来源历史价格表（如慢慢买，支持多平台）
CREATE TABLE IF NOT EXISTS price_history_external (
    id BIGINT AUTO_INCREMENT PRIMARY KEY COMMENT '主键ID',
    product_id VARCHAR(100) NOT NULL COMMENT '商品ID（各平台商品ID）',
    platform VARCHAR(50) NOT NULL DEFAULT 'jingdong' COMMENT '来源平台（jingdong/suning/pinduoduo/taobao/tmall/douyin）',
    product_name VARCHAR(500) COMMENT '原始商品名称',
    matched_name VARCHAR(500) COMMENT '慢慢买匹配到的商品名称',
    is_recommended TINYINT(1) DEFAULT 0 COMMENT '是否为推荐商品',
    recommended_note TEXT COMMENT '推荐说明文字',
    source_url VARCHAR(1000) COMMENT '原始商品URL',
    mmb_detail_url VARCHAR(1000) COMMENT '慢慢买商品详情页URL',
    price DECIMAL(10, 2) NOT NULL COMMENT '历史价格',
    price_date DATE NOT NULL COMMENT '价格日期',
    data_source VARCHAR(50) NOT NULL DEFAULT 'manmanbuy' COMMENT '数据来源',
    raw_data_json TEXT COMMENT '原始数据JSON',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    UNIQUE KEY uk_product_platform_date_source (product_id, platform, price_date, data_source) COMMENT '商品+平台+日期+来源唯一索引',
    INDEX idx_product_id (product_id),
    INDEX idx_platform (platform),
    INDEX idx_price_date (price_date),
    INDEX idx_data_source (data_source)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='外部来源历史价格表';


========