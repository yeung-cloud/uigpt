<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { optimizeImageStudioPrompt } from '../api/imageStudio'
import { submitSora2Video, submitSora2VideoMultipart, getSora2Task, finalizeSora2Task } from '../api/videoStudio'
import { fetchMeImagesPage } from '../api/meProfile'
import { getAxiosErrorMessage } from '../utils/httpError'

const auth = useAuthStore()
const activeMode = ref('txt2vid')
const prompt = ref('')
const durationSec = ref(8)
const size = ref('1280x720')
const styleLabel = ref('电影感')
const motionStrength = ref(5)
const optimizing = ref(false)
const generating = ref(false)
const busy = computed(() => optimizing.value || generating.value)
const progress = ref(null)
const status = ref('')
const reference = ref(null)
const referencePreview = ref('')
const referenceInput = ref(null)
const videoRef = ref(null)
const resultUrl = ref('')
const resultTitle = ref('')
const recentVideos = ref([])
const libraryError = ref('')
const libraryLoading = ref(false)
let generationController
let libraryRequest = 0
const examples = ['海浪拍打礁石，镜头从水面缓慢升起。', '一只橘猫在窗台上打盹，阳光越过玻璃慢慢移动。']
const aspectLabel = computed(() => size.value === '720x1280' ? '9:16' : '16:9')

async function buildReferencePngBlob(file, targetW, targetH) {
  const bmp = await createImageBitmap(file)
  try {
    const sw = bmp.width
    const sh = bmp.height
    if (sw <= 0 || sh <= 0) throw new Error('无效图片尺寸')
    const scale = Math.max(targetW / sw, targetH / sh)
    const dw = sw * scale
    const dh = sh * scale
    const ox = (targetW - dw) / 2
    const oy = (targetH - dh) / 2

    const canvas = document.createElement('canvas')
    canvas.width = targetW
    canvas.height = targetH
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('浏览器无法创建画布')
    ctx.drawImage(bmp, ox, oy, dw, dh)
    const blob = await new Promise((resolve, reject) => {
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('PNG 编码失败'))), 'image/png')
    })
    return blob
  } finally {
    bmp.close()
  }
}

function clearReference() {
  if (referencePreview.value) URL.revokeObjectURL(referencePreview.value)
  reference.value = null
  referencePreview.value = ''
}

function selectReference(event) {
  const input = event.target
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    status.value = '起始帧支持 JPEG、PNG 和 WebP 图片。'
    return
  }
  clearReference()
  reference.value = file
  referencePreview.value = URL.createObjectURL(file)
  status.value = ''
}

function newProject() {
  if (busy.value) return
  prompt.value = ''
  resultTitle.value = ''
  resultUrl.value = ''
  status.value = ''
  clearReference()
}

async function refreshLibrary() {
  if (!auth.isAuthenticated) return
  const request = ++libraryRequest
  libraryLoading.value = true
  libraryError.value = ''
  try {
    const { data } = await fetchMeImagesPage({ page: 0, size: 48, skill: 'video-studio' })
    if (request !== libraryRequest) return
    recentVideos.value = (Array.isArray(data) ? data : []).filter(row => row.imageUrl).map(row => ({
      id: row.id,
      url: row.imageUrl,
      title: row.conversationTitle?.trim() || '视频作品',
      date: row.createdAt ? new Date(row.createdAt).toLocaleString('zh-CN', { hour12: false }) : '',
    }))
  } catch (e) {
    if (request === libraryRequest) libraryError.value = getAxiosErrorMessage(e)
  } finally {
    if (request === libraryRequest) libraryLoading.value = false
  }
}

async function optimizePrompt() {
  if (busy.value || !prompt.value.trim()) return
  if (!auth.isAuthenticated) {
    status.value = '请先登录后使用提示词优化。'
    return
  }
  optimizing.value = true
  status.value = '正在优化提示词…'
  try {
    const { data } = await optimizeImageStudioPrompt({
      prompt: prompt.value.trim(),
      tool: activeMode.value === 'img2vid' ? '图生视频' : '文生视频',
      styleLabel: styleLabel.value,
      aspectLabel: aspectLabel.value,
      qualityLabel: `720p · ${durationSec.value} 秒 · 运动幅度 ${motionStrength.value}/10`,
      medium: 'video',
    })
    const optimized = data?.optimizedPrompt?.trim()
    if (optimized) prompt.value = optimized
    status.value = optimized ? '提示词已优化。' : '未返回提示词，请重试。'
  } catch (e) {
    status.value = getAxiosErrorMessage(e)
  } finally {
    optimizing.value = false
  }
}

// 轮询间隔也响应中止，用户离开或停止等待时立即释放定时器。
function waitForNextPoll(signal) {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted()
    const timer = window.setTimeout(() => {
      signal.removeEventListener('abort', abort)
      resolve()
    }, 15000)
    function abort() {
      window.clearTimeout(timer)
      reject(signal.reason)
    }
    signal.addEventListener('abort', abort, { once: true })
  })
}

async function submitVideo(payload, signal) {
  if (activeMode.value === 'txt2vid') {
    const { data } = await submitSora2Video(payload, { signal })
    return data
  }
  const [w, h] = payload.size.split('x').map(Number)
  const png = await buildReferencePngBlob(reference.value, w, h)
  signal.throwIfAborted()
  const form = new FormData()
  for (const [key, value] of Object.entries(payload)) form.append(key, value)
  form.append('input_reference', png, 'reference.png')
  const { data } = await submitSora2VideoMultipart(form, { signal })
  return data
}

async function waitForCompletion(videoId, signal) {
  for (let attempt = 0; attempt < 60; attempt++) {
    const { data } = await getSora2Task(videoId, { signal })
    if (data?.status === 'completed') return
    if (data?.status === 'failed') throw new Error(data.error?.message || data.error?.code || '视频生成失败')
    const percent = data?.progress
    progress.value = Number.isFinite(percent) ? Math.min(100, Math.max(0, percent)) : null
    status.value = data?.status === 'queued' ? '任务正在排队…' : '正在生成视频…'
    await waitForNextPoll(signal)
  }
  throw new Error('等待结果超时，请检查作品记录后再重试。')
}

async function runVideoGeneration() {
  if (busy.value) return
  if (!auth.isAuthenticated) {
    status.value = '请先登录后生成视频。'
    return
  }
  const text = prompt.value.trim()
  if (!text) {
    status.value = '请先填写视频描述。'
    return
  }
  if (activeMode.value === 'img2vid' && !reference.value) {
    status.value = '请选择起始帧图片。'
    return
  }
  generationController = new AbortController()
  const { signal } = generationController
  generating.value = true
  progress.value = null
  status.value = '正在提交视频任务…'
  try {
    const task = await submitVideo({ prompt: text, model: 'sora-2', seconds: String(durationSec.value), size: size.value }, signal)
    if (!task?.videoId) throw new Error('服务未返回任务编号')
    await waitForCompletion(task.videoId, signal)
    status.value = '正在保存成片…'
    progress.value = null
    const { data } = await finalizeSora2Task(task.videoId, { prompt: text }, { signal })
    if (!data?.imageUrl) throw new Error('未返回可播放地址')
    resultUrl.value = data.imageUrl
    resultTitle.value = text
    recentVideos.value.unshift({ id: data.imageId ?? task.videoId, url: data.imageUrl, title: text, date: '' })
    status.value = '成片已保存。'
    void refreshLibrary()
    await nextTick()
    void videoRef.value?.play().catch(() => {})
  } catch (e) {
    status.value = signal.aborted ? '已停止等待任务。' : getAxiosErrorMessage(e)
  } finally {
    generating.value = false
    generationController = null
  }
}

function stopWaiting() {
  generationController?.abort()
}

function chooseRecent(item) {
  resultTitle.value = item.title
  resultUrl.value = item.url
  nextTick(() => {
    videoRef.value?.focus({ preventScroll: true })
    void videoRef.value?.play().catch(() => {})
  })
}
function onVideoKeydown(e) {
  if (!videoRef.value) return
  const v = videoRef.value
  if (e.key === ' ' || e.code === 'Space') {
    e.preventDefault()
    if (v.paused) void v.play().catch(() => {})
    else v.pause()
  } else if (e.key === 'ArrowLeft') {
    e.preventDefault()
    v.currentTime = Math.max(0, v.currentTime - 1 / 30)
  } else if (e.key === 'ArrowRight') {
    e.preventDefault()
    v.currentTime = Math.min(v.duration || 0, v.currentTime + 1 / 30)
  } else if (e.key.toLowerCase() === 'f') {
    e.preventDefault()
    v.requestFullscreen?.()
  } else if (e.key.toLowerCase() === 'm') {
    e.preventDefault()
    v.muted = !v.muted
  }
}

onMounted(refreshLibrary)
onBeforeUnmount(() => {
  stopWaiting()
  clearReference()
})
</script>

<template>
  <article class="video-studio">
    <header class="video-heading">
      <div>
        <h1>视频创作</h1>
        <p>从一段描述或一张起始帧生成短片。</p>
      </div>
      <button type="button" class="video-button" :disabled="busy" @click="newProject">新建项目</button>
    </header>
    <div class="video-grid">
      <section class="video-form-block" aria-label="创作设置">
        <form class="video-form" @submit.prevent="runVideoGeneration">
          <fieldset class="video-fields" :disabled="busy">
            <legend class="video-sr">视频设置</legend>
            <div class="video-modes" role="group" aria-label="创作模式">
              <button type="button" :aria-pressed="activeMode === 'txt2vid'" @click="activeMode = 'txt2vid'">文生视频</button>
              <button type="button" :aria-pressed="activeMode === 'img2vid'" @click="activeMode = 'img2vid'">图生视频</button>
            </div>
            <div v-if="activeMode === 'img2vid'" class="video-reference">
              <div class="video-ref-main">
                <img v-if="referencePreview" :src="referencePreview" alt="已选起始帧" />
                <div>
                  <span class="video-label">起始帧</span>
                  <p>JPEG、PNG 或 WebP，提交时居中裁切为 {{ size }}。</p>
                </div>
              </div>
              <div class="video-controls">
                <button type="button" class="video-button" @click="referenceInput?.click()">{{ reference ? '更换图片' : '选择图片' }}</button>
                <button v-if="reference" type="button" class="video-link" @click="clearReference">移除</button>
                <input ref="referenceInput" hidden type="file" accept="image/jpeg,image/png,image/webp" @change="selectReference" />
              </div>
            </div>
            <label for="video-prompt" class="video-label">视频描述</label>
            <textarea id="video-prompt" v-model="prompt" rows="5" placeholder="描述主体、场景和镜头如何移动…" />
            <div class="video-samples">
              <span>示例</span>
              <button v-for="example in examples" :key="example" type="button" @click="prompt = example">{{ example }}</button>
            </div>
            <div class="video-options">
              <label>时长
                <select v-model="durationSec"><option v-for="duration in [4,8,12]" :key="duration" :value="duration">{{ duration }} 秒</option></select>
              </label>
              <label>画幅
                <select v-model="size"><option value="1280x720">16:9 横屏</option><option value="720x1280">9:16 竖屏</option></select>
              </label>
            </div>
            <details class="video-optimize">
              <summary>提示词优化</summary>
              <div class="video-options">
                <label>风格
                  <select v-model="styleLabel"><option v-for="style in ['写实','电影感','动画','3D','像素','水墨']" :key="style">{{ style }}</option></select>
                </label>
                <label>运动幅度 {{ motionStrength }}/10
                  <input v-model.number="motionStrength" type="range" min="1" max="10" />
                </label>
              </div>
              <button type="button" class="video-button" :disabled="!prompt.trim()" @click="optimizePrompt">{{ optimizing ? '优化中…' : '优化描述' }}</button>
            </details>
          </fieldset>
          <button type="submit" class="video-primary" :disabled="busy">{{ generating ? '生成中…' : '生成视频' }}</button>
          <p v-if="!auth.isAuthenticated" class="video-help">
            <RouterLink :to="{path:'/login', query:{redirect:'/video-gen'}}">登录</RouterLink>后可生成视频并保存作品。
          </p>
          <p v-if="status" class="video-status" role="status">{{ status }}</p>
          <div v-if="generating" class="video-controls">
            <progress aria-label="视频任务进度" :value="progress ?? undefined" max="100"></progress>
            <button type="button" class="video-link" @click="stopWaiting">停止等待</button>
          </div>
        </form>
      </section>
      <section class="video-preview" aria-labelledby="video-preview-title">
        <h2 id="video-preview-title">成片预览</h2>
        <div v-if="resultUrl" class="video-screen">
          <video ref="videoRef" :src="resultUrl" controls playsinline tabindex="0" aria-label="成片播放器" @keydown="onVideoKeydown" />
        </div>
        <div v-else class="video-screen video-screen--empty">
          <svg width="44" height="40" viewBox="0 0 44 40" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
            <rect x="2" y="5" width="40" height="30" rx="2" /><path d="m19 14 9 6-9 6zM8 1v8m7-8v8m14-8v8m7-8v8" />
          </svg>
          <p>{{ generating ? '成片生成后会在这里显示' : '等待生成视频' }}</p>
        </div>
        <p v-if="resultTitle" class="video-caption">{{ resultTitle }}</p>
        <section class="video-history" aria-labelledby="video-history-title">
          <div class="video-section-head">
            <h2 id="video-history-title">最近成片</h2>
            <button v-if="auth.isAuthenticated" class="video-link" type="button" :disabled="libraryLoading" @click="refreshLibrary">刷新</button>
          </div>
          <p v-if="libraryError" class="video-help" role="alert">{{ libraryError }}</p>
          <p v-else-if="!recentVideos.length" class="video-help">{{ libraryLoading ? '正在加载…' : auth.isAuthenticated ? '暂无视频作品。' : '登录后可查看已保存的作品。' }}</p>
          <ul v-if="recentVideos.length" class="video-list">
            <li v-for="item in recentVideos" :key="item.id">
              <button class="video-item" type="button" :disabled="busy" @click="chooseRecent(item)">
                <span>{{ item.title }}</span><small>{{ item.date }}</small>
              </button>
            </li>
          </ul>
        </section>
      </section>
    </div>
  </article>
</template>

<style scoped>
.video-studio {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: auto;
  color: #181b22;
  background: #fff;
  padding: clamp(20px, 3.6vw, 54px);
  color-scheme: light;
}
.video-studio *, .video-studio *::before, .video-studio *::after { box-sizing: border-box; }
.video-heading, .video-grid { width: min(100%, 1230px); margin-inline: auto; }
.video-heading { display: flex; align-items: end; justify-content: space-between; gap: 16px; padding-bottom: clamp(21px, 2.6vw, 36px); border-bottom: 1px solid #c9ced8; }
.video-heading h1 { margin: 0; color: #171a20; font-size: clamp(30px, 3.6vw, 54px); letter-spacing: -.055em; line-height: 1.18; }
.video-heading p, .video-caption, .video-help, .video-reference p { font-size: 14px; line-height: 1.55; color: #535f70; }
.video-heading p { margin: 10px 0 0; }
.video-grid { display: grid; grid-template-columns: minmax(275px, .84fr) minmax(0, 1.16fr); gap: clamp(24px, 3vw, 48px); align-items: start; padding-top: clamp(24px, 3vw, 38px); }
.video-grid > * { min-width: 0; }
.video-grid h2 { margin: 0; font-size: 19px; line-height: 1.4; letter-spacing: -.025em; }
.video-fields { margin: 0; padding: 0; border: 0; min-inline-size: 0; }
.video-sr { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); overflow: hidden; white-space: nowrap; }
.video-modes { display: flex; width: max-content; max-width: 100%; padding: 3px; gap: 3px; background: #f0f2f6; border-radius: 7px; margin-bottom: 22px; }
.video-modes button { border: 0; border-radius: 5px; padding: 8px 14px; background: none; color: #4e5869; font: inherit; font-size: 14px; font-weight: 560; cursor: pointer; }
.video-modes button[aria-pressed="true"] { background: white; color: #002fa7; box-shadow: 0 0 0 1px #d4dae4; }
.video-label, .video-options label { display: block; font-size: 14px; font-weight: 600; color: #262c37; }
.video-studio textarea, .video-studio select {
  width: 100%; min-width: 0; border: 1px solid #aeb6c3; border-radius: 6px;
  padding: 9px 11px; color: #151922; background-color: #fff; font: inherit; font-size: 15px; font-weight: 430;
}
.video-studio textarea { margin-top: 8px; display: block; min-height: 110px; line-height: 1.65; resize: vertical; }
.video-studio textarea::placeholder { color: #677383; }
.video-options { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); align-items: start; gap: 12px; margin-block: 20px; }
.video-options select { display: block; height: 43px; margin-top: 7px; }
.video-options input[type="range"] { display: block; width: 100%; height: 43px; margin: 7px 0 0; accent-color: #002fa7; }
.video-optimize { border-top: 1px solid #d5dae3; margin: 0 0 18px; }
.video-optimize summary { width: fit-content; padding: 12px 0 6px; font-size: 14px; font-weight: 580; cursor: pointer; }
.video-optimize .video-options { margin-block: 12px; }
.video-samples { margin-top: 8px; display: flex; flex-wrap: wrap; gap: 4px 10px; font-size: 12px; color: #5b6677; }
.video-samples button { padding: 0; border: 0; background: none; font: inherit; color: #002fa7; cursor: pointer; text-align: left; text-underline-offset: 3px; }
.video-samples button:hover, .video-link:hover { text-decoration: underline; }
.video-button, .video-primary {
  border-radius: 6px; border: 1px solid #b5becd; background: #fff; color: #213044;
  padding: 9px 14px; min-height: 40px; font: inherit; font-weight: 570; font-size: 14px; cursor: pointer;
}
.video-button:hover:not(:disabled), .video-item:hover:not(:disabled) { background: #f2f5fa; }
.video-primary { width: 100%; min-height: 46px; border-color: #002fa7; background: #002fa7; color: #fff; }
.video-primary:hover:not(:disabled) { background: #00247d; }
.video-studio :disabled { cursor: default; opacity: .65; }
.video-reference { margin-bottom: 18px; padding: 13px; border: 1px solid #d5dae3; border-radius: 6px; }
.video-ref-main, .video-controls { display: flex; align-items: center; gap: 10px; }
.video-ref-main { margin-bottom: 10px; }
.video-ref-main img { width: 56px; height: 50px; object-fit: cover; border-radius: 3px; }
.video-reference p { margin: 4px 0 0; font-size: 12px; }
.video-link { border: 0; background: transparent; color: #002fa7; font: inherit; font-size: 13px; padding: 5px 2px; cursor: pointer; }
.video-help, .video-status { margin: 12px 0; }
.video-help a { color: #002fa7; }
.video-status { font-size: 14px; line-height: 1.5; color: #293c5f; overflow-wrap: anywhere; }
.video-controls progress { height: 8px; max-width: 60%; accent-color: #002fa7; }
.video-screen { display: grid; margin-top: 12px; aspect-ratio: 16/9; border: 1px solid #d4dae3; border-radius: 7px; overflow: hidden; background: #141720; }
.video-screen--empty { align-content: center; justify-items: center; gap: 12px; color: #516588; background: #f0f3f8; }
.video-screen--empty p { margin: 0; color: #536178; font-size: 14px; }
.video-screen video { width: 100%; height: 100%; min-height: 0; object-fit: contain; }
.video-caption { margin: 8px 0; overflow-wrap: anywhere; }
.video-section-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.video-history { border-top: 1px solid #d5dae3; margin-top: 24px; padding-top: 18px; }
.video-list { margin: 10px 0; padding: 0; list-style: none; max-height: 300px; overflow-y: auto; }
.video-item { width: 100%; text-align: left; display: grid; gap: 3px; padding: 10px 6px; border: 0; border-bottom: 1px solid #e2e5e9; background: transparent; font: inherit; color: #252d39; cursor: pointer; }
.video-item span { overflow-wrap: anywhere; }
.video-item small { color: #5b6472; font-size: 12px; }
.video-studio :is(input,select,textarea,summary,button,video,a):focus-visible { outline: 3px solid #002fa7; outline-offset: 2px; }
@media (max-width: 975px) {
  .video-grid { grid-template-columns: minmax(0,1fr); }
  .video-preview { border-top: 1px solid #d5dae3; padding-top: 18px; }
}
@media (max-width: 550px) {
  .video-studio { padding: 18px 16px 32px; }
  .video-heading { align-items: center; }
  .video-heading .video-button { flex-shrink: 0; padding: 8px 10px; }
  .video-studio textarea, .video-studio select { font-size: 16px; }
}
</style>
