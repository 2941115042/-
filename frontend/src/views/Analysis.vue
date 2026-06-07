<template>
  <div>
    <nav class="breadcrumb-nav page-wrap" style="max-width: 1200px; margin: 0 auto; padding: 0.5rem 1rem 0; font-size: 0.88rem">
      <router-link :to="{ name: 'Home' }">首页</router-link>
      <span class="bc-sep">›</span>
      <span class="bc-current">数据分析</span>
    </nav>

    <div class="page-wrap analysis-page analysis-v2">
      <header class="page-head analysis-center-head">
        <h1>📊 数据分析中心</h1>
        <p class="page-sub">筛选平台与时间范围，查看汇总指标、分类分布与多平台采集趋势。</p>
      </header>

      <form class="analysis-filter-bar glass-card" @submit.prevent="apply">
        <div class="afb-row">
          <span class="afb-label">平台</span>
          <label v-for="p in allPlatforms" :key="p" class="afb-check">
            <input v-model="selectedPlats" type="checkbox" :value="p" /> {{ platformNames[p] || p }}
          </label>
        </div>
        <div class="afb-row">
          <span class="afb-label">时间范围</span>
          <label class="afb-check"><input v-model="days" type="radio" :value="7" /> 近 7 天</label>
          <label class="afb-check"><input v-model="days" type="radio" :value="30" /> 近 30 天</label>
          <label class="afb-check"><input v-model="days" type="radio" :value="90" /> 近 90 天</label>
          <label class="afb-check"><input v-model="days" type="radio" :value="180" /> 近 180 天</label>
          <label class="afb-check"><input v-model="days" type="radio" :value="365" /> 近 365 天</label>
        </div>
        <button type="submit" class="btn-primary">应用筛选</button>
      </form>

      <div v-if="bundle" class="analysis-kpi-wide">
        <div class="analysis-kpi-card">
          <span class="analysis-kpi-label">商品总数</span><span class="analysis-kpi-value">{{ bundle.totals.product_count }}</span>
        </div>
        <div class="analysis-kpi-card">
          <span class="analysis-kpi-label">周期内价格记录</span><span class="analysis-kpi-value">{{ bundle.totals.price_records }}</span>
        </div>
        <div class="analysis-kpi-card">
          <span class="analysis-kpi-label">活跃商品（有打点）</span><span class="analysis-kpi-value">{{ bundle.totals.active_products }}</span>
        </div>
        <div class="analysis-kpi-card">
          <span class="analysis-kpi-label">今日更新</span><span class="analysis-kpi-value">{{ bundle.totals.today_records }}</span>
        </div>
      </div>

      <div v-if="bundle" class="analysis-layout-v2 dash-layout">
        <aside class="analysis-side-v2 panel dash-side glass-card" aria-label="数据分析导航">
          <div class="dash-side-head">
            <span>导航</span>
          </div>
          <ul class="dash-side-list">
            <li
              v-for="nav in navSections"
              :key="nav.id"
              class="dash-side-item"
              :class="{ active: activeSection === nav.id }"
            >
              <a
                :href="`#${nav.id}`"
                class="dash-side-link"
                @click.prevent="goSection(nav.id)"
              >
                <span class="dash-side-name">{{ nav.label }}</span>
                <span class="dash-side-dot" aria-hidden="true"></span>
              </a>
            </li>
          </ul>
        </aside>
        <main class="analysis-main-v2">
          <section
            v-show="activeSection === 'sec-l1'"
            id="sec-l1"
            class="panel"
          >
            <h2>各一级分类商品关联数</h2>
            <p class="chart-note">基于 product_categories 与分类树回溯到一级。</p>
            <div ref="chartL1El" class="ech-box analysis-ech-tall"></div>
          </section>
          <section
            v-show="activeSection === 'sec-trend'"
            id="sec-trend"
            class="panel"
          >
            <h2>多平台采集趋势</h2>
            <p class="chart-note">每日新增价格打点次数。</p>
            <div ref="chartTrendEl" class="ech-box analysis-ech-tall"></div>
          </section>
          <section
            v-show="activeSection === 'sec-hot'"
            id="sec-hot"
            class="panel"
          >
            <h2>热门活跃商品 TOP3</h2>
            <div class="sub-table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>商品</th>
                    <th>平台</th>
                    <th>当前价</th>
                    <th>打点次数</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(row, i) in hotActivityTop" :key="row.product_id">
                    <td>{{ i + 1 }}</td>
                    <td>
                      <router-link :to="{ name: 'ProductDetail', params: { id: row.product_id } }">{{ row.title }}</router-link>
                    </td>
                    <td>{{ platformNames[row.platform] || row.platform }}</td>
                    <td>
                      <span v-if="row.cur_price != null">&yen;{{ Number(row.cur_price).toFixed(2) }}</span>
                      <span v-else>—</span>
                    </td>
                    <td>{{ row.activity_score }}</td>
                  </tr>
                  <tr v-if="!hotActivityTop.length">
                    <td colspan="5">暂无数据</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
        </main>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import * as echarts from 'echarts'
import api from '@/api'

const allPlatforms = ['taobao', 'jingdong', 'pinduoduo', 'suning']
const platformNames = { taobao: '淘宝', jingdong: '京东', pinduoduo: '拼多多', suning: '苏宁' }
const selectedPlats = ref([...allPlatforms])
const days = ref(30)
const bundle = ref(null)
const chartL1El = ref(null)
const chartTrendEl = ref(null)
let chartL1 = null
let chartTrend = null

const navSections = [
  { id: 'sec-l1', label: '分类统计' },
  { id: 'sec-trend', label: '采集趋势' },
  { id: 'sec-hot', label: '热门商品' }
]
const activeSection = ref('sec-l1')

// 热门活跃商品仅展示前 3 条（前端裁剪，不改后端）
const hotActivityTop = computed(() => (bundle.value?.hot_activity || []).slice(0, 3))

function goSection(id) {
  if (!id || activeSection.value === id) return
  activeSection.value = id
  // 切换到带图表的 tab 时按需懒加载 / 重测尺寸
  nextTick(() => {
    if (id === 'sec-l1') renderL1Chart()
    else if (id === 'sec-trend') renderTrendChart()
  })
}

function buildQuery() {
  const p = new URLSearchParams()
  p.set('days', String(days.value))
  const plats = selectedPlats.value.length ? selectedPlats.value : allPlatforms
  plats.forEach((x) => p.append('p', x))
  return p.toString()
}

async function fetchData() {
  const qs = buildQuery()
  const data = await api.get(`/analysis/center?${qs}`)
  bundle.value = data
  await nextTick()
  // 只渲染当前激活 tab 的图；其余图等用户切到时按需渲染并显示最新数据
  renderCharts()
}

function chartTheme() {
  const light =
    document.body.classList.contains('light-mode') ||
    document.documentElement.getAttribute('data-theme') === 'light'
  return {
    light,
    text: light ? '#334155' : '#cbd5e1',
    muted: light ? '#64748b' : '#94a3b8',
    split: light ? '#e2e8f0' : 'rgba(255,255,255,0.08)',
    axis: light ? '#94a3b8' : '#64748b'
  }
}

function renderL1Chart() {
  const b = bundle.value
  if (!b || !chartL1El.value) return
  if (!chartL1) chartL1 = echarts.init(chartL1El.value)
  const l1 = b.l1_category_counts || []
  const t = chartTheme()
  chartL1.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 48, right: 16, bottom: 80, top: 24 },
    xAxis: {
      type: 'category',
      data: l1.map((x) => x.name),
      axisLabel: { rotate: 35, color: t.text },
      axisLine: { lineStyle: { color: t.split } }
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      axisLabel: { color: t.muted },
      splitLine: { lineStyle: { color: t.split } }
    },
    series: [{ type: 'bar', data: l1.map((x) => x.count), itemStyle: { color: '#6366f1' } }]
  })
  chartL1.resize()
}

function renderTrendChart() {
  const b = bundle.value
  if (!b || !chartTrendEl.value) return
  if (!chartTrend) chartTrend = echarts.init(chartTrendEl.value)
  const labels = (b.platform_trend && b.platform_trend.labels) || []
  const seriesMap = (b.platform_trend && b.platform_trend.series) || {}
  const platColors = { taobao: '#ea580c', jingdong: '#2563eb', pinduoduo: '#dc2626', suning: '#16a34a' }
  const ser = Object.keys(seriesMap).map((plat) => ({
    name: platformNames[plat] || plat,
    type: 'line',
    smooth: true,
    data: seriesMap[plat] || [],
    itemStyle: { color: platColors[plat] || '#888' }
  }))
  const t = chartTheme()
  chartTrend.setOption({
    tooltip: { trigger: 'axis' },
    legend: { type: 'scroll', top: 0, textStyle: { color: t.text } },
    grid: { left: 48, right: 16, bottom: 40, top: 40 },
    xAxis: {
      type: 'category',
      data: labels,
      axisLabel: { color: t.text },
      axisLine: { lineStyle: { color: t.split } }
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      axisLabel: { color: t.muted },
      splitLine: { lineStyle: { color: t.split } }
    },
    series: ser
  })
  chartTrend.resize()
}

function renderCharts() {
  if (activeSection.value === 'sec-l1') renderL1Chart()
  if (activeSection.value === 'sec-trend') renderTrendChart()
}

async function apply() {
  await fetchData()
}

function onResize() {
  chartL1?.resize()
  chartTrend?.resize()
}

onMounted(async () => {
  window.addEventListener('resize', onResize)
  await fetchData()
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chartL1?.dispose()
  chartTrend?.dispose()
  chartL1 = null
  chartTrend = null
})

</script>

<style scoped>
.page-sub {
  color: var(--text-secondary);
  font-size: 0.95rem;
  margin-top: 0.35rem;
}

/* ============ 仪表盘式左侧导航（与首页分类侧栏视觉一致） ============ */
.dash-layout {
  grid-template-columns: 180px 1fr !important;
  gap: 1rem !important;
}
.dash-side {
  position: sticky;
  top: 72px;
  align-self: start;
  /* 与右侧 .panel 同步使用 1.25rem 内边距，让顶部"导航"与右侧 h2 视觉齐高 */
  padding: 1.25rem 0.85rem !important;
}
.dash-side-head {
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 600;
  font-size: 1.05rem;
  color: #fff;
  padding: 0 0.35rem 0.65rem;
  margin-bottom: 0.5rem;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  /* 与 .panel h2 同字号同 margin-bottom，确保两列首行齐平 */
  line-height: 1;
}
.dash-side-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
}
.dash-side-item {
  position: relative;
}
.dash-side-link {
  display: flex;
  align-items: center;
  padding: 0.5rem 0.75rem;
  border-radius: 8px;
  font-size: 0.88rem;
  color: #cbd5e1;
  text-decoration: none;
  transition: background 0.18s, color 0.18s, transform 0.18s;
  white-space: nowrap;
  overflow: hidden;
  border-left: 3px solid transparent;
}
.dash-side-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
}
.dash-side-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: transparent;
  margin-left: 0.4rem;
  transition: background 0.18s, transform 0.18s;
}
.dash-side-link:hover {
  background: rgba(99, 102, 241, 0.14);
  color: #a5b4fc;
}
.dash-side-item.active .dash-side-link {
  background: linear-gradient(90deg, rgba(99, 102, 241, 0.28), rgba(139, 92, 246, 0.12));
  color: #fff;
  border-left-color: #a5b4fc;
  font-weight: 600;
}
.dash-side-item.active .dash-side-dot {
  background: #a5b4fc;
  transform: scale(1.2);
  box-shadow: 0 0 6px rgba(165, 180, 252, 0.8);
}

/* 让 sticky 在窄屏下退化为正常文档流 */
@media (max-width: 900px) {
  .dash-layout {
    grid-template-columns: 1fr !important;
  }
  .dash-side {
    position: static;
    display: block !important; /* 覆盖全局 .analysis-side-v2 { display: none } */
  }
  .dash-side-list {
    flex-direction: row;
    flex-wrap: wrap;
  }
  .dash-side-link {
    min-width: 100px;
    border-left: none;
    border-bottom: 3px solid transparent;
  }
  .dash-side-item.active .dash-side-link {
    border-left-color: transparent;
    border-bottom-color: #a5b4fc;
  }
}

:global(body.light-mode) .dash-side-head {
  color: #0f172a;
  border-bottom-color: #e2e8f0;
}
:global(body.light-mode) .dash-side-link {
  color: #475569;
}
:global(body.light-mode) .dash-side-link:hover {
  background: #f1f5f9;
  color: #4338ca;
}
:global(body.light-mode) .dash-side-item.active .dash-side-link {
  background: linear-gradient(90deg, #eef2ff, #f5f3ff);
  color: #312e81;
  border-left-color: #6366f1;
}
:global(body.light-mode) .dash-side-item.active .dash-side-dot {
  background: #6366f1;
  box-shadow: none;
}
:global(body.light-mode) .analysis-center-head h1 {
  color: #0f172a;
}

:global(body.light-mode) .analysis-page .analysis-kpi-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
}
:global(body.light-mode) .analysis-page .analysis-kpi-label {
  color: #64748b;
  font-weight: 500;
}
:global(body.light-mode) .analysis-page .analysis-kpi-value {
  color: #0f172a;
  font-weight: 700;
}
:global(body.light-mode) .analysis-page label.afb-check {
  color: #334155;
}
:global(body.light-mode) .analysis-page .panel {
  background: #ffffff;
  border: 1px solid #e2e8f0;
}
:global(body.light-mode) .analysis-page .panel h2 {
  color: #0f172a;
}
:global(body.light-mode) .analysis-page .data-table th {
  color: #475569;
  font-weight: 600;
  background: #f8fafc;
}
:global(body.light-mode) .analysis-page .data-table td {
  color: #1e293b;
}
:global(body.light-mode) .analysis-page .chart-note {
  color: #64748b;
}
</style>
