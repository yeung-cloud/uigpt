<script setup>
import AuthLayout from '../components/login/AuthLayout.vue'
import { reactive, ref, onMounted, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { fetchRegisterCaptcha, fetchRegisterOptions } from '../api/auth'
import { getAxiosErrorMessage } from '../utils/httpError'
import LegalGlassModal from '../components/legal/LegalGlassModal.vue'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const realName = ref('')
const phone = ref('')
const username = ref('')
const password = ref('')
const confirmPassword = ref('')
const captchaCode = ref('')
const agreeLegal = ref(false)
const legalModal = ref(null)

const CN_PHONE = /^1[3-9]\d{9}$/

/** 顶部全局错误（接口失败等） */
const globalError = ref('')
const loading = ref(false)

const recaptchaSiteKey = ref('')
const captchaId = ref('')
const captchaImageSrc = ref('')

/** 各字段校验文案；非空即显示红框 */
const fieldErrors = reactive({
  realName: '',
  phone: '',
  username: '',
  password: '',
  confirmPassword: '',
  captcha: '',
  agreeLegal: '',
})

watch(realName, (v) => {
  if (fieldErrors.realName && v.trim().length > 0) fieldErrors.realName = ''
})
watch(phone, (v) => {
  if (fieldErrors.phone && CN_PHONE.test(v.trim())) fieldErrors.phone = ''
})
watch(username, (v) => {
  if (fieldErrors.username && v.trim().length >= 3) fieldErrors.username = ''
})
watch(password, () => {
  if (fieldErrors.password && password.value.length >= 8) fieldErrors.password = ''
  if (fieldErrors.confirmPassword && password.value === confirmPassword.value) fieldErrors.confirmPassword = ''
})
watch(confirmPassword, () => {
  if (fieldErrors.confirmPassword && password.value === confirmPassword.value) fieldErrors.confirmPassword = ''
})
watch(captchaCode, (v) => {
  if (fieldErrors.captcha && v.trim().length > 0) fieldErrors.captcha = ''
})
watch(agreeLegal, (v) => {
  if (v) fieldErrors.agreeLegal = ''
})

function openLegal(kind) {
  legalModal.value = kind
}

function onLegalModalOpen(v) {
  if (!v) legalModal.value = null
}

async function refreshCaptcha() {
  try {
    const { data } = await fetchRegisterCaptcha()
    captchaId.value = data.captchaId
    captchaImageSrc.value = `data:image/png;base64,${data.imageBase64}`
    captchaCode.value = ''
  } catch {
    captchaId.value = ''
    captchaImageSrc.value = ''
    captchaCode.value = ''
  }
}

function loadRecaptchaScript(siteKey) {
  return new Promise((resolve, reject) => {
    if (typeof window === 'undefined') {
      reject(new Error('no window'))
      return
    }
    if (window.grecaptcha?.execute) {
      resolve()
      return
    }
    const id = 'google-recaptcha-v3'
    if (document.getElementById(id)) {
      const check = () => {
        if (window.grecaptcha?.execute) resolve()
        else window.setTimeout(check, 50)
      }
      check()
      return
    }
    const s = document.createElement('script')
    s.id = id
    s.async = true
    s.src = `https://www.google.com/recaptcha/api.js?render=${encodeURIComponent(siteKey)}`
    s.onload = () => resolve()
    s.onerror = () => reject(new Error('人机验证脚本加载失败'))
    document.head.appendChild(s)
  })
}

async function obtainRecaptchaToken() {
  const key = recaptchaSiteKey.value
  if (!key) return ''
  await loadRecaptchaScript(key)
  return new Promise((resolve, reject) => {
    window.grecaptcha.ready(() => {
      window.grecaptcha.execute(key, { action: 'register' }).then(resolve).catch(reject)
    })
  })
}

function validateClient() {
  fieldErrors.realName = ''
  fieldErrors.phone = ''
  fieldErrors.username = ''
  fieldErrors.password = ''
  fieldErrors.confirmPassword = ''
  fieldErrors.captcha = ''
  fieldErrors.agreeLegal = ''
  let ok = true
  if (!realName.value.trim()) {
    fieldErrors.realName = '请填写姓名'
    ok = false
  }
  const ph = phone.value.trim()
  if (!CN_PHONE.test(ph)) {
    fieldErrors.phone = '请输入有效的 11 位中国大陆手机号'
    ok = false
  }
  const u = username.value.trim()
  if (u.length < 3) {
    fieldErrors.username = '用户名至少 3 个字符'
    ok = false
  }
  if (password.value.length < 8) {
    fieldErrors.password = '密码至少 8 位'
    ok = false
  }
  if (password.value !== confirmPassword.value) {
    fieldErrors.confirmPassword = '两次输入的密码不一致'
    ok = false
  }
  if (!captchaCode.value.trim()) {
    fieldErrors.captcha = '请填写算式结果（数字）'
    ok = false
  }
  if (!agreeLegal.value) {
    fieldErrors.agreeLegal = '请阅读并勾选同意《用户协议》与《隐私政策》'
    ok = false
  }
  return ok
}

function mapServerError(msg) {
  globalError.value = msg
  const m = msg || ''
  if (/验证码|人机/i.test(m)) {
    fieldErrors.captcha = m.length < 80 ? m : '验证码校验失败，请重试'
  }
  if (/用户名/.test(m) && /存在|占用/.test(m)) {
    fieldErrors.username = m
  }
  if (/手机号/.test(m)) {
    fieldErrors.phone = m.length < 80 ? m : '该手机号不可用'
  }
}

onMounted(async () => {
  await refreshCaptcha()
  try {
    const { data } = await fetchRegisterOptions()
    if (data.recaptchaEnabled && data.recaptchaSiteKey) {
      recaptchaSiteKey.value = data.recaptchaSiteKey
      await loadRecaptchaScript(data.recaptchaSiteKey)
    }
  } catch {
    /* 提交时由后端兜底 */
  }
})

async function onSubmit() {
  globalError.value = ''
  if (!validateClient()) return

  loading.value = true
  try {
    let token = ''
    if (recaptchaSiteKey.value) {
      token = await obtainRecaptchaToken()
    }
    await auth.register({
      realName: realName.value.trim(),
      phone: phone.value.trim(),
      username: username.value.trim(),
      password: password.value,
      confirmPassword: confirmPassword.value,
      captchaId: captchaId.value,
      captchaCode: captchaCode.value.trim(),
      recaptchaToken: token || undefined,
    })
    const r = route.query.redirect
    const redirect = typeof r === 'string' && r ? r : '/chat'
    router.replace(redirect)
  } catch (e) {
    const msg = getAxiosErrorMessage(e)
    mapServerError(msg)
    await refreshCaptcha()
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <AuthLayout title="注册账号" description="请记住注册时的姓名和手机号，找回密码时需要验证。">
    <form class="auth-form" novalidate @submit.prevent="onSubmit">
      <div class="auth-pair">
        <label class="auth-field" for="reg-name">
          姓名
          <input id="reg-name" v-model="realName" autocomplete="name" maxlength="64" required :aria-invalid="!!fieldErrors.realName" />
          <small v-if="fieldErrors.realName" class="auth-error" role="alert">{{ fieldErrors.realName }}</small>
        </label>
        <label class="auth-field" for="reg-phone">
          手机号
          <input id="reg-phone" v-model="phone" type="tel" autocomplete="tel" maxlength="11" inputmode="numeric" required placeholder="11 位手机号" :aria-invalid="!!fieldErrors.phone" />
          <small v-if="fieldErrors.phone" class="auth-error" role="alert">{{ fieldErrors.phone }}</small>
        </label>
      </div>
      <label class="auth-field" for="reg-user">
        用户名
        <input id="reg-user" v-model="username" autocomplete="username" maxlength="64" required placeholder="至少 3 个字符" :aria-invalid="!!fieldErrors.username" />
        <small v-if="fieldErrors.username" class="auth-error" role="alert">{{ fieldErrors.username }}</small>
      </label>
      <div class="auth-pair">
        <label class="auth-field" for="reg-pass">
          密码
          <input id="reg-pass" v-model="password" type="password" autocomplete="new-password" maxlength="72" required placeholder="至少 8 位" :aria-invalid="!!fieldErrors.password" />
          <small v-if="fieldErrors.password" class="auth-error" role="alert">{{ fieldErrors.password }}</small>
        </label>
        <label class="auth-field" for="reg-pass2">
          确认密码
          <input id="reg-pass2" v-model="confirmPassword" type="password" autocomplete="new-password" maxlength="72" required :aria-invalid="!!fieldErrors.confirmPassword" />
          <small v-if="fieldErrors.confirmPassword" class="auth-error" role="alert">{{ fieldErrors.confirmPassword }}</small>
        </label>
      </div>
      <div>
        <div class="auth-captcha">
          <label class="auth-field" for="reg-cap">
            算式验证码
            <input id="reg-cap" v-model="captchaCode" inputmode="numeric" maxlength="4" autocomplete="off" placeholder="填写计算结果" required :aria-invalid="!!fieldErrors.captcha" />
          </label>
          <button class="auth-captcha-refresh" type="button" aria-label="更换算式验证码" title="更换算式验证码" @click="refreshCaptcha">
            <img v-if="captchaImageSrc" :src="captchaImageSrc" alt="算式验证码" />
            <span v-else>重新获取验证码</span>
          </button>
        </div>
        <small v-if="fieldErrors.captcha" class="auth-error" role="alert">{{ fieldErrors.captcha }}</small>
      </div>
      <div class="auth-legal">
        <div class="auth-agree">
          <input id="reg-agree" v-model="agreeLegal" type="checkbox" :aria-invalid="!!fieldErrors.agreeLegal" />
          <span>
            <label for="reg-agree">我已阅读并同意</label>
            <button type="button" class="auth-text-button" @click="openLegal('terms')">《用户协议》</button>
            与<button type="button" class="auth-text-button" @click="openLegal('privacy')">《隐私政策》</button>
          </span>
        </div>
        <small v-if="fieldErrors.agreeLegal" class="auth-error" role="alert">{{ fieldErrors.agreeLegal }}</small>
      </div>
      <p v-if="globalError" class="auth-error" role="alert">{{ globalError }}</p>
      <button type="submit" class="auth-primary" :disabled="loading || !agreeLegal">{{ loading ? '注册中…' : '注册并登录' }}</button>
      <p v-if="recaptchaSiteKey" class="auth-legal">
        本页使用 Google reCAPTCHA v3，适用 Google
        <a href="https://policies.google.com/privacy" target="_blank" rel="noopener noreferrer">隐私政策</a>
        与<a href="https://policies.google.com/terms" target="_blank" rel="noopener noreferrer">服务条款</a>。
      </p>
    </form>
    <footer class="auth-footer"><RouterLink :to="{ path: '/login', query: route.query }">已有账号，去登录</RouterLink></footer>
    <LegalGlassModal :open="legalModal !== null" :kind="legalModal" @update:open="onLegalModalOpen" />
  </AuthLayout>
</template>
