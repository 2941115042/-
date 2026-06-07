<template>
  <div class="page-wrap">
    <nav class="breadcrumb-nav" aria-label="面包屑">
      <router-link :to="{ name: 'Home' }">首页</router-link>
      <template v-for="(b, i) in breadcrumbs" :key="b.id">
        <span class="bc-sep">›</span>
        <router-link v-if="i < breadcrumbs.length - 1" :to="{ name: 'Category', params: { id: b.id } }">{{ b.name }}</router-link>
        <span v-else class="bc-current">{{ b.name }}</span>
      </template>
    </nav>

    <header class="page-head">
      <h1>{{ leafName }}</h1>
    </header>

    <form class="category-filters glass-card" @submit.prevent="applyFilters">
      <label
        >品牌关键词 <input v-model="filters.brand" type="text" placeholder="选填，品牌或简称" class="input-md"
      /></label>
      <label
        >平台
        <select v-model="filters.platform" class="select-inline">
          <option value="">全部</option>
          <option value="jingdong">京东</option>
          <option value="taobao">淘宝</option>
          <option value="pinduoduo">拼多多</option>
          <option value="suning">苏宁</option>
        </select>
      </label>
      <label
        >最低价 <input v-model.number="filters.pmin" type="number" step="0.01" class="input-md" style="width: 100px"
      /></label>
      <label
        >最高价 <input v-model.number="filters.pmax" type="number" step="0.01" class="input-md" style="width: 100px"
      /></label>
      <label
        >排序
        <select v-model="filters.sort" class="select-inline">
          <option value="price_asc">价格升序</option>
          <option value="price_desc">价格降序</option>
          <option value="date_desc">最新记录</option>
        </select>
      </label>
      <button type="submit" class="btn-primary sm">筛选</button>
    </form>

    <div v-if="items.length" class="home-products-grid category-grid">
      <router-link
        v-for="p in items"
        :key="p.id + '-' + p.platform"
        class="home-prod-card"
        :to="{ name: 'ProductDetail', params: { id: p.id }, query: { keyword: (p.title || '').slice(0, 24) } }"
      >
        <div class="home-prod-img">
          <template v-if="imgSrc(p)">
            <img
              v-show="!imgFailed.has(p.id)"
              class="home-prod-thumb"
              :src="imgSrc(p)"
              alt=""
              loading="lazy"
              referrerpolicy="no-referrer"
              @error="() => markImgFail(p.id)"
            />
          </template>
          <div v-show="!imgSrc(p) || imgFailed.has(p.id)" class="home-prod-placeholder" data-img-fallback>暂无图片</div>
          <span class="plat-pill" :style="{ '--pc': platformColors[p.platform] || '#666' }">{{ platformNames[p.platform] || p.platform }}</span>
        </div>
        <div class="home-prod-info">
          <h4 class="home-prod-title">{{ (p.title || '').slice(0, 48) }}{{ (p.title || '').length > 48 ? '…' : '' }}</h4>
          <div class="home-prod-bottom">
            <span v-if="p.price != null && Number(p.price) > 0" class="home-prod-price">&yen;{{ Number(p.price).toFixed(2) }}</span>
            <span v-else class="home-prod-price home-prod-price-muted">暂无报价</span>
          </div>
        </div>
      </router-link>
    </div>
    <div v-else class="empty-state glass-card">
      <p>该分类下暂无商品（需先采集数据并完成自动分类）。</p>
      <router-link :to="{ name: 'Crawler' }" class="btn-primary">爬虫中心</router-link>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { categoryApi } from '@/api'
import { useFlashStore } from '@/stores/flash'

const route = useRoute()
const flashStore = useFlashStore()
const router = useRouter()

const breadcrumbs = ref([])
const items = ref([])
const imgFailed = ref(new Set())

const platformNames = { taobao: '淘宝', jingdong: '京东', pinduoduo: '拼多多', suning: '苏宁' }
const platformColors = { taobao: '#ea580c', jingdong: '#2563eb', pinduoduo: '#dc2626', suning: '#16a34a' }

const filters = ref({
  brand: '',
  platform: '',
  pmin: undefined,
  pmax: undefined,
  sort: 'price_asc'
})

const leafName = computed(() => (breadcrumbs.value.length ? breadcrumbs.value[breadcrumbs.value.length - 1].name : '分类'))

function markImgFail(id) {
  const s = new Set(imgFailed.value)
  s.add(id)
  imgFailed.value = s
}

function imgSrc(p) {
  if (!p?.main_image) return ''
  const url = String(p.main_image).trim()
  const plats = ['jingdong', 'taobao', 'pinduoduo', 'suning']
  if (plats.includes(p.platform) && url) return `/proxy/img?url=${encodeURIComponent(url)}`
  return url
}

function syncFiltersFromRoute() {
  filters.value = {
    brand: (route.query.brand || '').toString(),
    platform: (route.query.platform || '').toString(),
    pmin: route.query.pmin != null && route.query.pmin !== '' ? Number(route.query.pmin) : undefined,
    pmax: route.query.pmax != null && route.query.pmax !== '' ? Number(route.query.pmax) : undefined,
    sort: (route.query.sort || 'price_asc').toString()
  }
}

async function load() {
  imgFailed.value = new Set()
  const id = Number(route.params.id)
  const data = await categoryApi.products(id, {
    brand: filters.value.brand || undefined,
    platform: filters.value.platform || undefined,
    pmin: filters.value.pmin,
    pmax: filters.value.pmax,
    sort: filters.value.sort || 'price_asc'
  })
  breadcrumbs.value = data.breadcrumbs || []
  items.value = data.items || []
}

function applyFilters() {
  router.replace({
    path: route.path,
    query: {
      brand: filters.value.brand || undefined,
      platform: filters.value.platform || undefined,
      pmin: filters.value.pmin != null && filters.value.pmin !== '' ? String(filters.value.pmin) : undefined,
      pmax: filters.value.pmax != null && filters.value.pmax !== '' ? String(filters.value.pmax) : undefined,
      sort: filters.value.sort && filters.value.sort !== 'price_asc' ? filters.value.sort : undefined
    }
  })
}

watch(
  () => route.fullPath,
  async () => {
    syncFiltersFromRoute()
    try {
      await load()
    } catch (e) {
      breadcrumbs.value = []
      items.value = []
      const msg = e?.response?.data?.message || e?.message || '加载分类商品失败'
      flashStore.addMessage('error', String(msg))
    }
  },
  { immediate: true }
)
</script>
