<template>
  <div class="home-v2-root">
    <!-- ============ Hero（精简） ============ -->
    <div class="hero hero-compact">
      <div class="hero-inner hero-inner-compact">
        <div class="hero-main">
          <h1 class="hero-title">少花冤枉钱，先看<strong>智比购</strong></h1>

          <div class="glass-card search-card home-search-card-v2 search-card-compact">
            <form class="home-search" @submit.prevent="handleSearch">
              <div class="search-box-large">
                <el-input
                  v-model="searchKeyword"
                  class="input-xl"
                  placeholder="输入商品名称，如：iPhone 15"
                  size="large"
                  clearable
                  @keyup.enter="handleSearch"
                />
                <button type="submit" class="btn-search-xl btn-primary">搜索</button>
              </div>
              <!-- 热门搜索 + 快速跳转 合并为同一行 chip 流 -->
              <div class="hot-searches" aria-label="热门搜索与平台快速跳转">
                <span class="hot-searches-label">热门搜索</span>
                <a
                  v-for="tag in hotTags"
                  :key="tag"
                  href="#"
                  @click.prevent="((searchKeyword = tag), handleSearch())"
                  >{{ tag }}</a
                >
                <span class="hot-searches-label hot-searches-label-2nd">快速跳转</span>
                <router-link
                  v-for="plat in ['taobao', 'jingdong', 'pinduoduo', 'suning']"
                  :key="plat"
                  :to="{ name: 'Search', query: { platform: plat } }"
                >{{ PLATFORM_LABELS[plat] }}</router-link>
              </div>
            </form>
          </div>
        </div>
      </div>
    </div>

    <!-- ============ 主体：左侧分类 + 右侧筛选/商品/分页 ============ -->
    <section class="home-main home-main-compact">
      <div class="home-main-inner home-layout-v2">
        <!-- 左侧：一级分类纵向 -->
        <aside class="cat-mega glass-card cat-side-v2" aria-label="分类导航">
          <div class="cat-mega-head cat-side-head">
            <span>分类导航</span>
          </div>
          <ul class="cat-side-list">
            <li
              v-for="l1 in categoryL1"
              :key="l1.id"
              class="cat-side-item"
            >
              <router-link
                :to="{ name: 'Category', params: { id: l1.id } }"
                class="cat-side-link"
              >
                <span class="cat-side-name">{{ l1.name }}</span>
                <span v-if="(l1.children || []).length" class="cat-side-arrow" aria-hidden="true">›</span>
              </router-link>

              <!-- 悬停展开：L2 分组 + L3 链接（不改变页面结构，绝对定位浮层） -->
              <div v-if="(l1.children || []).length" class="cat-flyout-pop">
                <div
                  v-for="l2 in l1.children"
                  :key="l2.id"
                  class="cat-flyout-group"
                >
                  <router-link
                    :to="{ name: 'Category', params: { id: l2.id } }"
                    class="cat-flyout-l2"
                  >{{ l2.name }}</router-link>
                  <div v-if="(l2.children || []).length" class="cat-flyout-l3-wrap">
                    <router-link
                      v-for="l3 in l2.children"
                      :key="l3.id"
                      :to="{ name: 'Category', params: { id: l3.id } }"
                      class="cat-flyout-l3"
                    >{{ l3.name }}</router-link>
                  </div>
                </div>
              </div>
            </li>
            <li v-if="!categoryL1.length" class="cat-side-empty">暂无分类</li>
          </ul>
        </aside>

        <!-- 右侧：筛选 + 商品 + 分页 -->
        <div class="home-content home-content-full home-content-v2">
          <!-- 筛选栏 -->
          <form class="filter-bar glass-card" @submit.prevent="applyFilters">
            <div class="filter-field">
              <label class="filter-label">平台</label>
              <select v-model="filters.platform" class="select-inline">
                <option value="">全部平台</option>
                <option value="taobao">淘宝</option>
                <option value="jingdong">京东</option>
                <option value="pinduoduo">拼多多</option>
                <option value="suning">苏宁</option>
              </select>
            </div>
            <div class="filter-field">
              <label class="filter-label">价格</label>
              <input
                v-model.number="filters.price_min"
                type="number"
                min="0"
                step="0.01"
                placeholder="最低"
                class="input-mini"
              />
              <span class="filter-sep">-</span>
              <input
                v-model.number="filters.price_max"
                type="number"
                min="0"
                step="0.01"
                placeholder="最高"
                class="input-mini"
              />
            </div>
            <div class="filter-field">
              <label class="filter-label">更新时间</label>
              <select v-model="filters.sort_by" class="select-inline">
                <option value="latest">最新</option>
                <option value="earliest">最早</option>
              </select>
            </div>
            <button type="submit" class="btn-primary sm filter-submit">查询</button>
          </form>

          <!-- 商品骨架 / 网格 / 空态 -->
          <div v-if="loading" class="home-products-grid home-products-skeleton">
            <div v-for="i in pageSize" :key="`home-sk-${i}`" class="home-prod-card home-skeleton-card">
              <el-skeleton animated>
                <template #template>
                  <el-skeleton-item variant="image" style="width: 100%; height: 130px; border-radius: 10px" />
                  <el-skeleton-item variant="text" style="width: 85%; margin-top: 10px" />
                  <el-skeleton-item variant="text" style="width: 45%; margin-top: 6px" />
                </template>
              </el-skeleton>
            </div>
          </div>

          <div
            v-else-if="(home.feed || []).length"
            id="home-product-feed"
            class="home-products-grid grid-2x4"
          >
            <router-link
              v-for="p in home.feed"
              :key="p.id + '-' + p.platform"
              class="home-prod-card"
              :to="{ name: 'ProductDetail', params: { id: p.id }, query: { keyword: (p.title || '').slice(0, 10) } }"
            >
              <div class="home-prod-img">
                <template v-if="prodImg(p)">
                  <img
                    class="home-prod-thumb"
                    :src="prodImg(p)"
                    :alt="p.title || ''"
                    loading="lazy"
                    referrerpolicy="no-referrer"
                    @error="(e) => onFeedImgErr(e)"
                  />
                  <div class="home-prod-placeholder" data-img-fallback hidden>暂无图片</div>
                </template>
                <div v-else class="home-prod-placeholder">暂无图片</div>
                <span class="plat-pill" :style="{ '--pc': platColor(p.platform) }">{{ platName(p.platform) }}</span>
              </div>
              <div class="home-prod-info">
                <h4 class="home-prod-title">{{ (p.title || '').slice(0, 40) }}{{ (p.title || '').length > 40 ? '...' : '' }}</h4>
                <div class="home-prod-bottom">
                  <span v-if="p.price != null && Number(p.price) > 0" class="home-prod-price">{{ formatPrice(p.price) }}</span>
                  <span v-else class="home-prod-price home-prod-price-muted">暂无报价</span>
                  <span
                    v-if="p.original_price && p.price && Number(p.original_price) > Number(p.price)"
                    class="home-prod-original"
                  >{{ formatPrice(p.original_price) }}</span>
                </div>
              </div>
            </router-link>
          </div>

          <div v-else class="empty-state empty-state-compact">
            <p>暂无符合条件的商品</p>
            <router-link :to="{ name: 'Crawler' }" class="btn-primary sm">去爬虫中心采集数据</router-link>
          </div>

          <!-- 分页 -->
          <div v-if="totalPages > 0" class="pager-row">
            <el-pagination
              background
              layout="prev, pager, next, jumper"
              :total="totalCount"
              :page-size="pageSize"
              :current-page="currentPage"
              :pager-count="7"
              @current-change="onPageChange"
            />
            <span class="pager-info">第 {{ currentPage }} / {{ totalPages }} 页</span>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { reactive, onMounted, ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { statsApi } from '@/api'
import { useFlashStore } from '@/stores/flash'
import { formatPrice } from '@/utils/formatters'

const router = useRouter()
const flashStore = useFlashStore()
const searchKeyword = ref('')
const loading = ref(true)
const hotTags = ['iPhone 15', '华为手机', '蓝牙耳机', '笔记本']

const PLATFORM_LABELS = {
  taobao: '淘宝',
  jingdong: '京东',
  pinduoduo: '拼多多',
  suning: '苏宁'
}

const platformColorsFallback = {
  taobao: 'var(--platform-taobao)',
  jingdong: 'var(--platform-jingdong)',
  pinduoduo: 'var(--platform-pinduoduo)',
  suning: 'var(--platform-suning)'
}

const home = reactive({
  stats: null,
  feed: [],
  platform_stats: {},
  category_tree: [],
  platform_names: {},
  platform_colors: {}
})

const pageSize = 8
const currentPage = ref(1)
const totalCount = ref(0)
const totalPages = computed(() => (totalCount.value ? Math.ceil(totalCount.value / pageSize) : 0))

const filters = reactive({
  platform: '',
  price_min: '',
  price_max: '',
  sort_by: 'latest'
})

const categoryL1 = computed(() => (home.category_tree || []).slice(0, 12))

function platName(p) {
  return (home.platform_names && home.platform_names[p]) || PLATFORM_LABELS[p] || p || ''
}

function platColor(p) {
  return (home.platform_colors && home.platform_colors[p]) || platformColorsFallback[p] || 'var(--text-secondary)'
}

function proxyMainImage(item) {
  if (!item?.main_image) return ''
  const url = String(item.main_image).trim()
  if (!url) return ''
  const plats = ['jingdong', 'taobao', 'pinduoduo', 'suning']
  if (plats.includes(item.platform) && !url.startsWith('data:')) {
    return `/proxy/img?url=${encodeURIComponent(url)}`
  }
  return url
}

function prodImg(p) {
  return proxyMainImage(p)
}

function onFeedImgErr(e) {
  const img = e.target
  img.style.display = 'none'
  const box = img.closest('.home-prod-img')
  const ph = box && box.querySelector('[data-img-fallback]')
  if (ph) ph.hidden = false
}

function handleSearch() {
  if (!searchKeyword.value.trim()) return
  router.push({
    name: 'Search',
    query: {
      keyword: searchKeyword.value.trim(),
      platform: filters.platform || undefined
    }
  })
}

function applyFilters() {
  currentPage.value = 1
  loadHome()
}

function onPageChange(p) {
  currentPage.value = p
  loadHome()
  // 翻页后滚到内容顶部，提升体验
  document.querySelector('.home-content-v2')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

async function loadHome() {
  loading.value = true
  try {
    const res = await statsApi.home({
      platform: filters.platform || undefined,
      page: currentPage.value,
      page_size: pageSize,
      price_min: filters.price_min === '' || filters.price_min == null ? undefined : filters.price_min,
      price_max: filters.price_max === '' || filters.price_max == null ? undefined : filters.price_max,
      sort_by: filters.sort_by
    })
    home.stats = res.stats
    // 首页仅展示 8 条
    home.feed = (res.feed || []).slice(0, pageSize)
    home.platform_stats = res.platform_stats || {}
    home.category_tree = res.category_tree || []
    home.platform_names = res.platform_names || {}
    home.platform_colors = res.platform_colors || {}
    // 若后端返回了真实分页字段则用之；否则回退到 feed 长度（旧后端不会分页，所以仅有当前页一页）
    if (res.total_count != null) {
      totalCount.value = Number(res.total_count) || 0
    } else {
      totalCount.value = (res.feed || []).length
    }
    if (Number.isFinite(Number(res.current_page))) {
      currentPage.value = Number(res.current_page)
    }
  } catch (e) {
    const msg = e?.response?.data?.message || e?.message || '首页数据加载失败'
    flashStore.addMessage('error', String(msg))
  } finally {
    loading.value = false
  }
}

onMounted(loadHome)
</script>

<style scoped>
/* ============ Hero 精简 ============ */
.hero-compact {
  padding: 1rem 4% 0.75rem !important; /* 覆盖全局 .hero 的 3rem 6% 4rem */
}
.hero-inner-compact {
  display: block !important; /* 覆盖全局 .hero-layout 的 grid */
  max-width: 1280px !important;
  margin: 0 auto;
}
.hero-compact :deep(.hero-title) {
  font-size: clamp(1.4rem, 2.2vw, 1.85rem);
  line-height: 1.18;
  margin-bottom: 0.7rem;
  margin-top: 0.2rem;
}
/* 合并后的同一行 chip 流：在"快速跳转"前后留一点视觉分隔 */
.search-card-compact :deep(.hot-searches-label-2nd) {
  margin-left: 0.4rem;
  padding-left: 0.6rem;
  border-left: 1px solid rgba(255, 255, 255, 0.12);
}
.search-card-compact {
  padding: 1rem 1.1rem 1.1rem;
}
.search-box-large {
  display: flex;
  gap: 0.75rem;
  align-items: stretch;
  flex-wrap: nowrap;
  margin-bottom: 0.6rem;
}
.search-card-compact :deep(.hot-searches) {
  margin-bottom: 0.75rem;
}

/* ============ 主体布局：左右两栏 ============ */
.home-main-compact {
  padding-top: 0.5rem;
  padding-bottom: 1rem;
}
.home-layout-v2 {
  display: flex;
  gap: 1rem;
  align-items: flex-start;
  max-width: 1280px;
  margin: 0 auto;
}

/* 左侧分类 180px：position+z-index 确保浮出面板始终覆盖右侧筛选栏/商品区 */
.cat-side-v2 {
  flex: 0 0 180px;
  width: 180px;
  padding: 0.75rem 0.6rem;
  align-self: stretch;
  position: relative;
  z-index: 30;
}
.cat-side-v2:hover {
  z-index: 100;
}
.cat-side-head {
  display: flex;
  align-items: center;
  margin-bottom: 0.5rem;
  padding: 0 0.35rem 0.45rem;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.cat-side-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
}
.cat-side-item {
  position: relative;
}
.cat-side-link {
  display: flex;
  align-items: center;
  padding: 0.45rem 0.7rem;
  border-radius: 8px;
  font-size: 0.88rem;
  color: #cbd5e1;
  text-decoration: none;
  transition: background 0.15s, color 0.15s;
  white-space: nowrap;
  overflow: hidden;
}
.cat-side-link .cat-side-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cat-side-arrow {
  margin-left: 0.4rem;
  font-size: 1rem;
  color: #64748b;
  line-height: 1;
}
.cat-side-link:hover {
  background: rgba(99, 102, 241, 0.14);
  color: #a5b4fc;
}
.cat-side-item:hover .cat-side-link {
  background: rgba(99, 102, 241, 0.18);
  color: #fff;
}
.cat-side-item:hover .cat-side-arrow {
  color: #a5b4fc;
}

/* ===== L1 悬停浮出面板（L2 + L3） ===== */
.cat-flyout-pop {
  display: none;
  position: absolute;
  top: -0.4rem;
  left: calc(100% + 0.5rem);
  width: 640px;
  max-width: 70vw;
  max-height: 70vh;
  overflow-y: auto;
  z-index: 200;
  padding: 0.6rem 0.8rem;
  background: rgba(15, 23, 42, 0.97);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 14px;
  backdrop-filter: blur(10px);
  box-shadow: 0 18px 40px rgba(0, 0, 0, 0.45);
}
/* 桥接 hover 间隙，鼠标横向移动到面板时不丢失 hover */
.cat-flyout-pop::before {
  content: '';
  position: absolute;
  top: 0;
  left: -0.5rem;
  width: 0.5rem;
  height: 100%;
}
.cat-side-item:hover .cat-flyout-pop,
.cat-side-item:focus-within .cat-flyout-pop {
  display: block;
}
.cat-flyout-group {
  display: flex;
  align-items: flex-start;
  gap: 0.7rem;
  padding: 0.4rem 0;
  border-bottom: 1px dashed rgba(255, 255, 255, 0.06);
}
.cat-flyout-group:last-child {
  border-bottom: none;
}
.cat-flyout-l2 {
  flex: 0 0 110px;
  font-weight: 600;
  font-size: 0.85rem;
  color: #fff;
  text-decoration: none;
  padding: 0.18rem 0.3rem;
  border-radius: 6px;
  line-height: 1.4;
}
.cat-flyout-l2:hover {
  background: rgba(99, 102, 241, 0.18);
  color: #a5b4fc;
}
.cat-flyout-l3-wrap {
  flex: 1;
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem 0.45rem;
  min-width: 0;
}
.cat-flyout-l3 {
  font-size: 0.8rem;
  color: #cbd5e1;
  text-decoration: none;
  padding: 0.18rem 0.6rem;
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(255, 255, 255, 0.06);
  border-radius: 999px;
  transition: background 0.15s, color 0.15s, border-color 0.15s;
}
.cat-flyout-l3:hover {
  background: rgba(99, 102, 241, 0.25);
  border-color: rgba(99, 102, 241, 0.4);
  color: #fff;
}
.cat-side-empty {
  padding: 0.6rem;
  color: #64748b;
  font-size: 0.85rem;
  text-align: center;
}

/* 右侧内容 */
.home-content-v2 {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 0.7rem;
}

/* 筛选栏 */
.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem 1rem;
  padding: 0.65rem 0.95rem;
}
.filter-field {
  display: flex;
  align-items: center;
  gap: 0.4rem;
}
.filter-label {
  font-size: 0.85rem;
  color: #94a3b8;
  white-space: nowrap;
}
.filter-sep {
  color: #64748b;
}
.input-mini {
  width: 86px;
  padding: 0.38rem 0.55rem;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: rgba(0, 0, 0, 0.28);
  color: #fff;
  font-size: 0.88rem;
}
.input-mini::placeholder {
  color: rgba(255, 255, 255, 0.32);
}
.filter-submit {
  margin-left: auto;
}

/* 商品标题行 */
.content-header-compact {
  margin-bottom: 0.25rem;
}
.total-tip {
  margin-left: 0.6rem;
  font-size: 0.78rem;
  color: #94a3b8;
  font-weight: 400;
}

/* 2x4 网格 */
.grid-2x4 {
  display: grid;
  grid-template-columns: repeat(4, 1fr) !important;
  grid-template-rows: repeat(2, auto);
  gap: 0.75rem;
}
.home-products-skeleton {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 0.75rem;
}
.home-skeleton-card {
  padding: 0.6rem;
}
/* 1080p 一屏：严格控制商品卡尺寸，确保 2 行 8 个完整展示 */
.grid-2x4 :deep(.home-prod-img),
.grid-2x4 .home-prod-img {
  aspect-ratio: auto !important;
  height: 150px !important;
}
.grid-2x4 :deep(.home-prod-info),
.grid-2x4 .home-prod-info {
  padding: 0.4rem 0.55rem 0.5rem;
}
.grid-2x4 :deep(.home-prod-title),
.grid-2x4 .home-prod-title {
  font-size: 0.78rem;
  margin-bottom: 0.25rem;
  -webkit-line-clamp: 2;
}
.grid-2x4 :deep(.home-prod-price),
.grid-2x4 .home-prod-price {
  font-size: 0.92rem;
}

/* 分页 */
.pager-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.9rem;
  margin-top: 0.5rem;
  padding: 0.4rem 0;
}
.pager-info {
  font-size: 0.82rem;
  color: #94a3b8;
}

.empty-state-compact {
  padding: 2rem 1rem;
}

/* ============ 1080p 响应式：左右布局保持 ============ */
@media (max-width: 1100px) {
  .home-layout-v2 {
    flex-direction: column;
  }
  .cat-side-v2 {
    width: 100%;
    flex: none;
  }
  .cat-side-list {
    flex-direction: row;
    flex-wrap: wrap;
  }
  .cat-side-link {
    min-width: 100px;
  }
  .grid-2x4,
  .home-products-skeleton {
    grid-template-columns: repeat(2, 1fr) !important;
  }
  /* 窄屏时 L1 浮出面板改为内联展开（避免溢出屏幕） */
  .cat-flyout-pop {
    position: static;
    width: 100%;
    max-width: 100%;
    box-shadow: none;
    border: none;
    background: rgba(255, 255, 255, 0.02);
    margin-top: 0.35rem;
  }
}

/* 全局过场动画 fallback */
.home-v2-root {
  position: relative;
  z-index: 1;
}
</style>
