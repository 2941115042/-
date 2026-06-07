<template>
  <div class="epc-app-root">
    <TechBackdrop v-if="showBackdrop" />
    <a class="skip-link" href="#epc-main">跳过导航，进入正文</a>
    <nav class="top-nav">
      <div class="top-nav-start">
        <div class="mode-switcher" role="group" aria-label="界面模式">
          <button
            type="button"
            class="mode-seg-btn"
            id="mode-user"
            data-mode="user"
            title="用户版"
            :class="{ active: userStore.mode === 'user' }"
            :aria-pressed="userStore.mode === 'user' ? 'true' : 'false'"
            @click="setMode('user')"
          >
            <span class="mode-icon" aria-hidden="true">👤</span>
            <span class="mode-label">用户版</span>
          </button>
          <button
            type="button"
            class="mode-seg-btn"
            id="mode-admin"
            data-mode="admin"
            title="管理版"
            :class="{ active: userStore.mode === 'admin' }"
            :aria-pressed="userStore.mode === 'admin' ? 'true' : 'false'"
            @click="setMode('admin')"
          >
            <span class="mode-icon" aria-hidden="true">⚙️</span>
            <span class="mode-label">管理版</span>
          </button>
        </div>
        <router-link class="brand" :to="{ name: 'Home' }">
          <span class="brand-mark">◇</span> 智比购
        </router-link>
      </div>
      <div class="nav-links">
        <router-link :to="{ name: 'Home' }">首页</router-link>
        <router-link :to="{ name: 'Crawler' }" class="nav-admin-only">爬虫中心</router-link>
        <router-link :to="{ name: 'Analysis' }" class="nav-admin-only">数据分析</router-link>
        <router-link v-if="userStore.isLoggedIn" :to="{ name: 'Admin' }" class="nav-admin-only">管理后台</router-link>
        <template v-if="userStore.isLoggedIn">
          <span class="nav-link-badge-wrap">
            <router-link :to="{ name: 'Subscriptions' }">我的订阅</router-link>
            <span
              v-if="userStore.alertCount > 0"
              class="notification-badge"
              :title="'有订阅商品价格变动'"
              :aria-label="'未读价格变动 ' + userStore.alertCount + ' 条'"
              >{{ userStore.alertDisplay }}</span
            >
          </span>
          <span class="nav-user">{{ userStore.username }}</span>
          <a href="#" class="nav-muted" @click.prevent="onLogout">退出</a>
        </template>
        <template v-else>
          <router-link :to="{ name: 'Login' }">登录</router-link>
          <router-link :to="{ name: 'Login', query: { tab: 'register' } }" class="nav-cta">注册</router-link>
        </template>
        <div class="nav-settings-wrap" ref="settingsWrapRef">
          <button
            type="button"
            class="settings-nav-btn"
            id="epc-settings-toggle"
            aria-expanded="false"
            aria-haspopup="true"
            aria-controls="epc-settings-menu"
            @click.stop="toggleSettings"
          >
            设置
          </button>
          <div v-show="settingsOpen" class="settings-nav-menu" id="epc-settings-menu" role="menu">
            <div class="settings-nav-item">
              <label class="settings-nav-label" for="epc-theme-select">外观</label>
              <select id="epc-theme-select" v-model="themeSelect" class="settings-select" aria-label="主题" @change="onThemeChange">
                <option value="dark">深色</option>
                <option value="light">亮色</option>
              </select>
            </div>
            <div class="settings-nav-item">
              <span class="settings-nav-label" id="epc-fs-label">字号</span>
              <div class="font-size-btns" role="group" aria-labelledby="epc-fs-label">
                <button type="button" class="epc-fs-btn" :class="{ 'is-active': fontSize === 'small' }" data-fs="small" @click="setFontSize('small')">
                  小
                </button>
                <button type="button" class="epc-fs-btn" :class="{ 'is-active': fontSize === 'medium' }" data-fs="medium" @click="setFontSize('medium')">
                  中
                </button>
                <button type="button" class="epc-fs-btn" :class="{ 'is-active': fontSize === 'large' }" data-fs="large" @click="setFontSize('large')">
                  大
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </nav>

    <div v-if="flashStore.messages.length" class="flash-stack flash-stack-wrap">
      <div v-for="m in flashStore.messages" :key="m.id" class="flash" :class="'flash-' + m.category">{{ m.text }}</div>
    </div>

    <main id="epc-main" class="epc-main" tabindex="-1">
      <router-view v-slot="{ Component }">
        <transition name="fade" mode="out-in">
          <component :is="Component" />
        </transition>
      </router-view>
    </main>

    <footer class="site-footer">
      <p class="footer-meta">
        <span class="footer-brand">智比购</span>
        <span class="footer-sep">·</span>
        <span>多平台价格聚合</span>
        <span class="footer-sep">·</span>
        <span>历史价</span>
        <span class="footer-sep">·</span>
        <span>订阅提醒</span>
        <span class="footer-sep">·</span>
        <span>数据仅供参考</span>
      </p>
    </footer>

    <button type="button" class="back-to-top" id="epc-back-top" aria-label="回到顶部" @click="scrollTop">↑ 回到顶部</button>
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useFlashStore } from '@/stores/flash'
import TechBackdrop from '@/components/TechBackdrop.vue'

const userStore = useUserStore()
const flashStore = useFlashStore()
const router = useRouter()

const settingsOpen = ref(false)
const settingsWrapRef = ref(null)
const themeSelect = ref('dark')
const fontSize = ref('medium')
const showBackdrop = ref(true)

function applyBodyMode(mode) {
  document.body.classList.remove('mode-user', 'mode-admin')
  document.body.classList.add(mode === 'admin' ? 'mode-admin' : 'mode-user')
  document.body.setAttribute('data-mode', mode === 'admin' ? 'admin' : 'user')
}

function setMode(m) {
  userStore.setMode(m)
  applyBodyMode(m)
  const path = router.currentRoute.value.path || ''
  if (m === 'user' && path.includes('/analysis')) router.push({ name: 'Home' })
}

function toggleSettings() {
  settingsOpen.value = !settingsOpen.value
}

function onDocClick(e) {
  const el = settingsWrapRef.value
  if (el && !el.contains(e.target)) settingsOpen.value = false
}

function onThemeChange() {
  forceApplyTheme(themeSelect.value)
}

function applyTheme(theme) {
  const normalized = theme === 'light' ? 'light' : 'dark'
  const light = normalized === 'light'
  document.documentElement.setAttribute('data-theme', normalized)
  document.body.setAttribute('data-theme', normalized)
  document.body.classList.toggle('light-mode', light)
  document.documentElement.style.colorScheme = normalized
  // Force a repaint so existing nodes re-evaluate theme variables immediately.
  void document.body.offsetHeight
  window.dispatchEvent(new CustomEvent('epc-theme-changed', { detail: { theme: normalized } }))
  showBackdrop.value = !light
  themeSelect.value = normalized
  try {
    localStorage.setItem('epc_theme', normalized)
  } catch (_) {}
}

function forceApplyTheme(theme) {
  applyTheme(theme)
  requestAnimationFrame(() => applyTheme(theme))
}

function setFontSize(fs) {
  fontSize.value = fs
  document.documentElement.setAttribute('data-font-size', fs)
  try {
    localStorage.setItem('epc_font_size', fs)
  } catch (_) {}
}

function scrollTop() {
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

async function onLogout() {
  await userStore.logout()
  flashStore.addMessage('success', '已退出登录')
  router.push({ name: 'Home' })
}

onMounted(async () => {
  try {
    const m = localStorage.getItem('zhibigou_mode') || localStorage.getItem('epc_ui_mode') || 'user'
    userStore.setMode(m === 'admin' ? 'admin' : 'user')
    applyBodyMode(userStore.mode)
  } catch (_) {
    applyBodyMode('user')
  }
  try {
    const savedTheme = localStorage.getItem('epc_theme') === 'light' ? 'light' : 'dark'
    forceApplyTheme(savedTheme)
    fontSize.value = localStorage.getItem('epc_font_size') || 'medium'
    document.documentElement.setAttribute('data-font-size', fontSize.value)
  } catch (_) {
    forceApplyTheme('dark')
  }
  document.addEventListener('click', onDocClick)
})

onBeforeUnmount(() => document.removeEventListener('click', onDocClick))

watch(
  () => userStore.mode,
  (m) => applyBodyMode(m)
)
</script>

<style scoped>
.flash-stack-wrap {
  position: relative;
  z-index: 45;
}
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s ease;
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}

/* ============ 页脚：百度风格横排一行 ============ */
.footer-meta {
  margin: 0;
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  align-items: center;
  gap: 0 0.55rem;
  line-height: 1.6;
}
.footer-meta > span {
  white-space: nowrap;
}
.footer-brand {
  font-weight: 600;
}
.footer-sep {
  color: rgba(255, 255, 255, 0.2);
  user-select: none;
}
body.light-mode .footer-sep {
  color: rgba(0, 0, 0, 0.2);
}
</style>

<style lang="scss">
/* 最小全局：#app 占位；主视觉由 /static/css/style.css 提供 */
#app {
  min-height: 100vh;
}
.epc-app-root {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  position: relative;
  background: var(--bg-primary);
  color: var(--text-primary);
  opacity: 1;
}
.epc-main {
  flex: 1;
  position: relative;
  z-index: 1;
  opacity: 1;
}
.epc-app-root .site-footer {
  position: relative;
  z-index: 1;
}
</style>
