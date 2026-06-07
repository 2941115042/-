<template>
  <div class="page-wrap">
    <header class="page-head">
      <h1>{{ keyword || '—' }} · 各平台低价</h1>
      <router-link v-if="keyword.trim()" :to="{ name: 'Search', query: { keyword: keyword.trim() } }" class="btn-ghost">返回搜索</router-link>
    </header>

    <el-input v-model="keyword" placeholder="输入搜索关键词" style="max-width: 360px; margin-right: 8px; margin-top: 1rem" @keyup.enter="run" />
    <el-button type="primary" @click="run" :loading="loading" :disabled="loading">搜索各平台最低价</el-button>

    <div v-if="loading" class="compare-state muted">正在搜索中...</div>
    <div v-if="errorState && !loading" class="error-state">
      <el-result icon="error" title="比价失败" sub-title="请求失败，请检查网络后重试">
        <template #extra>
          <el-button type="primary" @click="run">重新搜索</el-button>
        </template>
      </el-result>
    </div>

    <div v-if="!errorState && best && items.length" class="best-banner glass-card">
      <span>当前样本中最低</span>
      <strong>&yen;{{ Number(best.price).toFixed(2) }}</strong>
      <span>{{ PLATFORM_NAMES[best.platform] || best.platform }}</span>
    </div>

    <div v-if="!errorState && searched && !loading && !items.length" class="empty-state glass-card">
      <h3>未找到可比价商品</h3>
      <p>请尝试更换关键词，或先到爬虫中心采集新数据后再比价。</p>
    </div>

    <div v-if="!errorState && searched && !loading && items.length === 1" class="single-platform-tip glass-card">
      当前仅检索到 1 个平台有可用数据，暂时无法形成完整多平台比价。
    </div>

    <div v-if="!errorState && !loading && items.length" class="compare-grid">
      <article v-for="(p, idx) in items" :key="p.id" class="compare-card" :class="{ 'is-best': idx === 0 }">
        <div v-if="idx === 0" class="ribbon">LOW</div>
        <div class="compare-platform" :style="{ background: PLATFORM_COLORS[p.platform] || 'var(--text-secondary)' }">{{ PLATFORM_NAMES[p.platform] || p.platform }}</div>
        <div class="compare-body">
          <img :src="imgSrc(p)" class="compare-img" alt="" referrerpolicy="no-referrer" @error="onImg" />
          <p class="compare-title">{{ (p.title || '').slice(0, 60) }}{{ (p.title || '').length > 60 ? '…' : '' }}</p>
          <p class="compare-price">&yen;{{ p.price != null ? Number(p.price).toFixed(2) : '—' }}</p>
          <router-link :to="{ name: 'ProductDetail', params: { id: p.id }, query: { keyword: kwForLink } }" class="btn-primary sm">详情</router-link>
          <a :href="p.product_url" target="_blank" rel="noopener" class="btn-ghost sm">购买</a>
        </div>
      </article>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { productApi } from '@/api'

const route = useRoute()
const keyword = ref('')
const items = ref([])
const best = ref(null)
const loading = ref(false)
const searched = ref(false)
const errorState = ref(false)

const PLATFORM_NAMES = { taobao: '淘宝', jingdong: '京东', pinduoduo: '拼多多', suning: '苏宁' }
const PLATFORM_COLORS = {
  taobao: 'var(--platform-taobao)',
  jingdong: 'var(--platform-jingdong)',
  pinduoduo: 'var(--platform-pinduoduo)',
  suning: 'var(--platform-suning)'
}

const kwForLink = computed(() => keyword.value.trim())

const ph =
  'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" fill="%23334155"><rect width="100%" height="100%"/></svg>')

function imgSrc(p) {
  if (!p?.main_image) return ph
  const url = String(p.main_image).trim()
  const plats = ['jingdong', 'taobao', 'pinduoduo', 'suning']
  if (plats.includes(p.platform) && url) return `/proxy/img?url=${encodeURIComponent(url)}`
  return url
}

function onImg(e) {
  e.target.src = ph
}

async function run() {
  if (!keyword.value.trim() || loading.value) return
  errorState.value = false
  loading.value = true
  try {
    const res = await productApi.search(keyword.value.trim(), '')
    const rows = res.items || []
    const byPlat = {}
    for (const p of rows) {
      const plat = p.platform
      const price = p.price != null ? Number(p.price) : null
      const cur = byPlat[plat]
      const cp = cur && cur.price != null ? Number(cur.price) : null
      if (!cur || (price != null && (cp == null || price < cp))) byPlat[plat] = p
    }
    const list = Object.values(byPlat)
    list.sort((a, b) => {
      const pa = a.price != null ? Number(a.price) : Infinity
      const pb = b.price != null ? Number(b.price) : Infinity
      return pa - pb
    })
    items.value = list
    best.value = list.length ? list[0] : null
  } catch {
    items.value = []
    best.value = null
    errorState.value = true
  } finally {
    loading.value = false
    searched.value = true
  }
}

onMounted(() => {
  const q = route.query.keyword || ''
  if (q) {
    keyword.value = q
    run()
  }
})
</script>

<style scoped>
.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 1rem;
}
.compare-state {
  margin-top: 1rem;
}
.empty-state,
.single-platform-tip {
  margin-top: 1rem;
  padding: 1rem 1.25rem;
}
.empty-state h3 {
  margin: 0 0 0.5rem;
}
.empty-state p {
  margin: 0;
}
.best-banner {
  margin: 1.25rem 0;
  padding: 1rem 1.25rem;
  display: flex;
  align-items: center;
  gap: 0.75rem;
}
.best-banner strong {
  font-size: 1.35rem;
}
.compare-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 1.25rem;
  margin-top: 1rem;
}
.compare-card {
  position: relative;
  border-radius: 16px;
  overflow: hidden;
  border: 1px solid rgba(0, 0, 0, 0.08);
}
.compare-card.is-best {
  box-shadow: 0 0 0 2px var(--primary-color);
}
.ribbon {
  position: absolute;
  top: 10px;
  right: -28px;
  background: var(--price-color);
  color: var(--text-on-primary);
  font-size: 10px;
  font-weight: 700;
  padding: 4px 2rem;
  transform: rotate(45deg);
  z-index: 2;
}
.compare-platform {
  padding: 0.5rem 0.75rem;
  color: var(--text-on-primary);
  font-weight: 600;
  font-size: 0.9rem;
}
.compare-body {
  padding: 1rem;
  background: var(--card-bg);
}
.compare-img {
  width: 100%;
  height: 140px;
  object-fit: cover;
  border-radius: 8px;
}
.compare-title {
  font-size: 0.88rem;
  line-height: 1.35;
  margin: 0.75rem 0 0.5rem;
  min-height: 2.6em;
}
.compare-price {
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--price-color);
  margin-bottom: 0.75rem;
}
.compare-body .btn-primary.sm,
.compare-body .btn-ghost.sm {
  display: inline-block;
  margin-right: 0.5rem;
  margin-top: 0.25rem;
}
</style>
