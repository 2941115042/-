<template>
  <div v-loading="loading" class="page-wrap detail-shell detail-shell-compact">
    <div v-if="errorState" class="error-state">
      <el-result icon="error" title="加载失败" sub-title="商品详情加载失败，请检查网络后重试">
        <template #extra>
          <el-button type="primary" @click="load">重新加载</el-button>
        </template>
      </el-result>
    </div>
    <template v-if="data">
      <nav class="breadcrumb-row detail-bc-top" aria-label="面包屑">
        <router-link :to="{ name: 'Home' }">首页</router-link>
        <template v-if="detailKeyword">
          <span class="bc-sep">›</span>
          <router-link :to="{ name: 'Search', query: { keyword: detailKeyword } }">搜索「{{ detailKeyword.slice(0, 24) }}{{ detailKeyword.length > 24 ? '…' : '' }}」</router-link>
        </template>
        <span class="bc-sep">›</span>
        <span class="bc-current">商品详情</span>
      </nav>

      <div class="detail-hero-grid">
        <div class="detail-hero-visual-col">
          <div class="detail-main-visual">
            <img
              v-if="heroImg"
              :src="heroImg"
              :alt="(data.sel_product?.title || '商品').slice(0, 200)"
              class="detail-img-400"
              loading="lazy"
              referrerpolicy="no-referrer"
              @error="onHeroError"
            />
            <div v-show="!heroImgOk" class="ph ph-400" data-img-fallback>📦</div>
          </div>

          <section v-if="showCompareStrip" class="compare-strip detail-compare-below-hero">
            <div class="strip-head">
              <span>同款低价参考</span>
              <small>当前选款见大图 · 默认优先展示您从列表点入的链接；亦可在组内跳平台</small>
            </div>
            <div class="strip-items">
              <a
                v-for="(p, idx) in data.compare_group"
                :key="p.id"
                href="#"
                class="strip-item"
                :class="{ active: p.id === data.sel_id, 'is-lowest': idx === 0 }"
                :style="{ '--c': platformColors[p.platform] }"
                @click.prevent="goProductInGroup(p)"
              >
                <template v-if="p.main_image">
                  <img :src="imgSrc(p)" alt="" referrerpolicy="no-referrer" @error="onStripImgError" />
                  <span class="strip-fallback" style="display: none; font-size: 10px; opacity: 0.7">暂无</span>
                </template>
                <span class="strip-plat">{{ platformNames[p.platform] || p.platform }}</span>
                <b v-if="p.price != null && Number(p.price) > 0">{{ formatPrice(Math.round(Number(p.price))) }}</b>
                <b v-else class="muted">价格待定</b>
                <i v-if="idx === 0" class="low-tag">低</i>
              </a>
            </div>
          </section>

          <section v-if="guessLikePreview.length" class="detail-guess-sidebar glass-card" aria-label="猜你喜欢">
            <h3 class="detail-guess-sidebar-title">猜你喜欢</h3>
            <div class="guess-mini-grid">
              <a
                v-for="s in guessLikePreview"
                :key="'gs' + s.id"
                href="#"
                class="guess-mini-card"
                @click.prevent="goProductCard(s, true)"
              >
                <div class="guess-mini-img">
                  <img
                    v-if="s.main_image"
                    :src="imgSrc(s)"
                    alt=""
                    loading="lazy"
                    referrerpolicy="no-referrer"
                    @error="onCardImg"
                  />
                  <div v-else class="guess-mini-placeholder">无图</div>
                </div>
                <div class="guess-mini-meta">
                  <span class="guess-mini-plat">{{ platformNames[s.platform] || s.platform }}</span>
                  <span class="guess-mini-title">{{ guessLikeTitle(s) }}</span>
                  <span v-if="s.price != null && Number(s.price) > 0" class="guess-mini-price">{{ formatPrice(Math.round(Number(s.price))) }}</span>
                  <span v-else class="guess-mini-price muted">待定</span>
                </div>
              </a>
            </div>
          </section>
        </div>

        <div class="detail-hero-info-col">
          <div class="detail-info-below glass-card">
            <span class="plat-pill lg" :data-plat="data.sel_product?.platform">{{ platformNames[data.sel_product?.platform] || data.sel_product?.platform }}</span>
            <h1 class="detail-title-full">{{ data.sel_product?.title }}</h1>
            <div class="detail-price-block">
              <span v-if="data.display_price != null" class="detail-price-big" aria-label="当前价格">{{ formatPrice(data.display_price) }}</span>
              <span v-else class="muted">价格待定</span>
              <span v-if="data.historical_min && data.historical_min > 0" class="detail-hist-low">
                历史最低 <span class="hist-num">{{ formatPrice(data.historical_min) }}</span><span class="hist-arrow" aria-hidden="true">↓</span>
              </span>
            </div>
            <div v-if="data.sel_product?.shop_name" class="detail-shop-line">店铺：{{ data.sel_product.shop_name }}</div>
            <div class="detail-actions-row detail-actions-3">
              <a :href="data.sel_product?.product_url" target="_blank" rel="noopener" class="btn-primary" aria-label="前往电商平台购买">🛒 去购买</a>
              <a v-if="detailKeyword" href="#price-chart" class="btn-secondary">📊 查看趋势</a>
              <template v-if="userStore.isLoggedIn && detailKeyword">
                <form class="detail-subscribe-form" @submit.prevent="submitSubscribe">
                  <input v-model="subTarget" type="number" class="input-target-mini" step="0.01" min="0" placeholder="目标价" />
                  <button type="submit" class="btn-secondary" aria-label="加入价格订阅">🔔 订阅</button>
                </form>
              </template>
              <router-link v-else-if="!userStore.isLoggedIn && detailKeyword" :to="{ name: 'Login', query: { redirect: route.fullPath } }" class="btn-secondary">登录后订阅</router-link>
              <p v-else-if="userStore.isLoggedIn && !detailKeyword" class="detail-subscribe-hint muted sm">
                订阅需携带搜索场景：请从<strong>搜索结果</strong>点入本页（地址栏含 <code>?keyword=</code>），系统据此跨平台比价。
              </p>
            </div>
          </div>

          <section id="price-chart" class="chart-card chart-card-forecast panel detail-price-chart-aside">
            <div class="forecast-head">
              <div class="forecast-head-main">
                <h2>商品历史价</h2>
                <div class="mmb-quick-card">
                  <a
                    class="btn-secondary sm mmb-quick-link"
                    href="https://s.manmanbuy.com/pc/search/result"
                    target="_blank"
                    rel="noopener"
                  >
                    前往慢慢买历史价格搜索页
                  </a>
                  <button
                    type="button"
                    class="btn-secondary sm mmb-quick-link mmb-quick-fetch"
                    :disabled="mmbFetching || !data?.sel_id"
                    @click="fetchManmanbuy"
                    :title="data?.sel_id ? '触发后端调用慢慢买爬虫并写入历史价' : '商品未就绪'"
                  >
                    {{ mmbFetching ? '获取中…' : '获取商品历史数据' }}
                  </button>
                </div>
                <p
                  v-if="mmbHint"
                  class="mmb-hint sm"
                  :class="`mmb-hint-${mmbHint.level || 'warning'}`"
                  role="status"
                >
                  {{ mmbHint.text }}
                </p>
              </div>
              <div class="forecast-horizon" role="group" aria-label="预测天数">
                <button type="button" class="fh-btn" :class="{ 'is-on': forecastDays === 7 }" @click="setForecastDays(7)">7 天</button>
                <button type="button" class="fh-btn" :class="{ 'is-on': forecastDays === 30 }" @click="setForecastDays(30)">30 天</button>
              </div>
            </div>
            <div ref="chartForecastEl" class="ech-box detail-price-chart-canvas"></div>
          </section>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, watch, onMounted, onBeforeUnmount, computed, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { productApi, subscriptionApi } from '@/api'
import { useUserStore } from '@/stores/user'
import { useFlashStore } from '@/stores/flash'
import { formatPrice } from '@/utils/formatters'

const MMB_GRAY = 'rgb(156, 163, 175)'
const FC_ORANGE = 'rgb(249, 115, 22)'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const flashStore = useFlashStore()

const loading = ref(false)
const errorState = ref(false)
const data = ref(null)
const chartMultiEl = ref(null)
const chartForecastEl = ref(null)
const forecastDays = ref(7)
const subTarget = ref('')
const mmbFetching = ref(false)
const heroImgOk = ref(true)
const mmbInsight = ref(null)
const mmbHint = ref(null)

let chartMulti = null
let chartForecast = null

const detailKeyword = computed(() => (data.value?.keyword || '').trim())
const showCompareStrip = computed(() => detailKeyword.value && (data.value?.compare_group?.length || 0) > 0)

const platformNames = computed(() => ({
  taobao: '淘宝',
  jingdong: '京东',
  pinduoduo: '拼多多',
  suning: '苏宁',
  ...(data.value?.platform_names || {})
}))

const platformColors = computed(() => ({
  taobao: 'var(--platform-taobao)',
  jingdong: 'var(--platform-jingdong)',
  pinduoduo: 'var(--platform-pinduoduo)',
  suning: 'var(--platform-suning)',
  ...(data.value?.platform_colors || {})
}))

const heroImg = computed(() => {
  const p = data.value?.sel_product
  if (!p?.main_image) return ''
  return imgSrc(p)
})

const mmbResolvedTitle = computed(() => {
  const t1 = data.value?.manmanbuy_status?.matched_title
  if (t1 && String(t1).trim()) return String(t1).trim()
  const t2 = mmbInsight.value?.matched_title
  if (t2 && String(t2).trim()) return String(t2).trim()
  const t3 = data.value?.sel_product?.title
  return String(t3 || '').trim() || '—'
})

const mmbDetailUrl = computed(() => {
  const u1 = data.value?.manmanbuy_status?.mmb_detail_url
  if (u1 && String(u1).trim()) return String(u1).trim()
  const u2 = mmbInsight.value?.mmb_detail_url
  if (u2 && String(u2).trim()) return String(u2).trim()
  return ''
})

const platPriceRows = computed(() => {
  const g = data.value?.compare_group || []
  const minP = data.value?.compare_min_price
  const minNum = minP != null ? Number(minP) : null
  return g.map((p) => {
    const price = p.price != null ? Number(p.price) : null
    const valid = price != null && price > 0
    const diff = minNum != null && valid ? price - minNum : null
    const isLow = minNum != null && valid && Math.abs(price - minNum) < 0.01
    return { ...p, price: valid ? price : null, diff, isLow }
  })
})

const guessLikePreview = computed(() => {
  const g = data.value?.guess_like || []
  return Array.isArray(g) ? g.slice(0, 8) : []
})

function mergeTableTitle(row) {
  const t = (row?.title || '').trim()
  if (t.length <= 42) return t || '—'
  return `${t.slice(0, 42)}…`
}

function shortText(txt, n = 56) {
  const t = String(txt || '').trim()
  if (!t) return '—'
  if (t.length <= n) return t
  return `${t.slice(0, n)}…`
}

function mmbChangeText(meta) {
  if (!meta || meta.change_since_prev == null || Number.isNaN(Number(meta.change_since_prev))) {
    return '暂无可对比历史点'
  }
  const delta = Number(meta.change_since_prev)
  const sign = delta > 0 ? '+' : delta < 0 ? '' : '±'
  const pct =
    meta.change_rate_percent != null && !Number.isNaN(Number(meta.change_rate_percent))
      ? `（${Number(meta.change_rate_percent) > 0 ? '+' : ''}${Number(meta.change_rate_percent).toFixed(2)}%）`
      : ''
  return `${meta.change_direction_label || '变动'} ${sign}${delta.toFixed(2)}元${pct}`
}

function guessLikeTitle(s) {
  const t = (s?.title || '').trim()
  if (t.length <= 30) return t || '—'
  return `${t.slice(0, 30)}…`
}

function imgSrc(p) {
  if (!p?.main_image) return ''
  const url = String(p.main_image).trim()
  if (!url) return ''
  const plats = ['jingdong', 'taobao', 'pinduoduo', 'suning']
  if (plats.includes(p.platform) && !url.startsWith('data:')) {
    return `/proxy/img?url=${encodeURIComponent(url)}`
  }
  return url
}

function goProductInGroup(p) {
  const kw = detailKeyword.value
  router.push({ name: 'ProductDetail', params: { id: p.id }, query: kw ? { keyword: kw } : {} })
}

function goProductCard(s, guess = false) {
  const kw = detailKeyword.value || (guess ? (s.title || '').slice(0, 16) : '')
  router.push({ name: 'ProductDetail', params: { id: s.id }, query: kw ? { keyword: kw } : {} })
}

function onStripImgError(e) {
  e.target.style.display = 'none'
  const n = e.target.nextElementSibling
  if (n) n.style.display = 'inline-flex'
}

function onHeroError() {
  heroImgOk.value = false
}

function onCardImg(e) {
  e.target.style.display = 'none'
}

watch(heroImg, () => {
  heroImgOk.value = true
})

function seriesHasValues(arr) {
  return arr && arr.some((v) => v != null && v !== '' && !Number.isNaN(Number(v)))
}

function countMultiDaysWithData(multi) {
  const md = multi.dates || []
  const plats = Object.keys(multi.series || {})
  let days = 0
  for (let i = 0; i < md.length; i++) {
    let any = false
    plats.forEach((plat) => {
      const vals = multi.series[plat]
      const v = vals && vals[i]
      if (v != null && v !== '' && !Number.isNaN(Number(v))) any = true
    })
    if (any) days++
  }
  return days
}

function sparseGraphicPair(title, subtext) {
  const secondary = cssVar('--text-secondary')
  return [
    { type: 'text', left: 'center', top: '9%', style: { text: title, fill: secondary, fontSize: 14, fontWeight: 600, textAlign: 'center' } },
    { type: 'text', left: 'center', top: '15%', style: { text: subtext, fill: secondary, fontSize: 11, textAlign: 'center' } }
  ]
}

function cssVar(name, fallback = '') {
  if (typeof window === 'undefined') return fallback
  const raw = window.getComputedStyle(document.body).getPropertyValue(name).trim()
  return raw || fallback
}

function yAxisMinZero(ext) {
  if (!ext || ext.min == null) return 0
  return Math.max(0, Math.floor(ext.min * 0.92))
}

function alignSeries(oldDates, values, newDates) {
  const idx = {}
  ;(oldDates || []).forEach((d, i) => {
    idx[d] = i
  })
  return (newDates || []).map((d) => {
    const j = idx[d]
    return j === undefined ? null : values[j] === undefined ? null : values[j]
  })
}

function clampForecastSeries(alignedForecast, historicalPrices) {
  let histMin = null
  ;(historicalPrices || []).forEach((x) => {
    const n = Number(x)
    if (!Number.isNaN(n) && n > 0) histMin = histMin === null ? n : Math.min(histMin, n)
  })
  const soft = histMin != null && histMin > 0 ? histMin * 0.2 : 0
  return (alignedForecast || []).map((v) => {
    if (v == null || v === '' || Number.isNaN(Number(v))) return v
    let x = Math.max(0, Number(v))
    if (soft > 0 && x < soft) x = Math.max(0, histMin * 0.85)
    return x
  })
}

function countValidPointsInSeriesList(seriesList) {
  let n = 0
  ;(seriesList || []).forEach((ser) => {
    ;(ser.data || []).forEach((v) => {
      if (v != null && v !== '' && !Number.isNaN(Number(v))) n++
    })
  })
  return n
}

function countHistValid(h) {
  let n = 0
  ;(h?.prices || []).forEach((p) => {
    if (p != null && !Number.isNaN(Number(p)) && Number(p) > 0) n++
  })
  return n
}

/** 慢慢买序列中最后一个有效点（取日期最大的一条） */
function lastManmanbuyPoint(mmb) {
  const ds = mmb?.dates || []
  const ps = mmb?.prices || []
  let best = null
  for (let i = 0; i < ds.length; i++) {
    const d0 = ds[i]
    const pr = ps[i]
    if (d0 == null || pr == null || pr === '') continue
    const pn = Number(pr)
    if (Number.isNaN(pn) || pn <= 0) continue
    const dStr = String(d0).slice(0, 10)
    if (!best || dStr > best.date) best = { date: dStr, price: pn }
  }
  return best
}

function promoLabelForDate(dateStr, windowDays = 3) {
  const m = String(dateStr).match(/(\d{4})-(\d{2})-(\d{2})/)
  if (!m) return null
  const y = Number(m[1])
  const mo = Number(m[2])
  const d = Number(m[3])
  const dt = new Date(y, mo - 1, d)
  const promos = [
    { label: '618', month: 6, day: 18 },
    { label: '双11', month: 11, day: 11 }
  ]
  for (const c of promos) {
    const t0 = new Date(y, c.month - 1, c.day)
    const diff = Math.round((dt - t0) / 86400000)
    if (Math.abs(diff) <= windowDays) return c.label
  }
  return null
}

function buildPromoMarksAligned(allDates, histAligned, hDates, hPrices, windowDays) {
  const marks = []
  const idx = {}
  allDates.forEach((d, i) => {
    idx[d] = i
  })
  for (let i = 0; i < (hDates || []).length; i++) {
    const pr = hPrices[i]
    if (pr == null || pr === '' || Number.isNaN(Number(pr))) continue
    const ds = hDates[i]
    const label = promoLabelForDate(ds, windowDays)
    if (!label) continue
    const j = idx[ds]
    if (j === undefined) continue
    const yv = histAligned[j]
    if (yv == null || yv === '') continue
    marks.push({
      name: label,
      coord: [ds, yv],
      symbol: 'circle',
      symbolSize: 16,
      itemStyle: { color: cssVar('--accent-danger', 'rgb(239, 68, 68)'), borderColor: cssVar('--text-on-primary', 'rgb(255, 255, 255)'), borderWidth: 1 },
      label: { show: true, formatter: label, color: cssVar('--text-on-primary', 'rgb(255, 255, 255)'), fontSize: 11 }
    })
  }
  return marks
}

function disposeMulti() {
  if (chartMulti) {
    chartMulti.dispose()
    chartMulti = null
  }
}

function disposeForecast() {
  if (chartForecast) {
    chartForecast.dispose()
    chartForecast = null
  }
}

async function load() {
  loading.value = true
  errorState.value = false
  mmbInsight.value = null
  mmbHint.value = null
  forecastDays.value = 7
  try {
    const id = route.params.id
    const q = {
      keyword: route.query.keyword || '',
      focus: route.query.focus || undefined,
      refresh_mmb: route.query.refresh_mmb === '1' ? '1' : undefined
    }
    const d = await productApi.detail(id, q)
    data.value = d
    const title = ((d?.sel_product?.title || '').trim() || '商品详情').slice(0, 24)
    document.title = `${title} - 智比购`
    await renderCharts()
    if (route.query.refresh_mmb === '1') {
      const nq = { ...route.query }
      delete nq.refresh_mmb
      router.replace({ query: nq })
    }
  } catch (e) {
    data.value = null
    errorState.value = true
    document.title = '商品详情 - 智比购'
    const msg = e?.response?.data?.error || e?.response?.data?.message || e?.message || '商品详情加载失败'
    flashStore.addMessage('error', String(msg))
  } finally {
    loading.value = false
  }
}

function setForecastDays(d) {
  if (forecastDays.value === d) return
  forecastDays.value = d
}

function reloadPage() {
  load()
}

function retryMmbQuery() {
  router.replace({ query: { ...route.query, refresh_mmb: '1' } })
}

async function fetchManmanbuy() {
  if (!data.value?.sel_id) return
  mmbFetching.value = true
  try {
    const res = await productApi.manmanbuy(data.value.sel_id, { force: true })
    const nq = { ...route.query }
    delete nq.refresh_mmb
    await router.replace({ query: nq })
    await load()

    // 用户要求：点击「获取商品历史数据」后，若解析等步骤完成但
    // 图表未更新（写入点为 0 / 出错 / 反爬），就把提示常驻显示在卡片内。
    if (res?.success && Number(res?.saved || 0) > 0) {
      flashStore.addMessage('success', `慢慢买数据已更新（写入 ${res.saved} 点），请查看图表`)
      mmbHint.value = null
    } else if (res?.anti_bot_challenge) {
      mmbHint.value = {
        level: 'error',
        text: '慢慢买触发人机验证，请在浏览器完成验证后重试。',
      }
    } else if (res?.error) {
      const errMsg = String(res.error)
      const isLowMatch =
        errMsg.includes('未匹配到') ||
        errMsg.includes('相似度') ||
        errMsg.includes('未能从页面或 OCR')
      const matchedRaw = String(res.matched_title || res.matched_name || '').trim()
      const looksLikeUrl = /^https?:\/\//i.test(matchedRaw)
      const matched =
        matchedRaw && !looksLikeUrl
          ? `（慢慢买最近候选：${matchedRaw.slice(0, 40)}）`
          : ''
      const score =
        res.match_score != null
          ? `[匹配度 ${Number(res.match_score).toFixed(2)}]`
          : ''
      mmbHint.value = {
        level: isLowMatch ? 'warning' : 'error',
        text: `${errMsg} ${score} ${matched}`.trim(),
      }
    } else {
      mmbHint.value = {
        level: 'warning',
        text: '慢慢买请求已完成，但暂未写入新历史点。可稍后再试或前往慢慢买搜索页人工核对。',
      }
    }
  } catch (e) {
    const msg = e?.response?.data?.error || e?.message || '慢慢买拉取失败'
    mmbHint.value = { level: 'error', text: String(msg) }
  } finally {
    mmbFetching.value = false
  }
}

async function submitSubscribe() {
  if (!detailKeyword.value) {
    ElMessage.warning('需要搜索关键词后才能订阅（请从搜索结果进入本页）')
    return
  }
  if (!userStore.isLoggedIn) {
    router.push({ name: 'Login', query: { redirect: route.fullPath } })
    return
  }
  const pid = Number(data.value?.sel_id)
  if (!data.value || !Number.isFinite(pid) || pid <= 0) {
    ElMessage.error('商品未就绪，请刷新页面后再试')
    return
  }
  try {
    const body = { keyword: detailKeyword.value }
    if (subTarget.value) body.target_price = String(subTarget.value)
    const res = await subscriptionApi.subscribe(pid, body)
    const okText =
      (res && res.message) ||
      '已加入订阅；登录时会根据数据库最新价格刷新涨跌。'
    ElMessage.success(okText)
    await userStore.refreshAlerts()
  } catch (e) {
    const msg = e?.response?.data?.error || e?.response?.data?.message || e?.message || '订阅失败'
    ElMessage.error(String(msg))
    flashStore.addMessage('error', String(msg))
  }
}

function copyLink() {
  const u = window.location.href
  if (navigator.clipboard?.writeText) {
    navigator.clipboard.writeText(u).then(() => flashStore.addMessage('success', '链接已复制'))
  }
}

async function renderMultiChart(multi, NAMES, COLORS) {
  await nextTick()
  if (!chartMultiEl.value) return
  const secondary = cssVar('--text-secondary')

  const md = multi.dates || []
  const plats = Object.keys(multi.series || {})
  const lowest = multi.lowest_platform || null
  const series = []

  plats.forEach((plat) => {
    const vals = multi.series[plat]
    if (!seriesHasValues(vals)) return
    const isLow = plat === lowest
    series.push({
      name: NAMES[plat] || plat,
      type: 'line',
      smooth: true,
      showSymbol: true,
      data: vals,
      lineStyle: { width: isLow ? 3 : 2, color: COLORS[plat] },
      itemStyle: { color: COLORS[plat] }
    })
  })

  plats.forEach((plat) => {
    const solid = (multi.mmb_solid || {})[plat]
    if (seriesHasValues(solid)) {
      series.push({
        name: `慢慢买·${NAMES[plat] || plat}（同日）`,
        type: 'line',
        smooth: true,
        showSymbol: true,
        data: solid,
        lineStyle: { width: 2, color: MMB_GRAY, type: 'solid' },
        itemStyle: { color: MMB_GRAY }
      })
    }
    const dashed = (multi.mmb_dashed || {})[plat]
    if (seriesHasValues(dashed)) {
      series.push({
        name: `慢慢买·${NAMES[plat] || plat}（近似）`,
        type: 'line',
        smooth: true,
        showSymbol: true,
        data: dashed,
        lineStyle: { width: 2, type: 'dashed', color: MMB_GRAY },
        itemStyle: { color: MMB_GRAY }
      })
    }
  })

  if (!chartMulti) chartMulti = echarts.init(chartMultiEl.value)

  if (!series.length) {
    chartMulti.setOption(
      {
        title: { text: '暂无同期历史曲线', left: 'center', top: 'middle', textStyle: { color: secondary, fontSize: 13 } }
      },
      { notMerge: true }
    )
    return
  }

  const daysWith = countMultiDaysWithData(multi)
  const sparseM = daysWith > 0 && daysWith < 3
  const symSize = sparseM ? 14 : 6
  series.forEach((s) => {
    s.showSymbol = true
    s.symbolSize = symSize
  })

  chartMulti.setOption(
    {
      backgroundColor: 'transparent',
      title: undefined,
      tooltip: { trigger: 'axis' },
      legend: { type: 'scroll', top: 0, textStyle: { color: secondary } },
      grid: { left: 48, right: 16, bottom: 44, top: sparseM ? 72 : 44 },
      xAxis: {
        type: 'category',
        data: md,
        boundaryGap: sparseM,
        axisLabel: { color: secondary },
        splitLine: { show: false }
      },
      yAxis: {
        type: 'value',
        name: '元',
        min: yAxisMinZero,
        axisLabel: { color: secondary },
        splitLine: { show: false }
      },
      series,
      graphic: sparseM ? sparseGraphicPair('平台价格数据积累中', `仅 ${daysWith} 个日期有打点，继续采集后曲线会更完整`) : []
    },
    { notMerge: true }
  )
}

async function renderForecastChart(selId) {
  await nextTick()
  if (!chartForecastEl.value || !selId) return
  const secondary = cssVar('--text-secondary')
  const accentPrimary = cssVar('--accent-primary')

  const fcRes = await productApi.forecast(selId, forecastDays.value)
  const h = fcRes.historical || { dates: [], prices: [] }
  const mmb = fcRes.manmanbuy || { dates: [], prices: [] }
  mmbInsight.value = fcRes.manmanbuy_meta || null
  const f = fcRes.forecast || { labels: [], prices: [] }

  const lastMmb = lastManmanbuyPoint(mmb)
  const useMmbBridge = false

  let allDates = [
    ...new Set([...(h.dates || []), ...(f.labels || []), ...(mmb.dates || [])])
  ]
  allDates.sort()

  const histAligned = alignSeries(h.dates, h.prices, allDates)
  const mmbAligned = alignSeries(mmb.dates || [], mmb.prices || [], allDates)
  let fcAligned = alignSeries(f.labels || [], f.prices || [], allDates)
  fcAligned = clampForecastSeries(fcAligned, h.prices || [])

  let mmbSolidData = mmbAligned
  let mmbBridgeData = null
  if (useMmbBridge && lastMmb) {
    mmbSolidData = allDates.map((d, i) => {
      const v = mmbAligned[i]
      if (v == null || v === '' || Number.isNaN(Number(v))) return null
      if (d > lastMmb.date) return null
      return Number(v)
    })
  }

  const series = []
  const promoMarks = buildPromoMarksAligned(allDates, histAligned, h.dates || [], h.prices || [], 3)

  if (seriesHasValues(histAligned)) {
    const histSer = {
      name: '历史价格',
      type: 'line',
      smooth: true,
      showSymbol: true,
      data: histAligned,
      lineStyle: { width: 2, color: accentPrimary, type: 'solid' },
      itemStyle: { color: accentPrimary },
      z: 3
    }
    if (promoMarks.length) histSer.markPoint = { data: promoMarks, label: { show: true } }
    series.push(histSer)
  }
  if (seriesHasValues(mmbSolidData)) {
    series.push({
      name: '慢慢买',
      type: 'line',
      smooth: true,
      showSymbol: true,
      data: mmbSolidData,
      lineStyle: { width: 2, color: MMB_GRAY, type: 'solid' },
      itemStyle: { color: MMB_GRAY },
      z: 2
    })
  }
  if (mmbBridgeData && seriesHasValues(mmbBridgeData)) {
    series.push({
      name: '慢慢买',
      type: 'line',
      smooth: false,
      showSymbol: true,
      connectNulls: true,
      data: mmbBridgeData,
      lineStyle: { width: 2, color: MMB_GRAY, type: 'dashed' },
      itemStyle: { color: MMB_GRAY },
      z: 2
    })
  }
  if (seriesHasValues(fcAligned)) {
    series.push({
      name: '预测',
      type: 'line',
      smooth: true,
      showSymbol: true,
      data: fcAligned,
      lineStyle: { width: 2, type: 'dashed', color: FC_ORANGE },
      itemStyle: { color: FC_ORANGE }
    })
  }

  if (!chartForecast) chartForecast = echarts.init(chartForecastEl.value)

  if (!series.length) {
    chartForecast.setOption(
      {
        backgroundColor: 'transparent',
        title: { text: '暂无历史数据', left: 'center', top: 'middle', textStyle: { color: secondary, fontSize: 14 } },
        series: [],
        graphic: []
      },
      { notMerge: true }
    )
    return
  }

  const ptCount = countValidPointsInSeriesList(series)
  const sparse = ptCount > 0 && ptCount < 3
  const boundaryGap = sparse || allDates.length < 4
  const histPointCount = countHistValid(h)
  const hasMmbLine = seriesHasValues(mmbSolidData) || seriesHasValues(mmbBridgeData)

  function forecastAxisTooltipFormatter(params) {
    if (!params || !params.length) return ''
    const head = params[0].axisValue != null ? String(params[0].axisValue) : ''
    const lines = [head]
    let mmbDup = 0
    for (const p of params) {
      const raw = p.data != null ? p.data : p.value
      const empty = raw == null || raw === '' || Number.isNaN(Number(raw))
      let label = p.seriesName != null ? String(p.seriesName) : ''
      if (label === '慢慢买') {
        mmbDup += 1
        if (mmbDup >= 2) label = '慢慢买（至今日）'
      }
      const txt = empty ? '—' : Number(raw).toFixed(2)
      lines.push(`${p.marker || ''}${label}: ${txt}`)
    }
    return lines.join('<br/>')
  }
  const accumGraphic =
    histPointCount > 0 && histPointCount < 3 && !hasMmbLine
      ? [
          {
            type: 'text',
            left: 'center',
            top: '6%',
            style: { text: '数据积累中，更多采集后将展示趋势线', fill: secondary, fontSize: 13, fontWeight: 600, textAlign: 'center' }
          }
        ]
      : []
  const sparseGraphic = sparse ? sparseGraphicPair('价格数据积累中', `当前共 ${ptCount} 个有效价格点，监控与采集持续写入中…`) : []
  const graphic = [...accumGraphic, ...sparseGraphic]

  const mainSeries = series.map((s) => {
    const c = { ...s }
    if (sparse) {
      c.showSymbol = true
      c.symbolSize = Math.max(c.symbolSize || 6, 14)
    }
    return c
  })

  chartForecast.setOption(
    {
      backgroundColor: 'transparent',
      title: undefined,
      tooltip: { trigger: 'axis', formatter: forecastAxisTooltipFormatter },
      legend: { type: 'scroll', top: 0, selectedMode: true, textStyle: { color: secondary } },
      grid: { left: 52, right: 20, bottom: 52, top: sparse || accumGraphic.length ? 96 : 64 },
      xAxis: {
        type: 'category',
        data: allDates,
        boundaryGap,
        axisLabel: { color: secondary },
        splitLine: { show: false }
      },
      yAxis: {
        type: 'value',
        name: '元',
        min: (v) => Math.max(0, v && v.min != null ? v.min * 0.9 : 0),
        axisLabel: { color: secondary },
        splitLine: { show: false }
      },
      series: mainSeries,
      graphic
    },
    { notMerge: true }
  )
}

async function renderCharts() {
  if (!data.value) return

  const NAMES = platformNames.value
  const COLORS = platformColors.value

  const kw = detailKeyword.value
  const sid = data.value.sel_id

  if (!kw) {
    disposeMulti()
  } else {
    const multi = await productApi.compareSeriesDetail(kw)
    await renderMultiChart(multi, NAMES, COLORS)
  }

  await renderForecastChart(sid)
}

watch(
  () => route.fullPath,
  () => load(),
  { immediate: true }
)

watch(forecastDays, async () => {
  if (loading.value || !data.value?.sel_id) return
  await renderForecastChart(data.value.sel_id)
})

onMounted(() => {
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  disposeMulti()
  disposeForecast()
})

function onResize() {
  chartMulti?.resize()
  chartForecast?.resize()
}
</script>

<style scoped>
.mmb-fetch-btn {
  margin-top: 0.35rem;
}
.forecast-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 1rem;
  flex-wrap: wrap;
}
.forecast-head-main {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.55rem;
  flex: 1 1 auto;
  min-width: 0;
}
.forecast-head-main h2 {
  margin: 0;
}
.mmb-quick-card {
  display: inline-flex;
  align-items: center;
  gap: 0.6rem;
  flex-wrap: wrap;
}
.mmb-quick-link {
  text-decoration: none;
}
.mmb-quick-fetch {
  border: 0;
  cursor: pointer;
  font: inherit;
}
.mmb-quick-fetch:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.mmb-hint {
  margin: 0;
  padding: 0.45rem 0.7rem;
  border-radius: 0.5rem;
  line-height: 1.5;
  font-size: 0.82rem;
  max-width: 100%;
}
.mmb-hint-warning {
  background: rgba(245, 158, 11, 0.12);
  color: rgb(180, 83, 9);
  border: 1px solid rgba(245, 158, 11, 0.35);
}
.mmb-hint-error {
  background: rgba(239, 68, 68, 0.12);
  color: rgb(185, 28, 28);
  border: 1px solid rgba(239, 68, 68, 0.35);
}

/* Hero 信息列下方的历史价走势卡片：与商品大图同高 */
.detail-price-chart-aside {
  margin-top: 0;
}
.detail-price-chart-aside .forecast-head {
  align-items: flex-start;
}
.detail-price-chart-canvas {
  width: 100%;
  height: 380px;
}
.mmb-insight-line {
  margin-top: 0.35rem;
  color: var(--text-secondary);
}
.similar-scroller {
  display: flex;
  gap: 1rem;
  overflow-x: auto;
  padding-bottom: 0.5rem;
  scroll-snap-type: x proximity;
}
.similar-scroller .home-prod-card {
  flex: 0 0 220px;
  scroll-snap-align: start;
}
.hub-diff-low {
  color: var(--success-color);
  font-weight: 600;
}
.hub-diff-plus {
  color: var(--price-color);
}
.detail-guess-sidebar {
  padding: 0.65rem 0.75rem;
  border-radius: 14px;
  margin-top: 0.65rem;
}
.detail-guess-sidebar-title {
  font-size: 0.82rem;
  font-weight: 600;
  color: var(--text-secondary);
  margin: 0 0 0.5rem;
  letter-spacing: 0.02em;
}
.guess-mini-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.5rem;
}
.guess-mini-card {
  display: flex;
  gap: 0.45rem;
  align-items: flex-start;
  padding: 0.4rem;
  border-radius: 10px;
  text-decoration: none;
  color: inherit;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(148, 163, 184, 0.12);
  transition: background 0.15s ease, border-color 0.15s ease;
}
.guess-mini-card:hover {
  background: rgba(255, 255, 255, 0.07);
  border-color: rgba(129, 140, 248, 0.35);
}
.guess-mini-img {
  flex: 0 0 52px;
  width: 52px;
  height: 52px;
  border-radius: 8px;
  overflow: hidden;
  background: rgba(0, 0, 0, 0.25);
}
.guess-mini-img img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.guess-mini-placeholder {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.65rem;
  color: var(--text-secondary);
}
.guess-mini-meta {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
}
.guess-mini-plat {
  font-size: 0.65rem;
  color: var(--text-secondary);
}
.guess-mini-title {
  font-size: 0.72rem;
  line-height: 1.35;
  color: var(--text-primary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.guess-mini-price {
  font-size: 0.75rem;
  font-weight: 700;
  color: var(--price-color);
}
.guess-mini-price.muted {
  font-weight: 500;
  color: var(--text-secondary);
}
@media (max-width: 960px) {
  .guess-mini-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
.plat-price-table-wrap {
  margin-top: 1.25rem;
}
.detail-subscribe-form {
  display: inline-flex;
  gap: 0.35rem;
  align-items: center;
}
.fh-btn {
  padding: 0.35rem 0.75rem;
  border-radius: 8px;
  border: 1px solid var(--border-color);
  background: var(--bg-secondary);
  color: var(--text-secondary);
  font-size: 0.8rem;
  cursor: pointer;
}
.fh-btn.is-on {
  border-color: var(--primary-color);
  background: var(--primary-light);
  color: var(--primary-color);
}
.chart-note.sm {
  font-size: 0.8rem;
}
.table-row-min {
  background: rgba(34, 197, 94, 0.08);
}
tr.is-min {
  font-weight: 600;
}

:global(body.light-mode) .guess-mini-card {
  background: var(--bg-tertiary);
  border-color: var(--border-color);
}

:global(body.light-mode) .guess-mini-card:hover {
  background: var(--primary-light);
  border-color: var(--primary-color);
}

:global(body.light-mode) .guess-mini-img {
  background: var(--card-bg);
}

:global(body.light-mode) .guess-mini-title {
  color: var(--text-primary);
}

:global(body.light-mode) .guess-mini-price {
  color: var(--price-color);
}

:global(body.light-mode) .guess-mini-price.muted,
:global(body.light-mode) .guess-mini-plat {
  color: var(--text-secondary);
}

:global(body.light-mode) .fh-btn {
  border-color: var(--border-color);
  background: var(--card-bg);
  color: var(--text-primary);
}

:global(body.light-mode) .fh-btn.is-on {
  border-color: var(--primary-color);
  background: var(--primary-light);
  color: var(--primary-color);
}
</style>
