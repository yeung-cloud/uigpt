import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 120_000,
  headers: { 'Content-Type': 'application/json' },
})

http.interceptors.request.use((config) => {
  const token = localStorage.getItem('uigpt_token')
  if (token && config.sessionAuth !== false && !config.headers.Authorization) {
    config.headers.Authorization = `Bearer ${token}`
  }
  // 实例默认带 application/json；FormData 须由浏览器设置 multipart 边界，否则会 415
  if (typeof FormData !== 'undefined' && config.data instanceof FormData && config.headers) {
    const h = config.headers
    if (typeof h.delete === 'function') {
      h.delete('Content-Type')
    } else {
      delete h['Content-Type']
    }
  }
  return config
})

/** 只让发送请求时使用的会话失效。匿名 401 和旧会话的迟到响应由调用方处理。 */
export async function handleUnauthorized(requestToken) {
  if (!requestToken) return
  const { default: router } = await import('../router')
  const { useAuthStore } = await import('../stores/auth')
  if (!useAuthStore().clearSession(requestToken)) return

  const route = router.currentRoute.value
  if (route.path !== '/login') {
    await router.replace({ path: '/login', query: { redirect: route.fullPath } })
  }
}

http.interceptors.response.use(
  (response) => response,
  async (error) => {
    const config = error.config
    if (error.response?.status === 401 && config?.sessionAuth !== false) {
      const authorization = config?.headers?.Authorization
      if (typeof authorization === 'string' && authorization.startsWith('Bearer ')) {
        await handleUnauthorized(authorization.slice(7))
      }
    }
    return Promise.reject(error)
  },
)

export default http
