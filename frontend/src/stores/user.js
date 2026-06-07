import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { authApi, userApi } from '@/api'

export const useUserStore = defineStore('user', () => {
  const userInfo = ref(null)
  const mode = ref(localStorage.getItem('zhibigou_mode') || 'user')
  const alertCount = ref(0)
  const alertDisplay = ref('')

  const isLoggedIn = computed(() => !!userInfo.value?.id)
  const isAdmin = computed(() => mode.value === 'admin')
  const username = computed(() => userInfo.value?.username || '')

  async function refreshMe() {
    try {
      const r = await authApi.me()
      userInfo.value = r.user || null
      if (userInfo.value) await refreshAlerts()
      else {
        alertCount.value = 0
        alertDisplay.value = ''
      }
    } catch {
      userInfo.value = null
      alertCount.value = 0
      alertDisplay.value = ''
    }
  }

  async function refreshAlerts() {
    if (!userInfo.value) return { count: 0, display: '' }
    try {
      const r = await userApi.alerts()
      alertCount.value = Number(r.count) || 0
      alertDisplay.value = r.display || ''
    } catch {
      alertCount.value = 0
      alertDisplay.value = ''
    }
  }

  function setMode(m) {
    mode.value = m
    localStorage.setItem('zhibigou_mode', m)
  }

  async function logout() {
    try {
      await authApi.logout()
    } catch (_) {}
    userInfo.value = null
    alertCount.value = 0
    alertDisplay.value = ''
  }

  function setUser(u) {
    userInfo.value = u || null
  }

  return {
    userInfo,
    mode,
    alertCount,
    alertDisplay,
    isLoggedIn,
    isAdmin,
    username,
    refreshMe,
    refreshAlerts,
    setMode,
    setUser,
    logout
  }
})
