<template>
  <div class="page-wrap subscriptions-page">
    <header class="page-head">
      <h1>我的订阅</h1>
      <p class="page-sub">
        每次<strong>登录</strong>会按数据库中最新快照比对上次记录，标记涨跌。可设置<strong>目标价</strong>，达到时可在本页查看状态。打开本页会将价格变动提醒标为已读。
      </p>
    </header>

    <p v-if="!loading && !items.length" class="empty-hint glass-card empty-card">
      暂无订阅，在商品详情页（需带搜索关键词）可加入。
    </p>

    <div v-loading="loading" class="table-wrap glass-card subscriptions-table-card">
      <el-table
        v-if="items.length"
        :data="items"
        class="subs-el-table"
        :row-class-name="rowClass"
        stripe
      >
        <el-table-column label="商品" min-width="220">
          <template #default="{ row }">
            <router-link
              class="title-link"
              :to="{ name: 'ProductDetail', params: { id: row.product_id }, query: { keyword: row.keyword } }"
              >{{ row.product_title }}</router-link
            >
          </template>
        </el-table-column>
        <el-table-column prop="keyword" label="关键词" width="130" />
        <el-table-column label="当前参考价" width="110" align="right">
          <template #default="{ row }">
            <span v-if="row.last_price != null">&yen;{{ Number(row.last_price).toFixed(2) }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="历史最低" width="100" align="right">
          <template #default="{ row }">
            <span v-if="row.historical_min != null" class="hist-min"
              >&yen;{{ Number(row.historical_min).toFixed(2) }}</span
            >
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="目标价" width="200">
          <template #default="{ row }">
            <div class="target-cell">
              <div class="target-form">
                <el-input
                  v-model="row._target_input"
                  type="number"
                  size="small"
                  :min="0"
                  :step="0.01"
                  placeholder="可选"
                  class="target-input"
                  @keyup.enter="saveTarget(row)"
                />
                <el-checkbox v-model="row._notify_input" size="small">提醒</el-checkbox>
                <el-button
                  type="primary"
                  size="small"
                  :loading="row._target_busy"
                  @click="saveTarget(row)"
                  >保存</el-button
                >
              </div>
              <div v-if="targetHint(row)" class="target-hint" :class="{ 'is-reached': isTargetReached(row) }">
                {{ targetHint(row) }}
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="涨跌" width="90">
          <template #default="{ row }">
            <el-tag v-if="row.last_direction === 'down'" type="success" size="small" effect="dark"
              >↓ 降价</el-tag
            >
            <el-tag v-else-if="row.last_direction === 'up'" type="danger" size="small" effect="dark"
              >↑ 涨价</el-tag
            >
            <el-tag
              v-else-if="row.last_direction === 'same'"
              type="info"
              size="small"
              effect="plain"
              >→ 持平</el-tag
            >
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="检查时间" width="155">
          <template #default="{ row }">
            <span class="time-cell">{{ row.last_check_at || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="最后更新时间" width="155">
          <template #default="{ row }">
            <span class="time-cell">{{ row.product_updated_at || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button
              type="primary"
              link
              size="small"
              :loading="row._busy"
              @click="queueCrawl(row)"
              >调度采集</el-button
            >
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { userApi, subscriptionApi } from '@/api'
import { useFlashStore } from '@/stores/flash'
import { useUserStore } from '@/stores/user'

const loading = ref(false)
const items = ref([])
const flashStore = useFlashStore()
const userStore = useUserStore()

function normalize(raw) {
  return (raw || []).map((x) => ({
    ...x,
    _busy: false,
    _target_busy: false,
    // 编辑态副本，避免 input 直接绑到服务端数据导致"未保存就被覆盖"
    _target_input: x.target_price != null ? Number(x.target_price).toFixed(2) : '',
    _notify_input: x.notify_on_target !== false
  }))
}

async function load() {
  loading.value = true
  try {
    const r = await userApi.subscriptions()
    items.value = normalize(r.subscriptions)
  } catch {
    items.value = []
  } finally {
    loading.value = false
  }
}

function rowClass({ row }) {
  return isTargetReached(row) ? 'sub-at-target' : ''
}

function isTargetReached(row) {
  const lp = Number(row.last_price)
  const tp = Number(row.target_price)
  return Number.isFinite(lp) && Number.isFinite(tp) && tp > 0 && lp <= tp
}

function targetHint(row) {
  const lp = Number(row.last_price)
  const tp = Number(row.target_price)
  if (!Number.isFinite(lp) || !Number.isFinite(tp) || tp <= 0) return ''
  const gap = lp - tp
  if (gap > 0) return `距离目标还差 ¥${gap.toFixed(2)}`
  return '已达目标价'
}

async function saveTarget(row) {
  row._target_busy = true
  try {
    const payload = {
      target_price: row._target_input === '' || row._target_input == null ? null : String(row._target_input),
      notify_on_target: !!row._notify_input
    }
    const r = await subscriptionApi.updateTarget(row.id, payload)
    if (r && r.subscription) {
      // 用后端结果回填，确保格式一致
      Object.assign(row, r.subscription)
      row._target_input =
        r.subscription.target_price != null
          ? Number(r.subscription.target_price).toFixed(2)
          : ''
      row._notify_input = r.subscription.notify_on_target !== false
    }
    ElMessage.success('已保存目标价设置')
  } catch (e) {
    const msg = e?.response?.data?.error || e?.message || '保存失败'
    ElMessage.error(String(msg))
  } finally {
    row._target_busy = false
  }
}

async function queueCrawl(row) {
  row._busy = true
  try {
    const r = await subscriptionApi.queueCrawl(row.id)
    const t = r.message || '已创建采集任务'
    ElMessage.success(t)
    flashStore.addMessage('success', t)
    await userStore.refreshAlerts()
  } catch (e) {
    const msg = e?.response?.data?.error || e?.message || '调度失败'
    ElMessage.error(String(msg))
    flashStore.addMessage('error', String(msg))
  } finally {
    row._busy = false
  }
}

onMounted(async () => {
  await load()
  await userStore.refreshAlerts()
})
</script>

<style scoped>
.page-wrap.subscriptions-page {
  padding: 1.5rem 4%;
  max-width: 1400px;
  margin: 0 auto;
  position: relative;
  z-index: 1;
}
.page-head h1 {
  color: var(--text-primary);
  margin-bottom: 0.35rem;
}
.page-sub {
  color: var(--text-secondary);
  font-size: 0.9rem;
  margin-bottom: 1.25rem;
  line-height: 1.55;
}
.page-sub strong {
  color: var(--text-primary);
  font-weight: 600;
}
.empty-hint.empty-card {
  color: var(--text-secondary);
  padding: 1.5rem 1.25rem;
  margin-bottom: 0;
}
.title-link {
  color: var(--primary-color);
  text-decoration: none;
}
.title-link:hover {
  color: var(--accent-primary);
  text-decoration: underline;
}
.table-wrap.subscriptions-table-card {
  margin-top: 0.5rem;
  padding: 0.35rem 0.5rem 0.65rem;
  overflow: hidden;
}
.muted {
  color: var(--text-secondary);
}
.hist-min {
  color: var(--success-color, #10b981);
  font-weight: 600;
}
.time-cell {
  color: var(--text-secondary);
  font-size: 0.82rem;
  white-space: nowrap;
}

.target-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.target-form {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: nowrap;
}
.target-input {
  width: 80px;
}
.target-input :deep(.el-input__wrapper) {
  padding-left: 6px;
  padding-right: 4px;
}
.target-hint {
  font-size: 0.78rem;
  color: var(--text-secondary);
  padding-left: 2px;
}
.target-hint.is-reached {
  color: var(--success-color, #10b981);
  font-weight: 600;
}

.subs-el-table :deep(.el-table__row.sub-at-target) {
  background-color: rgba(16, 185, 129, 0.08) !important;
}

.table-wrap :deep(.el-loading-mask) {
  background-color: rgba(12, 14, 20, 0.72) !important;
  border-radius: 16px;
}

.subs-el-table {
  --el-table-bg-color: transparent;
  --el-table-tr-bg-color: rgba(255, 255, 255, 0.02);
  --el-table-header-bg-color: rgba(99, 102, 241, 0.18);
  --el-table-row-hover-bg-color: rgba(99, 102, 241, 0.1);
  --el-table-current-row-bg-color: rgba(99, 102, 241, 0.14);
  --el-table-border-color: rgba(255, 255, 255, 0.08);
  --el-table-text-color: var(--text-primary);
  --el-table-header-text-color: var(--text-secondary);
  background: transparent !important;
}

.subs-el-table :deep(.el-table__inner-wrapper::before) {
  display: none;
}

.subs-el-table :deep(th.el-table__cell) {
  background: var(--el-table-header-bg-color) !important;
  color: var(--el-table-header-text-color) !important;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08) !important;
  font-weight: 600;
}

.subs-el-table :deep(td.el-table__cell) {
  border-bottom: 1px solid rgba(255, 255, 255, 0.06) !important;
  color: var(--text-primary);
}

.subs-el-table :deep(.el-table__body tr.el-table__row--striped td.el-table__cell) {
  background: rgba(255, 255, 255, 0.03) !important;
}

.subs-el-table :deep(.el-button.is-link) {
  color: var(--primary-color);
}
.subs-el-table :deep(.el-button.is-link:hover) {
  color: var(--accent-primary);
}

:global(body.light-mode) .page-head h1 {
  color: inherit;
}
:global(body.light-mode) .subs-el-table {
  --el-table-tr-bg-color: rgba(15, 23, 42, 0.02);
  --el-table-header-bg-color: rgba(99, 102, 241, 0.1);
  --el-table-row-hover-bg-color: rgba(99, 102, 241, 0.06);
  --el-table-border-color: rgba(15, 23, 42, 0.08);
  --el-table-text-color: var(--text-primary);
  --el-table-header-text-color: var(--text-secondary);
}
:global(body.light-mode) .subs-el-table :deep(td.el-table__cell) {
  color: var(--text-primary);
}
:global(body.light-mode) .table-wrap :deep(.el-loading-mask) {
  background-color: rgba(255, 255, 255, 0.85) !important;
}
:global(body.light-mode) .subs-el-table :deep(.el-table__row.sub-at-target) {
  background-color: rgba(16, 185, 129, 0.1) !important;
}
</style>
