# 数据库表结构关系图

依据 `backend/models/orm_models.py` 中的 SQLAlchemy 模型绘制。可在 VS Code / Cursor（Mermaid 插件）、GitHub 或 [mermaid.live](https://mermaid.live) 中预览。

---

## ER 关系图（外键与业务关联）

```mermaid
erDiagram
    users ||--o{ subscriptions : "user_id"
    users ||--o{ browse_history : "user_id"
    products ||--o{ price_history : "product_id → products.id"
    products ||--o{ subscriptions : "product_id"
    products ||--o{ browse_history : "product_id"
    products ||--o{ product_categories : "product_id"
    categories ||--o{ product_categories : "category_id"


    users {
        int id PK
        string username UK
        string password_hash
        datetime created_at
    }

    products {
        int id PK
        string product_id "列名 product_id，平台侧 SKU"
        string platform
        string title
        string main_image
        string shop_name
        string product_url
        datetime created_at
        datetime updated_at
    }

    price_history {
        bigint id PK
        int product_id FK
        decimal price
        decimal original_price
        decimal discount
        string sales_volume
        string good_rate
        date record_date
        datetime created_at
    }

    subscriptions {
        int id PK
        int user_id FK
        int product_id FK
        string keyword
        decimal last_price
        decimal last_notified_price
        string last_direction
        datetime last_check_at
        decimal target_price
        bool notify_on_target
        datetime created_at
    }

    browse_history {
        bigint id PK
        int user_id FK
        int product_id FK
        datetime viewed_at
    }

    categories {
        int id PK
        int parent_id "0=一级；非 FK，逻辑指向 categories.id"
        smallint level
        string name
        string listing_domain
        text keywords
        int sort_order
        datetime created_at
    }

    product_categories {
        int id PK
        int product_id FK
        int category_id FK
        decimal match_score
        datetime created_at
    }

    price_history_external {
        bigint id PK
        string product_id "平台商品 ID，非 FK"
        string platform
        string product_name
        string matched_name
        bool is_recommended
        text recommended_note
        string source_url
        string mmb_detail_url
        decimal price
        date price_date
        string data_source
        text raw_data_json
        datetime created_at
    }

    crawl_tasks {
        int id PK
        string keyword
        text platforms_json
        int max_pages
        string status
        text error_message
        text result_summary_json
        text progress_json
        string celery_task_id
        datetime created_at
        datetime updated_at
    }

    cookie_pool {
        int id PK
        string platform
        text cookie_text
        bool is_valid
        datetime last_used
        datetime created_at
    }

    proxy_pool {
        int id PK
        string ip
        int port
        string protocol
        bool is_valid
        int success_count
        int fail_count
        datetime last_used
        datetime created_at
    }
```

---

## 逻辑关联（非数据库外键）

| 从 | 到 | 说明 |
|----|-----|------|
| `price_history_external` | `products` | 通过 **`products.product_id`（ORM 字段 `external_product_id`）+ `products.platform`** 与 `price_history_external.product_id` + `platform` 对齐；**未建 FK**，便于多源外部数据。 |

---

## 唯一约束 / 索引摘要

| 表 | 约束 |
|----|------|
| `price_history` | `UNIQUE(product_id, record_date)` |
| `subscriptions` | `UNIQUE(user_id, product_id)` |
| `product_categories` | `UNIQUE(product_id, category_id)` |
| `price_history_external` | `UNIQUE(product_id, platform, price_date, data_source)` |
| `browse_history` | `INDEX(user_id, viewed_at)` |

---

## 独立表（无外键）

- **crawl_tasks**：采集任务元数据，由 Celery / 服务层消费。  
- **cookie_pool**、**proxy_pool**：ORM 与 `DatabaseManager` 已定义读写；主爬虫路径多以内存池为主（见代码审计说明）。
