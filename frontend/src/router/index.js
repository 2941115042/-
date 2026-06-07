import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

const routes = [
  { path: '/', name: 'Home', meta: { title: '首页 - 智比购' }, component: () => import('@/views/Home.vue') },
  { path: '/search', name: 'Search', meta: { title: '搜索 - 智比购' }, component: () => import('@/views/Search.vue') },
  { path: '/product/:id', name: 'ProductDetail', meta: { title: '商品详情 - 智比购' }, component: () => import('@/views/ProductDetail.vue') },
  { path: '/compare', name: 'Compare', meta: { title: '比价看板 - 智比购' }, component: () => import('@/views/Compare.vue') },
  { path: '/category/:id', name: 'Category', meta: { title: '分类 - 智比购' }, component: () => import('@/views/Category.vue') },
  { path: '/crawler', name: 'Crawler', meta: { title: '爬虫中心 - 智比购' }, component: () => import('@/views/Crawler.vue') },
  { path: '/analysis', name: 'Analysis', meta: { requiresAdmin: true, title: '数据分析 - 智比购' }, component: () => import('@/views/Analysis.vue') },
  { 
    path: '/admin', 
    name: 'Admin', 
    meta: { requiresAuth: true, title: '管理后台 - 智比购' }, 
    component: () => import('@/views/Admin.vue'),
    redirect: '/admin/products',
    children: [
      { path: 'products', name: 'AdminProducts', meta: { requiresAuth: true, title: '商品管理 - 智比购' }, component: () => import('@/views/admin/Products.vue') }
    ]
  },
  { path: '/login', name: 'Login', meta: { title: '登录 - 智比购' }, component: () => import('@/views/Login.vue') },
  { path: '/subscriptions', name: 'Subscriptions', meta: { requiresAuth: true, title: '我的订阅 - 智比购' }, component: () => import('@/views/Subscriptions.vue') }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach(async (to, _from, next) => {
  document.title = to.meta?.title || '智比购'
  const userStore = useUserStore()
  await userStore.refreshMe()
  if (to.meta.requiresAuth && !userStore.isLoggedIn) {
    next({ name: 'Login', query: { redirect: to.fullPath } })
  } else if (to.meta.requiresAdmin && !userStore.isAdmin) {
    next({ name: 'Home' })
  } else {
    next()
  }
})

export default router
