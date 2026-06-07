import axios from 'axios'
import { ElMessage } from 'element-plus'

/**
 * 生产环境：同源相对路径 `/api/v1`（由 nginx 或 Flask 提供反代）。
 * 开发环境：默认直连 Flask `http://127.0.0.1:5000/api/v1`，避免仅返回 5173
 * 的 Vite 在中间层未把 `/api` 转到后端时，整站 XHR 误报 404。
 * 若仍想用 Vite proxy，可在 `.env.development` 中设置：`VITE_API_BASE=/api/v1`
 */
function resolveApiBaseURL() {
  const explicit = import.meta.env.VITE_API_BASE
  if (explicit != null && String(explicit).trim() !== '') {
    return String(explicit).trim().replace(/\/$/, '')
  }
  if (import.meta.env.DEV) {
    const origin = (import.meta.env.VITE_FLASK_ORIGIN || 'http://127.0.0.1:5000')
      .trim()
      .replace(/\/$/, '')
    return `${origin}/api/v1`
  }
  return '/api/v1'
}

const api = axios.create({
  baseURL: resolveApiBaseURL(),
  timeout: 120000,
  headers: { 'Content-Type': 'application/json' },
  withCredentials: true
})

api.interceptors.response.use(
  (res) => res.data,
  (err) => {
    if (err.config?.silent) {
      return Promise.reject(err)
    }
    const st = err.response?.status
    const path = `${err.config?.baseURL || ''}${err.config?.url || ''}`
    let msg =
      err.response?.data?.error || err.response?.data?.message || err.message || '请求失败'
    if (
      st === 404 &&
      !err.response?.data?.error &&
      !err.response?.data?.message &&
      typeof msg === 'string' &&
      msg.includes('404')
    ) {
      msg = `接口 404：${path}。请确认 Flask 后端已启动（默认 5000 端口），且页面与接口同源或通过代理访问 /api（仅部署 dist 静态文件时，需把 /api 反向代理到后端）。`
    }
    ElMessage.error(String(msg))
    return Promise.reject(err)
  }
)

export const productApi = {
  search: (keyword, platform) =>
    api.get('/products/search', { params: { keyword, platform: platform || undefined } }),
  detail: (id, params) => api.get(`/products/${id}/detail`, { params }),
  forecast: (id, days) => api.get(`/products/${id}/forecast`, { params: { days } }),
  compareSeriesDetail: (q) => api.get('/compare/series/detail', { params: { q } }),
  manmanbuy: (id, body) => api.post(`/products/${id}/manmanbuy`, body || {})
}

export const crawlApi = {
  createTask: (data) => api.post('/crawl/tasks', data),
  getTask: (id) => api.get(`/crawl/tasks/${id}`),
  listTasks: (limit) => api.get('/crawl/tasks', { params: { limit } }),
  taskProducts: (taskId, params) => api.get(`/crawl/tasks/${taskId}/products`, { params })
}

export const statsApi = {
  /**
   * 兼容两种调用：
   *  - 旧：statsApi.home('jingdong')  => GET /home?platform=jingdong（不分页，返回旧字段）
   *  - 新：statsApi.home({ platform, page, page_size, price_min, price_max, sort_by })
   *        传入任一分页/价格字段即进入"分页模式"，后端返回 total_count/total_pages/current_page。
   */
  home: (arg) => {
    if (arg == null || typeof arg === 'string') {
      return api.get('/home', { params: { platform: arg || undefined } })
    }
    const params = {}
    if (arg.platform) params.platform = arg.platform
    if (arg.page != null) params.page = arg.page
    if (arg.page_size != null) params.page_size = arg.page_size
    if (arg.price_min != null && arg.price_min !== '') params.price_min = arg.price_min
    if (arg.price_max != null && arg.price_max !== '') params.price_max = arg.price_max
    if (arg.sort_by) params.sort_by = arg.sort_by
    return api.get('/home', { params })
  },
  platform: () => api.get('/stats/platform'),
  priceDrops: (limit, platform) => api.get('/stats/price-drops', { params: { limit, platform } })
}

export const authApi = {
  login: (data) => api.post('/auth/login', data),
  logout: () => api.post('/auth/logout', {}, { silent: true }),
  me: () => api.get('/auth/me', { silent: true }),
  register: (data) => api.post('/auth/register', data)
}

export const userApi = {
  /** 使用 /alerts 而非 /user/alerts，避免部分网关对路径含 user 的误拦截 */
  alerts: () => api.get('/alerts', { silent: true }),
  subscriptions: () => api.get('/subscriptions')
}

export const subscriptionApi = {
  subscribe: (productId, data) => api.post(`/products/${productId}/subscribe`, data, { silent: true }),
  queueCrawl: (subId) => api.post(`/subscriptions/${subId}/crawl`, {}, { silent: true }),
  updateTarget: (subId, data) => api.post(`/subscriptions/${subId}/target`, data, { silent: true })
}

export const categoryApi = {
  products: (categoryId, params) => api.get(`/categories/${categoryId}/products`, { params })
}


export const adminApi = {
  // 商品列表（分页+筛选）
  getProducts: (params) => api.get('/admin/products', { params }),
  // 商品详情
  getProductDetail: (id) => api.get(`/admin/products/${id}`),
  // 删除商品
  deleteProduct: (id) => api.delete(`/admin/products/${id}`),
  // 修改商品分类
  updateProductCategory: (id, categoryId) => api.patch(`/admin/products/${id}/category`, { category_id: categoryId }),
  // 获取商品价格历史
  getProductPrices: (id, params) => api.get(`/admin/products/${id}/prices`, { params }),
  // 获取分类树（用于级联选择器）
  getCategoriesTree: () => api.get('/admin/categories/tree'),
  // 获取管理端统计数据
  getStats: () => api.get('/admin/stats')
}

export default api
