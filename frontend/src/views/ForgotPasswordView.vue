<script setup>
import { onBeforeUnmount, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import AuthLayout from '../components/login/AuthLayout.vue'
import { forgotPasswordReset } from '../api/auth'
import { getAxiosErrorMessage } from '../utils/httpError'

const router = useRouter()

const realName = ref('')
const phone = ref('')
const registeredDate = ref('')
const newPassword = ref('')
const confirmNewPassword = ref('')
const error = ref('')
const loading = ref(false)
const success = ref(false)

let redirectTimer
onBeforeUnmount(() => window.clearTimeout(redirectTimer))

const CN_PHONE = /^1[3-9]\d{9}$/

async function onSubmit() {
  error.value = ''
  if (!realName.value.trim()) {
    error.value = '请填写姓名'
    return
  }
  if (!CN_PHONE.test(phone.value.trim())) {
    error.value = '请输入有效的 11 位手机号'
    return
  }
  if (!registeredDate.value) {
    error.value = '请选择注册日期'
    return
  }
  if (newPassword.value.length < 8) {
    error.value = '新密码至少 8 位'
    return
  }
  if (newPassword.value !== confirmNewPassword.value) {
    error.value = '两次输入的新密码不一致'
    return
  }

  loading.value = true
  try {
    await forgotPasswordReset({
      realName: realName.value.trim(),
      phone: phone.value.trim(),
      registeredDate: registeredDate.value,
      newPassword: newPassword.value,
      confirmNewPassword: confirmNewPassword.value,
    })
    success.value = true
    redirectTimer = window.setTimeout(() => router.replace('/login'), 1600)
  } catch (e) {
    error.value = getAxiosErrorMessage(e)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <AuthLayout title="找回密码" description="填写注册时的姓名、手机号和注册日期，以验证身份并设置新密码。">
    <p v-if="success" class="auth-notice" role="status">密码已重置，即将返回登录页。</p>
    <form v-else class="auth-form" @submit.prevent="onSubmit">
      <div class="auth-pair">
        <label class="auth-field">
          姓名
          <input v-model="realName" autocomplete="name" maxlength="64" required />
        </label>
        <label class="auth-field">
          手机号
          <input v-model="phone" type="tel" autocomplete="tel" maxlength="11" inputmode="numeric" required placeholder="11 位手机号" />
        </label>
      </div>
      <label class="auth-field">
        注册日期
        <input v-model="registeredDate" type="date" required />
      </label>
      <div class="auth-pair">
        <label class="auth-field">
          新密码
          <input v-model="newPassword" type="password" autocomplete="new-password" minlength="8" maxlength="72" required placeholder="至少 8 位" />
        </label>
        <label class="auth-field">
          确认新密码
          <input v-model="confirmNewPassword" type="password" autocomplete="new-password" minlength="8" maxlength="72" required />
        </label>
      </div>
      <p v-if="error" class="auth-error" role="alert">{{ error }}</p>
      <button type="submit" class="auth-primary" :disabled="loading">{{ loading ? '提交中…' : '重置密码' }}</button>
    </form>
    <footer class="auth-footer"><RouterLink to="/login">返回登录</RouterLink></footer>
  </AuthLayout>
</template>
