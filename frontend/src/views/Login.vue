<template>
  <div class="login-page">
    <el-card class="card">
      <el-tabs v-model="tab">
        <el-tab-pane label="登录" name="login">
          <el-form @submit.prevent="doLogin">
            <el-form-item label="用户名"><el-input v-model="username" /></el-form-item>
            <el-form-item label="密码"><el-input v-model="password" type="password" show-password /></el-form-item>
            <el-button type="primary" native-type="submit" :loading="loading">登录</el-button>
          </el-form>
        </el-tab-pane>
        <el-tab-pane label="注册" name="register">
          <el-form @submit.prevent="doReg">
            <el-form-item label="用户名"><el-input v-model="username" /></el-form-item>
            <el-form-item label="密码"><el-input v-model="password" type="password" show-password /></el-form-item>
            <el-button type="primary" native-type="submit" :loading="loading">注册</el-button>
          </el-form>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { authApi } from '@/api'
import { useUserStore } from '@/stores/user'
import { useFlashStore } from '@/stores/flash'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const flashStore = useFlashStore()
const tab = ref(route.query.tab === 'register' ? 'register' : 'login')
const username = ref('')
const password = ref('')
const loading = ref(false)

watch(
  () => route.query.tab,
  (t) => {
    if (t === 'register') tab.value = 'register'
  }
)

async function doLogin() {
  loading.value = true
  try {
    const r = await authApi.login({ username: username.value, password: password.value })
    await userStore.refreshMe()
    flashStore.addMessage('success', '登录成功')
    router.push(route.query.redirect || '/')
  } finally {
    loading.value = false
  }
}

async function doReg() {
  loading.value = true
  try {
    const r = await authApi.register({ username: username.value, password: password.value })
    await userStore.refreshMe()
    flashStore.addMessage('success', '注册成功')
    router.push(route.query.redirect || '/')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  display: flex;
  justify-content: center;
  padding: 3rem 1rem;
}
.card {
  width: 100%;
  max-width: 420px;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.1);
}
</style>
