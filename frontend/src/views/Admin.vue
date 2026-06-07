<template>
  <div class="admin-layout">
    <aside class="admin-sidebar">
      <div class="admin-logo">
        <span class="brand-mark">◇</span> 管理后台
      </div>
      <nav class="admin-nav">
        <router-link :to="{ name: 'AdminProducts' }" class="admin-nav-item" :class="{ active: $route.name === 'AdminProducts' }">
          <span class="nav-icon">📦</span>
          <span>商品管理</span>
        </router-link>
      </nav>
    </aside>
    <main class="admin-main">
      <header class="admin-header">
        <h1>{{ pageTitle }}</h1>
        <div class="admin-user">
          <span>{{ userStore.username }}</span>
          <a href="#" @click.prevent="onLogout">退出</a>
        </div>
      </header>
      <div class="admin-content">
        <router-view />
      </div>
    </main>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const userStore = useUserStore()

const pageTitle = computed(() => {
  switch (route.name) {
    case 'AdminProducts':
      return '商品管理'
    default:
      return '管理后台'
  }
})

const onLogout = async () => {
  await userStore.logout()
  window.location.href = '/'
}
</script>

<style scoped>
.admin-layout {
  display: flex;
  min-height: 100vh;
  background: var(--bg-primary);
}

.admin-sidebar {
  width: 240px;
  background: var(--bg-secondary);
  border-right: 1px solid var(--border-color);
  display: flex;
  flex-direction: column;
}

.admin-logo {
  padding: 20px;
  font-size: 18px;
  font-weight: 600;
  color: var(--text-primary);
  border-bottom: 1px solid var(--border-color);
}

.brand-mark {
  color: var(--accent-primary);
  margin-right: 8px;
}

.admin-nav {
  padding: 16px 0;
}

.admin-nav-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 20px;
  color: var(--text-secondary);
  text-decoration: none;
  transition: all 0.2s;
}

.admin-nav-item:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.admin-nav-item.active {
  background: var(--accent-primary);
  color: var(--text-on-primary);
}

.nav-icon {
  font-size: 18px;
}

.admin-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--bg-primary);
}

.admin-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 24px;
  background: var(--bg-secondary);
  border-bottom: 1px solid var(--border-color);
}

.admin-header h1 {
  margin: 0;
  font-size: 20px;
  color: var(--text-primary);
}

.admin-user {
  display: flex;
  align-items: center;
  gap: 16px;
  color: var(--text-secondary);
}

.admin-user a {
  color: var(--accent-primary);
  text-decoration: none;
}

.admin-content {
  flex: 1;
  padding: 24px;
  overflow: auto;
  background: var(--bg-primary);
  color: var(--text-primary);
}
</style>