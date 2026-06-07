<template>
  <div>
    <div v-if="userStore.mode === 'user'" class="page-wrap crawler-user-hint mode-user-crawler-hint glass-card">
      <p class="page-sub">当前为<strong>用户模式</strong>，爬虫与任务面板已隐藏。点击导航栏右侧 <strong>「管理模式」</strong> 可切换。</p>
    </div>

    <div v-show="userStore.mode === 'admin'" class="crawler-admin-root">
      <div class="page-wrap">
        <header class="page-head">
          <h1>爬虫管理</h1>
          <p class="page-sub">多平台 <strong>并行</strong> 采集；下方实时进度与样例条目均来自本次任务返回。</p>
        </header>

        <div class="crawler-grid">
          <section class="panel">
            <h2>新建任务</h2>
            <form id="crawl-form" class="crawl-form" @submit.prevent="onSubmit">
              <label for="crawl-kw">关键词</label>
              <input id="crawl-kw" v-model="formKw" type="text" required placeholder="如 iPhone 15" />
              <label for="crawl-pages">每平台最大页数</label>
              <input id="crawl-pages" v-model.number="formPages" type="number" min="1" max="10" />
              <fieldset class="plat-checks">
                <legend>平台（可多选，留空则全选）</legend>
                <label v-for="p in ALL_PLATFORMS" :key="p" class="plat-check-label">
                  <input v-model="formPlats" type="checkbox" :value="p" />
                  <span class="plat-logo-slot" style="width: 22px; height: 22px">
                    <img v-if="platIcons[p]" :src="platIcons[p]" :alt="platNames[p]" class="plat-logo-img" loading="lazy" />
                  </span>
                  <span class="plat-check-name">{{ platNames[p] }}</span>
                </label>
              </fieldset>
              <button type="submit" class="btn-primary" :disabled="submitting">启动采集</button>
            </form>
            <p class="hint">{{ crawlMsg }}</p>
          </section>

          <section class="panel panel-wide">
            <h2>当前 / 近期任务</h2>
            <div id="task-monitors">
              <div v-for="m in monitors" :key="m.id" class="task-monitor-slot">
                <div class="task-card" :class="'task-' + (m.task?.status || 'pending')">
                  <div class="task-head">
                    <span v-if="isRunning(m.task)" class="task-spinner" aria-hidden="true"></span>
                    <strong>#{{ m.id }}</strong> {{ m.task?.keyword || '' }} · <em>{{ m.task?.status }}</em>
                    <span v-if="m.task?.created_at" class="task-time"> · {{ formatDateTime(m.task.created_at) }}</span>
                    <span v-if="!isRunning(m.task)" class="task-pct">{{ overallPct(m.task) }}%</span>
                    <button v-if="m.task?.status === 'success'" type="button" class="btn-view-data" @click="openDataModal(m.id, m.task?.keyword || '')">查看数据</button>
                  </div>
                  <div class="task-bar" :class="{ 'is-indeterminate is-active': isRunning(m.task) }">
                    <i v-if="isRunning(m.task)" class="progress-indeterminate"></i>
                    <i v-else :style="{ width: overallPct(m.task) + '%' }"></i>
                  </div>
                  <div class="plat-progress-list" v-html="progressBarsHtml(m.task)"></div>
                  <div v-if="m.task?.status === 'success' && m.task?.result_summary?.samples" v-html="samplesBlockHtml(m.task.result_summary)"></div>
                  <pre v-if="m.task?.status === 'failed' && m.task?.error_message" class="task-err">{{ m.task.error_message }}</pre>
                  <pre v-else-if="m.task?.error_message && m.task?.status !== 'failed'" class="task-err">{{ m.task.error_message }}</pre>
                </div>
              </div>
            </div>
          </section>
        </div>
      </div>

      <div v-show="modalOpen" id="data-modal" class="data-modal">
        <div class="data-modal-overlay" @click="closeModal"></div>
        <div class="data-modal-box data-modal-wide">
          <div class="data-modal-header">
            <h3 id="modal-title">{{ modalTitle }}</h3>
            <div class="data-modal-controls">
              <select id="modal-sort" v-model="modalSort" @change="loadModalData">
                <option value="price_asc">价格 ↑ 低→高</option>
                <option value="price_desc">价格 ↓ 高→低</option>
              </select>
              <span class="modal-count">{{ modalCountText }}</span>
              <button type="button" class="modal-close" @click="closeModal">&times;</button>
            </div>
          </div>
          <div class="data-modal-split">
            <aside class="modal-plat-sidebar" aria-label="按平台筛选">
              <button type="button" class="modal-plat-item" :class="{ active: modalSelectedPlat === '' }" @click="selectModalPlat('')">
                <span class="plat-all-label">全部平台</span><em>{{ modalTotal }}</em>
              </button>
              <button
                v-for="p in PLAT_ORDER"
                :key="p"
                type="button"
                class="modal-plat-item"
                :class="{ active: modalSelectedPlat === p, 'modal-plat-item--zero': (modalPlatformCounts[p] || 0) === 0 }"
                @click="selectModalPlat(p)"
              >
                <span class="plat-logo-slot" style="width: 22px; height: 22px">
                  <img v-if="platIcons[p]" :src="platIcons[p]" :alt="platNames[p]" class="plat-logo-img" loading="lazy" />
                </span>
                <span class="plat-side-name">{{ platNames[p] }}</span>
                <em>{{ modalPlatformCounts[p] || 0 }}</em>
              </button>
            </aside>
            <div class="modal-plat-pane">
              <p v-if="modalLoading" class="hint">加载中…</p>
              <template v-else>
                <div v-if="!modalFilteredItems.length" class="modal-empty" v-html="modalEmptyHtml"></div>
                <div v-for="(item, idx) in modalFilteredItems" v-else :key="idx" class="modal-product-card">
                  <a class="modal-product-main" :href="item.product_url || '#'" target="_blank" rel="noopener">
                    <img v-if="modalImgSrc(item)" class="modal-product-img" :src="modalImgSrc(item)" alt="" referrerpolicy="no-referrer" @error="(e) => (e.target.style.display = 'none')" />
                    <div v-else class="modal-product-img"></div>
                    <div class="modal-product-info">
                      <div class="modal-product-title">{{ item.title || '无标题' }}</div>
                      <div class="modal-product-meta">{{ item.shop_name || '' }}{{ item.sales_volume ? ' · ' + item.sales_volume : '' }}</div>
                    </div>
                    <div class="modal-product-right">
                      <div class="modal-product-price" v-html="formatItemPriceHtml(item)"></div>
                      <div class="modal-plat-logo-wrap">
                        <span class="plat-logo-slot" style="width: 26px; height: 26px">
                          <img v-if="platIcons[item.platform]" :src="platIcons[item.platform]" :alt="platNames[item.platform]" class="plat-logo-img" loading="lazy" />
                        </span>
                        <span class="modal-plat-caption">{{ platNames[item.platform] || item.platform }}</span>
                      </div>
                    </div>
                  </a>
                  <div v-if="modalExtraInner(item)" class="modal-product-extra" v-html="modalExtraInner(item)"></div>
                </div>
              </template>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { crawlApi } from '@/api'
import { useUserStore } from '@/stores/user'
import { useFlashStore } from '@/stores/flash'
import { formatDateTime, formatPrice } from '@/utils/formatters'

const userStore = useUserStore()
const flashStore = useFlashStore()

const PLAT_ORDER = ['taobao', 'jingdong', 'pinduoduo', 'suning']
const ALL_PLATFORMS = [...PLAT_ORDER]
const platNames = { taobao: '淘宝', jingdong: '京东', pinduoduo: '拼多多', suning: '苏宁' }
const platColors = { taobao: '#ea580c', jingdong: '#2563eb', pinduoduo: '#dc2626', suning: '#16a34a' }
const platIcons = {
  taobao: '/static/images/platforms/taobao.png',
  jingdong: '/static/images/platforms/jingdong.png',
  pinduoduo: '/static/images/platforms/pinduoduo.png',
  suning: '/static/images/platforms/suning.png'
}

const formKw = ref('')
const formPages = ref(2)
const formPlats = ref([])
const submitting = ref(false)
const crawlMsg = ref('')

const monitors = ref([])

const modalOpen = ref(false)
const modalTaskId = ref(null)
const modalKeyword = ref('')
const modalSort = ref('price_asc')
const modalSelectedPlat = ref('')
const modalAllItems = ref([])
const modalPlatformCounts = ref({})
const modalTotal = ref(0)
const modalRawTotal = ref(0)
const modalIngested = ref(0)
const modalLoading = ref(false)

const modalTitle = computed(() => (modalKeyword.value ? `${modalKeyword.value} — 商品数据` : '商品数据'))
const modalCountText = computed(() => `获取数据 ${modalRawTotal.value} 条 — 入库数据 ${modalIngested.value} 条`)

const modalFilteredItems = computed(() => {
  const sort = modalSort.value
  let a = [...modalAllItems.value]
  if (sort === 'price_desc') a.sort((x, y) => (parseFloat(y.price) || 0) - (parseFloat(x.price) || 0))
  else a.sort((x, y) => (parseFloat(x.price) || 0) - (parseFloat(y.price) || 0))
  if (modalSelectedPlat.value) return a.filter((i) => i.platform === modalSelectedPlat.value)
  return a
})

const modalEmptyHtml = computed(() => {
  if (modalSelectedPlat.value) {
    const name = platNames[modalSelectedPlat.value] || modalSelectedPlat.value
    return `「${name}」下暂无匹配商品<p class="run-hint">若需京东、拼多多数据，请在<strong>新建任务</strong>时勾选对应平台并完成采集；仅苏宁任务只会写入苏宁商品。</p>`
  }
  return '暂无数据'
})

function isRunning(t) {
  return t && (t.status === 'pending' || t.status === 'running')
}

function mergedProgress(platforms, progress) {
  const order = platforms && platforms.length ? platforms : progress ? Object.keys(progress) : []
  const pairs = []
  for (const k of order) {
    const v = (progress && progress[k]) || { status: 'pending', label: '等待中' }
    pairs.push([k, v])
  }
  return pairs
}

function barWidthForPlat(v) {
  if (v.status === 'done') return 100
  if (v.status === 'error') return 100
  if (v.status === 'running') {
    const pt = Number(v.page_total) || 0
    const pc = Number(v.page_cur)
    if (pt > 0 && !Number.isNaN(pc) && pc > 0) return Math.min(99, Math.round((100 * Math.min(pc, pt)) / pt))
    return null
  }
  return 12
}

function overallPct(t) {
  if (!t) return 0
  if (t.status === 'success') return 100
  if (t.status === 'failed') return 100
  const platforms = t.platforms || []
  const progress = t.progress || {}
  if (!platforms.length) return t.status === 'running' ? 45 : t.status === 'pending' ? 8 : 20
  let acc = 0
  for (const p of platforms) {
    const pe = progress[p] || {}
    const st = pe.status
    if (st === 'done' || st === 'error') acc += 1
    else if (st === 'running') {
      const pt = Number(pe.page_total) || 0
      const pc = Number(pe.page_cur) || 0
      if (pt > 0 && pc > 0) acc += Math.min(1, pc / pt)
      else acc += 0.08
    } else acc += 0.1
  }
  return Math.min(99, Math.round((acc / platforms.length) * 100))
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function platIconImg(key, size) {
  const src = platIcons[key] || ''
  const alt = platNames[key] || key || ''
  const w = size || 22
  if (!src) {
    return `<span class="plat-logo-slot" style="width:${w}px;height:${w}px"><span class="plat-fallback-dot" style="width:${w - 4}px;height:${w - 4}px;border-radius:6px;background:${platColors[key] || '#888'}" title="${escapeHtml(alt)}"></span></span>`
  }
  return `<span class="plat-logo-slot" style="width:${w}px;height:${w}px"><img class="plat-logo-img" src="${escapeHtml(src)}" alt="${escapeHtml(alt)}" loading="lazy"></span>`
}

function platformIngestedList(t, platformKey, v) {
  if (t.status === 'success' && t.result_summary && t.result_summary.ingested_by_platform) {
    const full = t.result_summary.ingested_by_platform[platformKey]
    if (full && full.length) return full
  }
  return v && v.ingested_preview ? v.ingested_preview : []
}

function rowThumbSrc(it) {
  const s = (it.main_image || '').trim()
  if (!s) return ''
  if (it.platform === 'jingdong' || s.includes('360buyimg') || s.includes('jdcdn')) {
    return '/proxy/img?url=' + encodeURIComponent(s)
  }
  return s
}

function platformIngestDrawer(t, k, v) {
  const items = platformIngestedList(t, k, v)
  if (!items.length) {
    return '<details class="plat-ingest-drawer"><summary class="plat-ingest-sum"><span class="plat-ingest-arrow" aria-hidden="true">▾</span></summary><div class="plat-ingest-body plat-ingest-empty">暂无入库商品</div></details>'
  }
  let rows = ''
  for (const it of items) {
    const ts = rowThumbSrc(it)
    const thumb = ts
      ? `<img class="plat-ingest-thumb" src="${escapeHtml(ts)}" alt="" referrerpolicy="no-referrer" onerror="this.style.visibility='hidden'">`
      : '<div class="plat-ingest-thumb"></div>'
    let pr = '--'
    if (it.price != null && it.price !== '') {
      const n = Number(it.price)
      pr = Number.isNaN(n) ? '--' : formatPrice(n)
    }
    const href = escapeHtml(it.product_url || '#')
    const tit = escapeHtml((it.title || '').slice(0, 120))
    rows += `<a class="plat-ingest-row" href="${href}" target="_blank" rel="noopener">${thumb}<span class="plat-ingest-row-info"><span class="plat-ingest-row-title">${tit}</span><span class="plat-ingest-row-price">${escapeHtml(pr)}</span></span></a>`
  }
  return `<details class="plat-ingest-drawer" onclick="event.stopPropagation();"><summary class="plat-ingest-sum"><span class="plat-ingest-arrow" aria-hidden="true">▾</span></summary><div class="plat-ingest-body">${rows}</div></details>`
}

function progressBarsHtml(t) {
  if (!t) return '<p class="hint">等待进度…</p>'
  const progress = t.progress || {}
  const platforms = t.platforms || []
  const entries = mergedProgress(platforms, progress)
  if (!entries.length) return '<p class="hint">等待进度…</p>'
  let html = ''
  for (const [k, v] of entries) {
    const w = barWidthForPlat(v)
    const platLabel = platNames[k] || k
    const brun = v.status === 'running'
    const ind = brun && w == null
    const smallText = brun ? escapeHtml(v.label || '') || '采集中...' : escapeHtml(v.label || '')
    const barCls = ind ? 'is-indeterminate' : brun ? 'is-active' : ''
    const iCls = ind ? 'progress-indeterminate' : brun ? 'is-shimmer' : ''
    const iStyle = ind ? '' : `style="width:${w}%"`
    const drawer = platformIngestDrawer(t, k, v)
    html += `<div class="plat-progress-row"><div class="plat-progress-main-col">`
    html += `<div class="plat-progress-head" title="${escapeHtml(platLabel)}">${platIconImg(k, 24)}<span class="plat-name-inline">${escapeHtml(platLabel)}</span></div>`
    html += `<div class="bar ${barCls}"><i class="${iCls}" ${iStyle}></i></div>`
    html += `<small>${smallText}</small>`
    html += `</div>${drawer}</div>`
  }
  return html
}

function samplesBlockHtml(summary) {
  if (!summary || !summary.samples) return ''
  let h = '<div class="sample-grid">'
  for (const [plat, rows] of Object.entries(summary.samples)) {
    const ptitle = platNames[plat] || plat
    h += `<div class="sample-col"><h4 class="sample-plat-h">${platIconImg(plat, 24)}<span>${escapeHtml(ptitle)}</span></h4><ul>`
    for (const r of (rows || []).slice(0, 5)) {
      h += `<li><span class="sp-price">${escapeHtml(formatPrice(r.price))}</span> ${escapeHtml((r.title || '').slice(0, 40))}</li>`
    }
    h += '</ul></div>'
  }
  h += '</div>'
  return h
}

function upsertMonitor(id, task) {
  const arr = monitors.value.slice()
  const i = arr.findIndex((m) => m.id === id)
  if (i >= 0) arr[i] = { id, task }
  else arr.push({ id, task })
  monitors.value = arr
}

async function pollTask(id) {
  try {
    const t = await crawlApi.getTask(id)
    upsertMonitor(id, t)
    if (t.status === 'pending' || t.status === 'running') {
      setTimeout(() => pollTask(id), 1200)
    }
  } catch {
    setTimeout(() => pollTask(id), 2500)
  }
}

// 防重复提交
let _crawlSubmitInFlight = false

async function onSubmit() {
  if (_crawlSubmitInFlight) return
  const kw = formKw.value.trim()
  if (!kw) return
  _crawlSubmitInFlight = true
  submitting.value = true
  crawlMsg.value = '提交中…'
  try {
    const body = { keyword: kw, max_pages: formPages.value || 2 }
    if (formPlats.value.length) body.platforms = formPlats.value
    const data = await crawlApi.createTask(body)
    const id = data.id
    flashStore.addMessage('success', `任务 #${id} 已创建`)
    crawlMsg.value = `任务 #${id} 已创建`
    monitors.value = [{ id, task: data }, ...monitors.value.filter((m) => m.id !== id)]
    pollTask(id)
  } catch (e) {
    const msg = e?.response?.data?.error || e?.message || '创建失败'
    flashStore.addMessage('error', String(msg))
    crawlMsg.value = '失败: ' + msg
  } finally {
    submitting.value = false
    _crawlSubmitInFlight = false
  }
}

function openDataModal(taskId, keyword) {
  modalTaskId.value = taskId
  modalKeyword.value = keyword || ''
  modalSelectedPlat.value = ''
  modalOpen.value = true
  loadModalData()
}

function closeModal() {
  modalOpen.value = false
}

function selectModalPlat(p) {
  modalSelectedPlat.value = p
}

async function loadModalData() {
  if (!modalTaskId.value) return
  modalLoading.value = true
  try {
    const data = await crawlApi.taskProducts(modalTaskId.value, { sort: modalSort.value })
    let items = [...(data.items || [])]
    if (modalSort.value === 'price_desc') items.sort((x, y) => (parseFloat(y.price) || 0) - (parseFloat(x.price) || 0))
    else items.sort((x, y) => (parseFloat(x.price) || 0) - (parseFloat(y.price) || 0))
    modalAllItems.value = items
    modalPlatformCounts.value = data.platform_counts || {}
    modalTotal.value = data.total || 0
    modalIngested.value = data.ingested_total != null ? data.ingested_total : data.total || 0
    modalRawTotal.value = data.raw_total != null && data.raw_total > 0 ? data.raw_total : modalIngested.value
  } catch {
    flashStore.addMessage('error', '加载任务商品失败')
    modalAllItems.value = []
  } finally {
    modalLoading.value = false
  }
}

function modalImgSrc(item) {
  const s = (item.main_image || '').trim()
  if (!s) return ''
  if (item.platform === 'jingdong' || s.includes('360buyimg') || s.includes('jdcdn')) {
    return '/proxy/img?url=' + encodeURIComponent(s)
  }
  return s
}

function formatItemPriceHtml(item) {
  const pv = item.price
  if (pv == null || pv === '') return '<span class="modal-price-muted">暂无报价</span>'
  const n = Number(pv)
  if (Number.isNaN(n) || n === 0) return '<span class="modal-price-muted">暂无报价</span>'
  let h = formatPrice(n)
  const origRaw = item.original_price
  if (origRaw != null && Number(origRaw) > 0) h += `<span class="modal-product-price-small">${formatPrice(origRaw)}</span>`
  return h
}

function modalExtraInner(item) {
  const beaten = Array.isArray(item.beaten_by) ? item.beaten_by : []
  const krRaw = (item.kept_reason && String(item.kept_reason).trim()) || ''
  const kr = krRaw === '评分更高' ? '' : krRaw
  let compareBlock = ''
  if (beaten.length) {
    let inner = ''
    for (const b of beaten) {
      let bp = '--'
      if (b.price != null && b.price !== '') {
        const num = Number(b.price)
        bp = Number.isNaN(num) ? '--' : formatPrice(num)
      }
      inner += `<li class="modal-compare-item"><span class="modal-compare-title">${escapeHtml(b.title || '')}</span><span class="modal-compare-meta">${escapeHtml(bp)} · ${escapeHtml(b.reason || '')}</span></li>`
    }
    compareBlock = `<details class="modal-compare"><summary class="modal-compare-sum">未入库数据 ▼</summary><ul class="modal-compare-list">${inner}</ul></details>`
  }
  const krHtml = beaten.length && kr ? `<div class="modal-kept-reason">${escapeHtml(kr)}</div>` : ''
  const extra = (krHtml + compareBlock).trim()
  return extra || ''
}

function onKeyEsc(e) {
  if (e.key === 'Escape') closeModal()
}

onMounted(async () => {
  document.addEventListener('keydown', onKeyEsc)
  try {
    const r = await crawlApi.listTasks(5)
    for (const t of r.items || []) {
      if (monitors.value.some((m) => m.id === t.id)) continue
      monitors.value.push({ id: t.id, task: t })
      pollTask(t.id)
    }
  } catch {
    /* handled by axios */
  }
})

onBeforeUnmount(() => document.removeEventListener('keydown', onKeyEsc))
</script>

<style scoped>
.task-monitor-slot {
  margin-bottom: 1rem;
}
.task-time {
  color: var(--text-secondary);
  font-size: 12px;
}

:global(body.light-mode) .crawler-admin-root .task-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
}
:global(body.light-mode) .crawler-admin-root .task-head {
  color: #1e293b;
}
:global(body.light-mode) .crawler-admin-root .task-head strong {
  color: #0f172a;
}
:global(body.light-mode) .crawler-admin-root .task-head em {
  color: #64748b;
  font-style: normal;
}
:global(body.light-mode) .crawler-admin-root .task-pct {
  color: #4f46e5;
  font-weight: 600;
}
:global(body.light-mode) .crawler-admin-root .task-card :deep(small),
:global(body.light-mode) .crawler-admin-root .task-card :deep(.plat-name-inline) {
  color: #334155;
}
</style>

<style src="../styles/crawler.css"></style>
