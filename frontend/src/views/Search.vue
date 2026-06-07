<template>
  <div class="page-wrap">
    <nav class="breadcrumb-nav" aria-label="面包屑">
      <router-link :to="{ name: 'Home' }">首页</router-link>
      <span class="bc-sep">›</span>
      <span v-if="keyword.trim()" class="bc-current">搜索「{{ keyword.slice(0, 40) }}{{ keyword.length > 40 ? '…' : '' }}」</span>
      <span v-else-if="platform" class="bc-current">{{ PLATFORM[platform] || platform }} · 搜索</span>
      <span v-else class="bc-current">搜索</span>
    </nav>
    <header class="page-head">
      <h1 class="search-page-title">{{ searchHeadline }}</h1>
      <p v-if="platformOnlyHint" class="search-hint muted">{{ platformOnlyHint }}</p>
      <form class="toolbar-form" @submit.prevent="runSearch">
        <el-input v-model="keyword" placeholder="输入商品关键词" class="input-md" clearable />
        <el-select v-model="platform" placeholder="平台" clearable style="width: 140px">
          <el-option label="全部" value="" />
          <el-option label="淘宝" value="taobao" />
          <el-option label="京东" value="jingdong" />
          <el-option label="拼多多" value="pinduoduo" />
          <el-option label="苏宁" value="suning" />
        </el-select>
        <el-button type="primary" native-type="submit" :loading="loading" :disabled="loading">搜索</el-button>
        <router-link v-if="keyword.trim()" :to="{ name: 'Compare', query: { keyword: keyword.trim() } }" class="btn-ghost">比价看板</router-link>
      </form>
    </header>

    <div v-if="errorState && !loading" class="error-state">
      <el-result icon="error" title="搜索失败" sub-title="请检查网络后重试">
        <template #extra>
          <el-button type="primary" @click="runSearch">重新搜索</el-button>
        </template>
      </el-result>
    </div>

    <section v-if="!errorState && !items.length" class="search-enrich glass-card" aria-label="搜索引导">
      <template v-if="searched && keyword.trim()">
        <h3>未找到匹配商品</h3>
        <p class="enrich-tips">
          可更换关键词、切换平台，或从下方热门词快速再搜。需要新数据可打开
          <router-link :to="{ name: 'Crawler' }">爬虫中心</router-link>。
        </p>
      </template>
      <template v-else>
        <h3>试试这些热门词</h3>
        <p class="enrich-tips">
          在上方输入关键词并搜索；也可先去
          <router-link :to="{ name: 'Home' }">首页</router-link>
          用分类导航，或打开
          <router-link :to="{ name: 'Crawler' }">爬虫中心</router-link>
          采集新数据。
        </p>
      </template>
      <div class="enrich-tags">
        <button v-for="t in quickTags" :key="t" type="button" class="tag-chip" @click="applyQuickTag(t)">{{ t }}</button>
      </div>
      <div v-if="homeSnap" class="preview-stats">
        库内约 <strong>{{ homeSnap.stats?.product_count ?? '—' }}</strong> 条商品 · 今日价格入库
        <strong>{{ homeSnap.stats?.today_records ?? '—' }}</strong> 条
      </div>
      <div v-if="previewDrops.length" class="mini-drops">
        <a
          v-for="d in previewDrops"
          :key="d.id + '-' + d.platform"
          href="#"
          class="mini-drop"
          @click.prevent="goDrop(d)"
        >
          <span>{{ (d.title || '').slice(0, 40) }}{{ (d.title || '').length > 40 ? '…' : '' }}</span>
          <span class="md-price">{{ formatPrice(d.price) }} · {{ PLATFORM[d.platform] || d.platform }}</span>
        </a>
      </div>
    </section>

    <!-- 骨架屏 -->
    <div v-if="!errorState && loading" class="products-grid skeleton-grid">
      <article v-for="i in 8" :key="i" class="product-card skeleton-card">
        <div class="skeleton-image"></div>
        <div class="product-info">
          <div class="skeleton-pill"></div>
          <div class="skeleton-title"></div>
          <div class="skeleton-title short"></div>
          <div class="skeleton-price"></div>
        </div>
      </article>
    </div>

    <p v-if="!errorState && items.length && !loading" class="meta-line">共 <strong>{{ items.length }}</strong> 条；点图进入详情（含跨平台小图）。</p>

    <div v-if="!errorState && items.length && !loading" class="products-grid">
      <article v-for="p in items" :key="p.id + p.platform" class="product-card">
        <router-link :to="{ name: 'ProductDetail', params: { id: p.id }, query: searchDetailQuery }" class="product-link">
          <img :src="imgSrc(p)" class="product-image" alt="" referrerpolicy="no-referrer" @error="onImgErr" />
        </router-link>
        <div class="product-info">
          <span class="plat-pill" :data-plat="p.platform">{{ PLATFORM[p.platform] || p.platform }}</span>
          <router-link :to="{ name: 'ProductDetail', params: { id: p.id }, query: searchDetailQuery }" class="title-link">
            <h3>{{ (p.title || '').slice(0, 56) }}{{ (p.title || '').length > 56 ? '…' : '' }}</h3>
          </router-link>
          <div class="price-row">
            <span v-if="priceVal(p) != null" class="price-strong">{{ formatPrice(priceVal(p)) }}</span>
            <span v-else class="muted">暂无价格</span>
            <span v-if="origPriceShow(p)" class="price-original">{{ formatPrice(origPriceShow(p)) }}</span>
          </div>
          <div class="card-actions">
            <router-link :to="{ name: 'ProductDetail', params: { id: p.id }, query: searchDetailQuery }" class="btn-ghost sm">详情</router-link>
            <a :href="p.product_url" target="_blank" rel="noopener" class="btn-primary sm">去购买</a>
          </div>
        </div>
      </article>
    </div>
  </div>
</template>

<script setup>
import { ref, watch, onMounted, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { productApi, statsApi } from '@/api'
import { formatPrice } from '@/utils/formatters'

const route = useRoute()
const router = useRouter()
const keyword = ref('')
const platform = ref('')
const items = ref([])
const searched = ref(false)
const loading = ref(false)
const errorState = ref(false)
const homeSnap = ref(null)
const quickTags = ['iPhone 15', '蓝牙耳', '面膜', '笔记本', '运动鞋', '空调', '鼠标', '数据线']
const ph =
  'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80" fill="%232d3561"><rect width="100%" height="100%"/></svg>')
const PLATFORM = { taobao: '淘宝', jingdong: '京东', pinduoduo: '拼多多', suning: '苏宁' }

const searchHeadline = computed(() => {
  const k = keyword.value.trim()
  if (k) return `「${k}」`
  if (platform.value && PLATFORM[platform.value]) return `在 ${PLATFORM[platform.value]} 搜索`
  if (platform.value) return `按平台搜索`
  return '搜索商品'
})

const platformOnlyHint = computed(() => {
  if (!keyword.value.trim() && platform.value) {
    return `已从首页「快速入口」限定平台；请输入关键词后点击搜索。`
  }
  return ''
})

const searchDetailQuery = computed(() => {
  const q = {}
  const k = keyword.value.trim()
  if (k) q.keyword = k
  if (platform.value) q.platform = platform.value
  return q
})

const previewDrops = computed(() => (homeSnap.value?.today_drops || []).slice(0, 6))

function applyQuickTag(t) {
  keyword.value = t
  void runSearch()
}

function goDrop(d) {
  router.push({
    name: 'ProductDetail',
    params: { id: d.id },
    query: { keyword: keyword.value.trim() || (d.title || '').slice(0, 14) }
  })
}

async function loadHomeSnap() {
  try {
    homeSnap.value = await statsApi.home(platform.value)
  } catch {
    homeSnap.value = null
  }
}

function priceVal(p) {
  const n = Number(p?.price)
  if (Number.isFinite(n) && n > 0) return n
  return null
}

function origPriceShow(p) {
  const o = Number(p?.original_price)
  const cur = priceVal(p)
  if (!Number.isFinite(o) || o <= 0) return null
  if (cur != null && o > cur) return o
  return null
}

function imgSrc(p) {
  if (!p?.main_image) return ph
  const url = String(p.main_image).trim()
  const plats = ['jingdong', 'taobao', 'pinduoduo', 'suning']
  if (plats.includes(p.platform) && url) return `/proxy/img?url=${encodeURIComponent(url)}`
  return url || ph
}

function onImgErr(e) {
  const d = Object.assign(document.createElement('div'), { className: 'product-placeholder', textContent: '📦' })
  e.target.replaceWith(d)
}

async function runSearch() {
  if (!keyword.value.trim() || loading.value) return
  errorState.value = false
  loading.value = true
  try {
    const res = await productApi.search(keyword.value.trim(), platform.value)
    items.value = res.items || []
    searched.value = true
    router.replace({ query: { keyword: keyword.value.trim(), platform: platform.value || undefined } })
  } catch {
    items.value = []
    searched.value = true
    errorState.value = true
  } finally {
    loading.value = false
  }
}

function syncFromRoute() {
  keyword.value = (route.query.keyword || '').toString()
  platform.value = (route.query.platform || '').toString()
}

onMounted(() => {
  syncFromRoute()
  void loadHomeSnap()
  if (keyword.value.trim()) runSearch()
})

watch(
  () => [route.query.keyword, route.query.platform],
  () => {
    syncFromRoute()
    void loadHomeSnap()
    if (keyword.value.trim()) runSearch()
  }
)
</script>

<style scoped>
.toolbar-form {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
  margin-top: 0.75rem;
}
.search-page-title {
  font-size: clamp(1.25rem, 2.5vw, 1.75rem);
  font-weight: 600;
  margin: 0;
  line-height: 1.35;
  min-height: 1.35em;
  color: var(--text-primary);
}
.search-hint {
  margin: 0.5rem 0 0;
  font-size: 0.9rem;
}
.meta-line {
  margin-top: 1rem;
  color: var(--text-secondary);
}
.card-actions {
  display: flex;
  gap: 0.5rem;
  margin-top: 0.5rem;
}
.empty-hint {
  margin-top: 1.5rem;
  color: var(--text-secondary);
}
.search-enrich {
  margin-top: 1.25rem;
  padding: 1.15rem 1.25rem;
}
.search-enrich h3 {
  font-size: 0.95rem;
  margin: 0 0 0.65rem;
  color: var(--text-primary);
  font-weight: 600;
}
.search-enrich .enrich-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin: 0.85rem 0 0;
}
.search-enrich .tag-chip {
  padding: 0.35rem 0.75rem;
  border-radius: 999px;
  border: 1px solid rgba(129, 140, 248, 0.35);
  background: rgba(99, 102, 241, 0.12);
  color: var(--text-secondary);
  font-size: 0.82rem;
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s;
}
.search-enrich .tag-chip:hover {
  background: rgba(99, 102, 241, 0.22);
  border-color: rgba(165, 180, 252, 0.55);
}
.search-enrich .enrich-tips {
  font-size: 0.85rem;
  color: var(--text-secondary);
  line-height: 1.55;
  margin: 0;
}
.search-enrich .enrich-tips :deep(a) {
  color: var(--accent-primary);
}
.search-enrich .preview-stats {
  margin-top: 1rem;
  padding-top: 0.85rem;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
  font-size: 0.82rem;
  color: var(--text-secondary);
}
.search-enrich .preview-stats strong {
  color: var(--text-primary);
}
.search-enrich .mini-drops {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 0.65rem;
  margin-top: 0.85rem;
}
.search-enrich .mini-drop {
  display: block;
  padding: 0.55rem 0.65rem;
  border-radius: 10px;
  background: rgba(0, 0, 0, 0.2);
  border: 1px solid rgba(255, 255, 255, 0.06);
  text-decoration: none;
  color: var(--text-secondary);
  font-size: 0.78rem;
  line-height: 1.35;
  transition: border-color 0.15s;
}
.search-enrich .mini-drop:hover {
  border-color: rgba(129, 140, 248, 0.35);
}
.search-enrich .mini-drop .md-price {
  color: var(--price-color);
  font-weight: 600;
  margin-top: 0.25rem;
  display: block;
}

:global(body.light-mode) .search-enrich {
  background: var(--card-bg);
  border: 1px solid var(--border-color);
}
:global(body.light-mode) .search-enrich h3 {
  color: var(--text-primary);
}
:global(body.light-mode) .search-enrich .tag-chip {
  background: var(--primary-light);
  border-color: var(--border-color);
  color: var(--text-primary);
}
:global(body.light-mode) .search-enrich .tag-chip:hover {
  background: var(--bg-tertiary);
  border-color: var(--primary-color);
}
:global(body.light-mode) .search-enrich .enrich-tips :deep(a) {
  color: var(--primary-color);
}
:global(body.light-mode) .search-enrich .preview-stats {
  border-top-color: var(--border-color);
}
:global(body.light-mode) .search-enrich .preview-stats strong {
  color: var(--text-primary);
}
:global(body.light-mode) .search-enrich .mini-drop {
  background: var(--bg-tertiary);
  border-color: var(--border-color);
  color: var(--text-primary);
}
:global(body.light-mode) .search-enrich .mini-drop .md-price {
  color: var(--price-color);
}
:global(body.light-mode) .meta-line {
  color: #475569;
}
:global(body.light-mode) .meta-line strong {
  color: #0f172a;
}
</style>
