<script setup>
import { ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import AuthLayout from '../components/login/AuthLayout.vue'
import { getAxiosErrorMessage } from '../utils/httpError'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const username = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)
const showPassword = ref(false)
async function onSubmit() {
  error.value = ''
  loading.value = true
  try {
    await auth.login(username.value.trim(), password.value)
    const r = route.query.redirect
    const redirect = typeof r === 'string' && r ? r : '/chat'
    router.replace(redirect)
  } catch (e) {
    error.value = getAxiosErrorMessage(e)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <AuthLayout title="登录 UIGPT" description="登录后可继续之前的对话，查看自己的作品。">
    <form class="auth-form" @submit.prevent="onSubmit">
      <label class="auth-field" for="login-username">
        用户名
        <input id="login-username" v-model="username" autocomplete="username" required />
      </label>
      <div class="auth-field">
        <label for="login-password">密码</label>
        <div class="auth-password">
          <input id="login-password" v-model="password" :type="showPassword ? 'text' : 'password'" autocomplete="current-password" required />
          <button class="auth-toggle" type="button" :aria-label="showPassword ? '隐藏密码' : '显示密码'" :aria-pressed="showPassword" @click="showPassword = !showPassword">
            {{ showPassword ? '隐藏' : '显示' }}
          </button>
        </div>
      </div>
      <p v-if="error" class="auth-error" role="alert">{{ error }}</p>
      <div class="auth-actions">
        <button class="auth-primary" type="submit" :disabled="loading">{{ loading ? '登录中…' : '登录' }}</button>
        <RouterLink class="auth-secondary" to="/chat" replace>以访客身份开始对话</RouterLink>
      </div>
    </form>
    <footer class="auth-footer">
      <RouterLink :to="{ path: '/register', query: route.query }">注册账号</RouterLink>
      <RouterLink to="/forgot-password">忘记密码</RouterLink>
    </footer>
  </AuthLayout>
</template>
