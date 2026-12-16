<script setup>
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { storeToRefs } from 'pinia'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { streamChat } from '../api/chat'
import { fetchConversations, fetchConversationMessages } from '../api/conversations'
import { getAxiosErrorMessage } from '../utils/httpError'
import ChatComposerDock from '../components/chat/ChatComposerDock.vue'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import ChatEmptyState from '../components/chat/ChatEmptyState.vue'
import ChatGenImageCard from '../components/chat/ChatGenImageCard.vue'
import ChatConversationInpaintOverlay from '../components/chat/ChatConversationInpaintOverlay.vue'
import ChatProfileDrawer from '../components/chat/ChatProfileDrawer.vue'
import SiteMailBell from '../components/site-mail/SiteMailBell.vue'
import ChatSessionTimeline from '../components/chat/ChatSessionTimeline.vue'
import {
  DEFAULT_FAST_FREEFORM_FAMILY,
  FAST_FREEFORM_FAMILY_IDS,
  migrateStoredPreference,
  apiModelIdForFamily,
} from '../constants/fastFreeformModels'
import { normalizeMessage, messagesToApiPayload } from '../utils/chatMessage'
import { sessionTitleFromUserContent, firstUserLinePlain } from '../utils/sessionTitle'
import { buildImageConversationContext } from '../utils/imageConversationContext'
import {
  attachVisionImagesToLastUser,
  blobAttachmentsToImageParts,
} from '../utils/chatVisionPayload'
import { shouldShowFreeformNoImageHint } from '../utils/freeformImageCapabilityHint'
import {
  fetchConversationImages,
  uploadConversationImage,
  generateErnieConversationImage,
  generateErnieConversationImageInpaint,
} from '../api/conversationImages'
import { chatTurnPointsCost } from '../constants/pointCosts'

const STORAGE_FAST_FREEFORM_MODEL = 'uigpt_fast_freeform_model_v1'
/** 历史键：深度推理不再持久化，挂载时清除以免旧环境一直为「开」 */
const STORAGE_FAST_FREEFORM_DEEP_LEGACY = 'uigpt_fast_freeform_deep_reasoning_v1'

function readFastFreeformModelPref() {
  try {
    const raw = localStorage.getItem(STORAGE_FAST_FREEFORM_MODEL)
    return migrateStoredPreference(raw)
  } catch {
    /* ignore */
  }
  return DEFAULT_FAST_FREEFORM_FAMILY
}

/** 稳定 key，供 TransitionGroup 与列表 diff */
let msgUid = 0


const auth = useAuthStore()
const { token: authToken } = storeToRefs(auth)
const route = useRoute()
const router = useRouter()

/** 发往 API易 的对话 model id（已登录用户可选；访客由服务端默认） */
const fastFreeformModelId = ref(readFastFreeformModelPref())

/** 深度推理（更强推理路由）；默认关，仅本会话手动开启；刷新或换登录令牌后关 */
const freeformDeepReasoning = ref(false)

/** 生成接口在 JSON 中返回 `b64_json` 时优先拼 data URL；历史列表仍仅有 imageUrl */
function displayUrlFromConversationImagePayload(data) {
  const b64 = data?.b64_json
  if (b64 != null && String(b64).trim() !== '') {
    const mime =
      data.b64_mime_type != null && String(data.b64_mime_type).trim() !== ''
        ? String(data.b64_mime_type).trim()
        : 'image/png'
    return `data:${mime};base64,${String(b64).trim()}`
  }
  return data?.imageUrl ?? ''
}

const messages = ref([])
/** 输入框旁参考图预览（object URL），发送后并入用户消息 */
const composerAttachments = ref([])
const input = ref('')
const sending = ref(false)
/** @type {AbortController | null} */
let streamAbort = null
const imageGenerationCancelled = ref(false)
const error = ref('')
/** 自由对话下检测到生图诉求时，提示本模式不自动出图 */
const freeformNoImageHint = ref('')
const FREEFORM_NO_IMAGE_HINT_TEXT =
  '如需生成图片，请前往「图片创作」。'
const listRef = ref(null)
const composer = ref(null)
const timeline = ref(null)
const starters = [
  { icon: 'pen', title: '梳理设计思路', prompt: '帮我梳理一个设计方案，请先问我目标用户、使用场景和设计约束。' },
  { icon: 'code', title: '读懂一段代码', prompt: '请帮我逐步解释下面的代码，并指出可以简化的地方。\n\n' },
  { icon: 'brief', title: '撰写创作简报', prompt: '我需要写一份创作简报，请引导我整理目标、受众、视觉方向和交付物。' },
]
function chooseStarter(prompt) {
  input.value = prompt
  nextTick(() => composer.value?.focus())
}
/** @type {import('vue').Ref<number | null>} */
const conversationId = ref(null)

/** 取助手消息前最近一条用户正文（去掉末尾「参考图」附言），不含兜底句 */
function userPlainBeforeAssistantFromList(msgs, assistantIdx) {
  for (let i = assistantIdx - 1; i >= 0; i--) {
    const u = msgs[i]
    if (u?.role === 'user') {
      return (u.content || '').replace(/\n\[参考图\][\s\S]*$/, '').trim()
    }
  }
  return ''
}

/** 取助手消息前最近一条用户正文（去掉末尾「参考图」附言），供文生图请求体 */
function lastUserPlainBefore(aiIdx) {
  const raw = userPlainBeforeAssistantFromList(messages.value, aiIdx)
  return raw || '（根据上下文出图）'
}

/** 历史会话重新出图：已无通用参数面板，固定比例与风格交由服务端默认处理 */
function legacyAspectForRegen() {
  return '1:1'
}

function legacyStyleForRegen() {
  return ''
}

const sidebarList = ref([])
const profileOpen = ref(false)
const profileWrapRef = ref(null)
const profileDrawerRef = ref(null)

/** 已有用户发言或载入的历史会话：消息区 + 底部输入栏 */
const chatActive = computed(() => messages.value.some((m) => m.role === 'user'))

function gallerySkillForMessage(m) {
  const id = m.skillId
  if (id === 'mockup' || id === 'wireframe' || id === 'retouch' || id === 'palette') return id
  const lb = m.skillLabel || ''
  if (lb.includes('效果图')) return 'mockup'
  if (lb.includes('原型')) return 'wireframe'
  if (lb.includes('修图')) return 'retouch'
  if (lb.includes('配色')) return 'palette'
  return 'mockup'
}

/** 已登录用户本轮流式对话预扣积分（与后端 ChatController#chatTurnCost 一致；访客为 0） */
const composerChatTurnCost = computed(() =>
  auth.isAuthenticated ? chatTurnPointsCost(freeformDeepReasoning.value) : 0,
)

const chatInsufficientPointsForSend = computed(
  () => auth.isAuthenticated && auth.points < composerChatTurnCost.value,
)

const activeConversationId = computed(() => {
  const q = route.query.conversation
  if (q == null || q === '') return null
  const n = Number(typeof q === 'string' ? q : Array.isArray(q) ? q[0] : '')
  return Number.isNaN(n) ? null : n
})

/** 顶栏：当前会话名（首条用户提问首行，不超过 10 字） */
const topBarSessionTitle = computed(() => {
  const firstUser = messages.value.find((m) => m.role === 'user')
  if (firstUser?.content) {
    const t = sessionTitleFromUserContent(firstUser.content, 10)
    if (t) return t
  }
  if (auth.isAuthenticated && conversationId.value != null) {
    const row = sidebarList.value.find((c) => c.id === conversationId.value)
    if (row?.title) {
      const t = sessionTitleFromUserContent(row.title, 10)
      return t || row.title
    }
  }
  return '多模态对话'
})

const topBarSessionTitleTooltip = computed(() => {
  const firstUser = messages.value.find((m) => m.role === 'user')
  if (firstUser?.content) {
    const full = firstUserLinePlain(firstUser.content)
    if (full) return full
  }
  if (auth.isAuthenticated && conversationId.value != null) {
    const row = sidebarList.value.find((c) => c.id === conversationId.value)
    if (row?.title) return row.title
  }
  return ''
})

async function scrollToEnd() {
  await nextTick()
  const el = listRef.value
  if (el) el.scrollTop = el.scrollHeight
}

watch(
  messages,
  () => {
    if (chatActive.value) scrollToEnd()
  },
  { deep: true },
)

async function loadSidebarConversations() {
  if (!auth.isAuthenticated) {
    sidebarList.value = []
    return
  }
  try {
    const { data } = await fetchConversations()
    sidebarList.value = data
  } catch {
    sidebarList.value = []
  }
}

function openConversation(id) {
  router.push({ path: '/chat', query: { conversation: String(id) } })
}

function revokeComposerAttachments() {
  for (const a of composerAttachments.value) {
    if (a.url?.startsWith('blob:')) URL.revokeObjectURL(a.url)
  }
  composerAttachments.value = []
}

function revokeAllMessageBlobs() {
  for (const m of messages.value) {
    m.attachments?.forEach((x) => {
      if (x.url?.startsWith('blob:')) URL.revokeObjectURL(x.url)
    })
  }
}

function newChat() {
  stopGeneration()
  conversationId.value = null
  revokeComposerAttachments()
  revokeAllMessageBlobs()
  messages.value = []
  input.value = ''
  router.replace({ path: '/chat', query: {} })
  error.value = ''
  freeformNoImageHint.value = ''
}

async function logout() {
  profileOpen.value = false
  await auth.logout()
  conversationId.value = null
  messages.value = []
  sidebarList.value = []
  router.push('/login')
}

function onDocClick(e) {
  if (!(e.target instanceof Node)) return
  if (
    e.target.closest?.('.pp-shell') ||
    e.target.closest?.('.pp-modal-shell') ||
    e.target.closest?.('.sb-modal-backdrop') ||
    e.target.closest?.('.srl-modal-backdrop') ||
    e.target.closest?.('.gen-regen-backdrop') ||
    e.target.closest?.('.cvi-backdrop') ||
    e.target.closest?.('.sb-ctx-menu') ||
    e.target.closest?.('.srl-ctx') ||
    e.target.closest?.('.delconv-shell') ||
    e.target.closest?.('.site-mail-wrap') ||
    e.target.closest?.('.sm-shell')
  ) {
    return
  }
  const pw = profileWrapRef.value
  if (pw && !pw.contains(e.target)) {
    profileOpen.value = false
  }
}

/** 会话内局部重绘全屏流程（蒙版 → 提示词）；Escape 由 onDocKeydown 关闭 */
const inpaintOpen = ref(false)
/** @type {import('vue').Ref<number | null>} */
const inpaintAiIdx = ref(null)
const inpaintImageUrl = ref('')
const inpaintInitialPrompt = ref('')
const inpaintSubmitting = ref(false)

function closeConvInpaint() {
  inpaintOpen.value = false
  inpaintAiIdx.value = null
  inpaintImageUrl.value = ''
  inpaintInitialPrompt.value = ''
  inpaintSubmitting.value = false
}

watch(fastFreeformModelId, (v) => {
  try {
    if (FAST_FREEFORM_FAMILY_IDS.has(v)) localStorage.setItem(STORAGE_FAST_FREEFORM_MODEL, v)
  } catch {
    /* ignore */
  }
})

watch(authToken, (now, prev) => {
  if (now && prev !== undefined && now !== prev) {
    freeformDeepReasoning.value = false
  }
})

function onDocKeydown(e) {
  if (e.key !== 'Escape') return
  if (inpaintOpen.value) {
    closeConvInpaint()
    return
  }
  if (regenModalOpen.value) {
    closeGenRegenerateModal()
    return
  }
  if (!profileOpen.value) return
  profileOpen.value = false
}

onMounted(() => {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.removeItem(STORAGE_FAST_FREEFORM_DEEP_LEGACY)
    }
  } catch {
    /* ignore */
  }
  if (auth.isAuthenticated) {
    void auth.refreshMe()
  }
  if (chatActive.value) scrollToEnd()
  document.addEventListener('click', onDocClick)
  document.addEventListener('keydown', onDocKeydown)
  loadSidebarConversations()
})

onUnmounted(() => {
  stopGeneration()
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onDocKeydown)
  revokeComposerAttachments()
  revokeAllMessageBlobs()
})

watch(
  () => auth.isAuthenticated,
  (v) => {
    if (v) loadSidebarConversations()
    else sidebarList.value = []
  },
)

watch(
  () => ({ q: route.query.conversation, authed: auth.isAuthenticated }),
  async ({ q, authed }, _, onCleanup) => {
    let current = true
    onCleanup(() => { current = false })
    if (!authed) {
      conversationId.value = null
      if (q != null && q !== '') {
        router.replace({ path: '/chat', query: {} })
      }
      return
    }
    if (q == null || q === '') {
      return
    }
    const id = Number(typeof q === 'string' ? q : Array.isArray(q) ? q[0] : '')
    if (Number.isNaN(id)) return
    stopGeneration()
    error.value = ''
    freeformNoImageHint.value = ''
    try {
      const [msgRes, imgRes] = await Promise.all([
        fetchConversationMessages(id),
        fetchConversationImages(id, { offset: 0, limit: 200 }).catch(() => ({ data: [] })),
      ])
      if (!current) return
      const msgs = msgRes.data.map((m) => ({
        ...normalizeMessage(m),
        _key: ++msgUid,
      }))
      applyConversationImages(msgs, imgRes.data || [])
      revokeAllMessageBlobs()
      messages.value = msgs
      conversationId.value = id
      await scrollToEnd()
    } catch (e) {
      if (!current) return
      error.value = getAxiosErrorMessage(e)
      router.replace({ path: '/chat', query: {} })
    }
  },
  { immediate: true },
)

/**
 * 将会话图片表合并进助手消息的 genCard（按 messageSortOrder 对齐 chat_messages.sort_order）
 * @param {ReturnType<normalizeMessage>[]} msgs
 * @param {Array<{ id: number, messageSortOrder: number, skillId: string, imageUrl: string, createdAt?: string }>} images
 */
function applyConversationImages(msgs, images) {
  const bySort = new Map()
  for (const im of images) {
    const k = im.messageSortOrder
    if (!bySort.has(k)) bySort.set(k, [])
    bySort.get(k).push(im)
  }
  for (let mi = 0; mi < msgs.length; mi++) {
    const m = msgs[mi]
    if (m.role !== 'assistant') continue
    const so = m.sortOrder
    if (so == null) continue
    const list = bySort.get(so)
    if (!list?.length) continue
    const sorted = [...list].sort((a, b) => {
      const ta = a.createdAt ? Date.parse(a.createdAt) : 0
      const tb = b.createdAt ? Date.parse(b.createdAt) : 0
      return tb - ta
    })
    if (!m.skillId && sorted[0]?.skillId) {
      m.skillId = sorted[0].skillId
    }
    const hint = userPlainBeforeAssistantFromList(msgs, mi)
    const card = {
      phase: 'done',
      statusText: '生成完成',
      progress: 100,
      collapsed: false,
      images: sorted.map((im) => ({
        id: String(im.id),
        serverImageId: im.id,
        url: im.imageUrl,
        favorite: Boolean(im.favorite),
        params: {},
      })),
    }
    if (hint) card.lastUserPrompt = hint
    m.genCard = card
  }
}

/**
 * 单张生成图写入 MinIO + chat_conversation_images（已有 serverImageId 则跳过）
 * @param {number} cid
 * @param {number} sortOrder
 * @param {string} skillId
 * @param {{ url: string, serverImageId?: number }} img
 * @param {string} fileStem
 */
async function uploadOneGenImageToMinio(cid, sortOrder, skillId, img, fileStem) {
  if (img?.serverImageId != null && img.serverImageId !== '') {
    return { ...img }
  }
  const blob = await fetch(img.url, { mode: 'cors' }).then((r) => r.blob())
  const fd = new FormData()
  fd.append('file', blob, `${fileStem}.png`)
  fd.append('messageSortOrder', String(sortOrder))
  fd.append('skillId', skillId)
  const { data } = await uploadConversationImage(cid, fd)
  return {
    ...img,
    url: data.imageUrl,
    serverImageId: data.id,
    favorite: Boolean(data.favorite),
  }
}

async function persistGenImagesToMinio(aiIdx, skillId) {
  const cid = conversationId.value
  const m = messages.value[aiIdx]
  if (!auth.isAuthenticated || cid == null || !m?.genCard?.images?.length) return
  const sortOrder = m.sortOrder ?? aiIdx
  const imgs = m.genCard.images
  for (let i = 0; i < imgs.length; i++) {
    try {
      imgs.splice(i, 1, await uploadOneGenImageToMinio(cid, sortOrder, skillId, imgs[i], `gen-${Date.now()}-${i}`))
    } catch (e) {
      console.warn('MinIO 上传失败（请检查服务与跨域）', e)
    }
  }
}

function onImageFavoriteChange() {
  profileDrawerRef.value?.refreshDashboard?.()
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

/** 重新生成：优先用卡片上图的「比例 / 风格」药丸，否则回落默认 */
function aspectStyleForRegenerate(m) {
  const img0 = m?.genCard?.images?.[0]
  const p = img0?.params || {}
  const aspect =
    typeof p.size === 'string' && p.size.trim() ? p.size.trim() : legacyAspectForRegen()
  const style =
    typeof p.style === 'string' && p.style.trim() ? p.style.trim() : legacyStyleForRegen()
  return { aspectKey: aspect, styleLabel: style }
}

/** 重新生成提示词弹窗 */
const regenModalOpen = ref(false)
/** @type {import('vue').Ref<number | null>} */
const regenModalAiIdx = ref(null)
const regenModalPrompt = ref('')

function openGenRegenerateModal(aiIdx) {
  const m = messages.value[aiIdx]
  if (!m?.genCard || m.genCard.phase !== 'done' || !m.genCard.images?.length) return
  const stored = m.genCard.lastUserPrompt
  const fromStored = typeof stored === 'string' && stored.trim() ? stored.trim() : ''
  const fromUser = userPlainBeforeAssistantFromList(messages.value, aiIdx)
  regenModalPrompt.value = fromStored || fromUser
  regenModalAiIdx.value = aiIdx
  regenModalOpen.value = true
  error.value = ''
}

function closeGenRegenerateModal() {
  regenModalOpen.value = false
  regenModalAiIdx.value = null
  regenModalPrompt.value = ''
}

async function confirmGenRegenerate() {
  const aiIdx = regenModalAiIdx.value
  const text = regenModalPrompt.value.trim()
  if (aiIdx == null) return
  if (!text) {
    error.value = '请输入提示词。'
    return
  }
  const m = messages.value[aiIdx]
  if (!m?.genCard) return

  const { aspectKey, styleLabel } = aspectStyleForRegenerate(m)
  const regenSkill = gallerySkillForMessage(m)

  closeGenRegenerateModal()

  imageGenerationCancelled.value = false
  m.genCard = {
    ...m.genCard,
    phase: 'drawing',
    statusText: '重新生成中…',
    progress: 28,
    images: [],
    collapsed: false,
  }
  await sleep(900)
  await runImagePipeline(aiIdx, aspectKey, styleLabel, regenSkill, text, {
    conversationId: conversationId.value,
  })
}

/** 局部重绘提示词预填：上次本卡片的重绘词 > 出图 userMessage > 最近用户气泡 */
function inpaintPromptSeed(m, aiIdx) {
  const li = typeof m?.genCard?.lastInpaintPrompt === 'string' ? m.genCard.lastInpaintPrompt.trim() : ''
  if (li) return li
  const lu = typeof m?.genCard?.lastUserPrompt === 'string' ? m.genCard.lastUserPrompt.trim() : ''
  if (lu) return lu
  return lastUserPlainBefore(aiIdx)
}

function openConvInpaint(aiIdx) {
  const m = messages.value[aiIdx]
  const img = m?.genCard?.images?.[0]
  if (!auth.isAuthenticated || conversationId.value == null) {
    error.value = '请登录后在会话中使用局部重绘。'
    return
  }
  if (!m?.genCard || m.genCard.phase !== 'done' || !img?.url || img.serverImageId == null) {
    error.value = '请等待图片生成完成后再试，或刷新页面后重试。'
    return
  }
  inpaintAiIdx.value = aiIdx
  inpaintImageUrl.value = img.url
  inpaintInitialPrompt.value = inpaintPromptSeed(m, aiIdx)
  inpaintOpen.value = true
  error.value = ''
}

async function onConvInpaintSubmit({ prompt, maskPng }) {
  const aiIdx = inpaintAiIdx.value
  const cid = conversationId.value
  const m = aiIdx != null ? messages.value[aiIdx] : null
  if (!m?.genCard || cid == null || !maskPng) return

  const img0 = m.genCard.images?.[0]
  if (!img0?.serverImageId) return

  const text = (prompt || '').trim()
  if (!text) {
    error.value = '请输入局部重绘提示词。'
    return
  }

  const { aspectKey, styleLabel } = aspectStyleForRegenerate(m)
  const skillId = gallerySkillForMessage(m)

  const prevSnap = {
    phase: 'done',
    statusText: m.genCard.statusText,
    progress: 100,
    collapsed: m.genCard.collapsed,
    images: (m.genCard.images || []).map((i) => ({ ...i })),
    lastUserPrompt: m.genCard.lastUserPrompt,
    lastInpaintPrompt: m.genCard.lastInpaintPrompt,
    variantGroups: m.genCard.variantGroups,
    variantSelected: m.genCard.variantSelected,
  }

  inpaintSubmitting.value = true
  error.value = ''

  m.genCard = {
    ...m.genCard,
    phase: 'thinking',
    statusText: '正在提交局部重绘…',
    progress: 25,
    collapsed: false,
  }

  const fd = new FormData()
  fd.append('messageSortOrder', String(m.sortOrder ?? aiIdx))
  fd.append('skillId', skillId)
  fd.append('userMessage', text)
  if (m.content?.trim()) fd.append('assistantReply', m.content.trim())
  fd.append('sourceImageId', String(img0.serverImageId))
  fd.append('aspectKey', aspectKey)
  fd.append('styleLabel', styleLabel)
  fd.append('mask', maskPng, 'mask.png')
  const ctx = buildImageConversationContext(messages.value, aiIdx)
  if (ctx) fd.append('imageConversationContext', ctx)

  try {
    const { data } = await generateErnieConversationImageInpaint(cid, fd)
    m.genCard = {
      phase: 'done',
      statusText: '生成完成',
      progress: 100,
      collapsed: false,
      lastUserPrompt: prevSnap.lastUserPrompt,
      lastInpaintPrompt: text,
      images: [
        {
          id: String(data.id),
          serverImageId: data.id,
          url: displayUrlFromConversationImagePayload(data),
          favorite: Boolean(data.favorite),
          params: {
            size: aspectKey,
            style: styleLabel,
            model: 'GPT Image 局部重绘（APIYi）',
          },
        },
      ],
    }
    closeConvInpaint()
    void auth.refreshMe()
  } catch (e) {
    const msg = getAxiosErrorMessage(e)
    error.value = msg
    console.warn('局部重绘失败', e)
    m.genCard = {
      ...m.genCard,
      ...prevSnap,
      phase: 'done',
    }
  } finally {
    inpaintSubmitting.value = false
  }
}

/** 新一轮效果图开始时收起上一轮已完成卡片（时间线缩略条） */
function collapsePreviousGenCards() {
  for (const m of messages.value) {
    if (m.role === 'assistant' && m.genCard && m.genCard.phase === 'done' && m.genCard.images?.length) {
      m.genCard = { ...m.genCard, collapsed: true }
    }
  }
}

function setGenCardFailed(aiIdx, msg) {
  const m = messages.value[aiIdx]
  if (!m || m.role !== 'assistant') return
  const text = typeof msg === 'string' && msg.trim() ? msg.trim() : '图片生成失败'
  m.genCard = {
    phase: 'failed',
    statusText: text,
    progress: 0,
    images: [],
    collapsed: false,
  }
}

/**
 * 会话文生图：服务端调用 APIYi，写入 COS。
 * @param {number | null | undefined} [explicitConvId] 流式结束后返回的会话 id（避免 ref 尚未同步）
 */
async function runErnieImagePipeline(
  aiIdx,
  aspectKey,
  styleLabel,
  persistSkillId,
  userMessagePlain,
  explicitConvId,
) {
  const touch = () => messages.value[aiIdx]
  let m = touch()
  if (!m || m.role !== 'assistant') return

  const cid =
    explicitConvId != null && !Number.isNaN(Number(explicitConvId))
      ? Number(explicitConvId)
      : conversationId.value
  if (cid == null || Number.isNaN(cid)) {
    throw new Error('会话未就绪')
  }

  collapsePreviousGenCards()
  m.genCard = {
    phase: 'thinking',
    statusText: '正在生成绘图提示词并调用文生图模型…',
    progress: 30,
    images: [],
    collapsed: false,
  }

  const assistantText = m.content || ''
  const userMessage = (userMessagePlain || '').trim() || '（根据上下文出图）'
  const imageConversationContext = buildImageConversationContext(messages.value, aiIdx)
  const { data } = await generateErnieConversationImage(cid, {
    messageSortOrder: m.sortOrder ?? aiIdx,
    skillId: persistSkillId,
    userMessage,
    assistantReply: assistantText,
    imageConversationContext: imageConversationContext || undefined,
    aspectKey,
    styleLabel,
    tierMode: 'fast',
  })

  m = touch()
  if (!m || imageGenerationCancelled.value) return

  m.genCard = {
    phase: 'done',
    statusText: '生成完成',
    progress: 100,
    collapsed: false,
    lastUserPrompt: userMessage,
    images: [
      {
        id: String(data.id),
        serverImageId: data.id,
        url: displayUrlFromConversationImagePayload(data),
        favorite: Boolean(data.favorite),
        params: {
          size: aspectKey,
          style: styleLabel,
          model: 'GPT Image（APIYi）',
        },
      },
    ],
  }
  void auth.refreshMe()
}

/**
 * 会话内文生图（服务端 APIYi → COS）。
 * @param {{ conversationId?: number | null }} [opts] 流式返回的会话 id，优先于 ref
 */
async function runImagePipeline(aiIdx, aspectKey, styleLabel, persistSkillId, userMessagePlain, opts = {}) {
  const m = messages.value[aiIdx]
  if (!m || m.role !== 'assistant') return

  const cidRaw = opts.conversationId ?? conversationId.value
  const cid =
    cidRaw != null && cidRaw !== '' && !Number.isNaN(Number(cidRaw)) ? Number(cidRaw) : null

  if (!auth.isAuthenticated) {
    const msg = '使用文生图请先登录；本站已不再使用演示占位图。'
    error.value = msg
    setGenCardFailed(aiIdx, msg)
    return
  }

  if (cid == null) {
    const msg = '会话未就绪，请重新发送本条消息。'
    error.value = msg
    setGenCardFailed(aiIdx, msg)
    return
  }

  try {
    await runErnieImagePipeline(aiIdx, aspectKey, styleLabel, persistSkillId, userMessagePlain, cid)
  } catch (e) {
    const msg = getAxiosErrorMessage(e)
    error.value = msg
    console.warn('文生图失败', e)
    setGenCardFailed(aiIdx, msg)
  }
}

function stopGeneration() {
  streamAbort?.abort()
  imageGenerationCancelled.value = true
}

async function send() {
  const text = input.value.trim()
  if (!text || sending.value) return
  if (auth.isAuthenticated && auth.points < chatTurnPointsCost(freeformDeepReasoning.value)) return
  const fastFreeformFamilySnapshot = fastFreeformModelId.value
  const freeformDeepSnapshot = freeformDeepReasoning.value
  error.value = ''
  freeformNoImageHint.value = ''

  const attachmentSnap = composerAttachments.value.map((a) => ({ url: a.url, name: a.name }))
  let contentForApi = text
  if (attachmentSnap.length) {
    contentForApi += `\n[参考图] ${attachmentSnap.map((a) => a.name).join('、')}`
  }

  /** 发送失败（含流式中途网络错误）时整轮回滚，避免列表里已有用户气泡且输入框仍回填导致重复发送 */
  const snapshotBeforeSend = [...messages.value]

  const sortBase = messages.value.length
  const userMsg = {
    role: 'user',
    content: contentForApi,
    attachments: attachmentSnap,
    sortOrder: sortBase,
    _key: ++msgUid,
  }
  composerAttachments.value = []

  const history = [...snapshotBeforeSend, userMsg]
  messages.value = history

  const aiMsg = {
    role: 'assistant',
    content: '',
    skillLabel: '自由对话',
    skillId: 'freeform',
    sortOrder: sortBase + 1,
    _key: ++msgUid,
  }
  messages.value = [...history, aiMsg]
  const aiIdx = messages.value.length - 1

  sending.value = true
  imageGenerationCancelled.value = false
  input.value = ''
  const controller = new AbortController()
  streamAbort = controller

  try {
    let payload = messagesToApiPayload(messages.value.slice(0, -1))
    if (
      auth.isAuthenticated && attachmentSnap.length > 0
    ) {
      const imageParts = await blobAttachmentsToImageParts(attachmentSnap, 4)
      if (imageParts.length > 0) {
        payload = attachVisionImagesToLastUser(payload, imageParts)
      }
    }
    const streamExtras = {
      skillId: 'freeform',
      signal: controller.signal,
    }
    if (auth.isAuthenticated) {
      streamExtras.tierMode = 'fast'
      streamExtras.fastFreeformModel = apiModelIdForFamily(fastFreeformFamilySnapshot, {
        deepReasoning: freeformDeepSnapshot,
      })
      if (freeformDeepSnapshot) streamExtras.deepReasoning = true
    }
    await streamChat(
      payload,
      auth.isAuthenticated ? conversationId.value : undefined,
      {
        onDelta: (delta) => {
          if (!controller.signal.aborted) messages.value[aiIdx].content += delta
        },
        onDone: async (cid) => {
          if (!controller.signal.aborted && auth.isAuthenticated && cid != null && !Number.isNaN(cid)) {
            conversationId.value = cid
            await loadSidebarConversations()
          }
        },
      },
      streamExtras,
    )

    if (auth.isAuthenticated) {
      await auth.refreshMe()
    }

    if (
      shouldShowFreeformNoImageHint({
        userText: contentForApi,
        assistantText: messages.value[aiIdx]?.content ?? '',
      })
    ) {
      freeformNoImageHint.value = FREEFORM_NO_IMAGE_HINT_TEXT
    }

    streamAbort = null
  } catch (e) {
    if (controller.signal.aborted || e?.name === 'AbortError') {
      error.value = ''
      return
    }
    messages.value = snapshotBeforeSend
    revokeComposerAttachments()
    composerAttachments.value = attachmentSnap
    input.value = text
    error.value = getAxiosErrorMessage(e)
  } finally {
    sending.value = false
    streamAbort = null
  }
}

function onKeydown(e) {
  if (!e.isComposing && e.keyCode !== 229 && e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    if (auth.isAuthenticated && auth.points < chatTurnPointsCost(freeformDeepReasoning.value)) return
    send()
  }
}

function toggleProfile(e) {
  e.stopPropagation()
  profileOpen.value = !profileOpen.value
}

function onConversationDeletedActive() {
  newChat()
}
</script>

<template>
  <div class="ds-shell">
    <div class="ds-main ds-main--chat-flow">
      <header class="ds-topbar">
        <div class="ds-topbar-center">
          <span
            class="ds-topbar-title ds-topbar-title--session"
            :title="topBarSessionTitleTooltip || undefined"
          >
            {{ topBarSessionTitle }}
          </span>
          <button
            type="button"
            class="ds-new-session-btn"
            aria-label="新建会话"
            title="新建会话"
            @click="newChat"
          >
            <WorkspaceIcon name="plus" /><span>新建会话</span>
          </button>
        </div>
        <div class="ds-topbar-trailing">
          <button v-if="auth.isAuthenticated" type="button" class="ds-history-btn"
            aria-label="打开对话记录侧栏" title="对话记录" @click="timeline?.open()">
            <WorkspaceIcon name="history" /><span>对话记录</span>
          </button>
          <SiteMailBell />
          <div ref="profileWrapRef" class="ds-profile-wrap">
            <button
              type="button"
              class="ds-profile-trigger"
              aria-haspopup="menu"
              :aria-expanded="profileOpen"
              aria-label="个人中心"
              @click="toggleProfile"
            >
              <span class="ds-profile-avatar"><template v-if="auth.isAuthenticated">{{ auth.username.slice(0, 1).toUpperCase() }}</template><WorkspaceIcon v-else name="user" /></span>
              <span class="ds-profile-text">个人中心</span>
            </button>
            <ChatProfileDrawer
              ref="profileDrawerRef"
              :open="profileOpen"
              :is-authenticated="auth.isAuthenticated"
              :username="auth.username"
              :is-admin="auth.isAdmin"
              @update:open="profileOpen = $event"
              @logout="logout"
              @open-conversation="openConversation"
            />
          </div>
        </div>
      </header>

      <div class="ds-chat-stage">
        <div class="ds-chat-stage-row">
          <div class="ds-chat-stage-main" :class="{ 'ds-chat-stage-main--idle': !chatActive }">
              <ChatEmptyState v-if="!chatActive" />
              <div v-else class="ds-chat-stage-fill">
                <div ref="listRef" class="ds-messages-scroll ds-messages-scroll--flow">
                  <div class="ds-messages-inner ds-messages-inner--flow">
                    <TransitionGroup name="flowmsg" tag="div" class="ds-flow-list">
                      <div
                        v-for="(m, i) in messages"
                        :key="m._key ?? i"
                        class="ds-flow-turn"
                        :data-role="m.role"
                        :data-turn-index="i"
                      >
                    <!-- 用户：右侧圆角气泡 + 参考缩略图 -->
                    <div v-if="m.role === 'user'" class="flow-user-row">
                      <article class="flow-user-bubble">
                        <div v-if="m.attachments?.length" class="flow-userimgs">
                          <a
                            v-for="(att, ai) in m.attachments"
                            :key="ai"
                            :href="att.url"
                            target="_blank"
                            rel="noopener noreferrer"
                            class="flow-userimg-wrap"
                          >
                            <img :src="att.url" alt="" class="flow-userimg" />
                          </a>
                        </div>
                        <p class="flow-user-text">{{ m.content }}</p>
                      </article>
                    </div>
                    <!-- 助手：文字卡片 + 可选生图卡片 -->
                    <div v-else class="flow-ai-col">
                      <span v-if="m.skillLabel" class="flow-ai-pill">{{ m.skillLabel }}</span>
                      <div v-if="m.content?.trim()" class="flow-ai-textcard">
                        <p class="flow-ai-text">{{ m.content }}</p>
                      </div>
                      <div
                        v-else-if="sending && i === messages.length - 1"
                        class="flow-ai-textcard flow-ai-textcard--pending"
                        role="status"
                        aria-live="polite"
                        aria-label="正在生成回复"
                      >
                        <div class="flow-ai-loading" aria-hidden="true">
                          <span class="flow-ai-loading-dot" />
                          <span class="flow-ai-loading-dot" />
                          <span class="flow-ai-loading-dot" />
                        </div>
                        <span class="flow-ai-loading-label">正在思考…</span>
                      </div>
                      <ChatGenImageCard
                        v-if="m.genCard"
                        v-model="m.genCard"
                        :conversation-id="conversationId"
                        :enable-favorite="auth.isAuthenticated"
                        @regenerate="openGenRegenerateModal(i)"
                        @inpaint="openConvInpaint(i)"
                        @toggle-collapse="m.genCard.collapsed = !m.genCard.collapsed"
                        @favorite-change="onImageFavoriteChange"
                      />
                    </div>
                      </div>
                    </TransitionGroup>
                  </div>
                </div>
              </div>
              <footer class="ds-composer">
                <div v-if="freeformNoImageHint" class="ds-hint ds-hint--info" role="status">
                  <span class="ds-hint-text">{{ freeformNoImageHint }}</span>
                  <button type="button" class="ds-hint-dismiss" @click="freeformNoImageHint = ''">
                    知道了
                  </button>
                </div>
                <p v-if="error" class="ds-err" role="alert">{{ error }}</p>
                <ChatComposerDock
                  ref="composer"
                  v-model="input"
                  v-model:attachments="composerAttachments"
                  v-model:fast-freeform-model-id="fastFreeformModelId"
                  v-model:freeform-deep-reasoning="freeformDeepReasoning"
                  :show-fast-freeform-model-picker="auth.isAuthenticated"
                  :insufficient-points-for-send="chatInsufficientPointsForSend"
                  :sending="sending"
                  :is-streaming="sending"
                  @send="send"
                  @stop="stopGeneration"
                  @keydown="onKeydown"
                />
              </footer>
              <section v-if="!chatActive" class="chat-starters" aria-label="建议提示词">
                <h2>试试这些提问</h2>
                <div class="chat-starter-grid">
                  <button v-for="starter in starters" :key="starter.title" type="button" :disabled="Boolean(input.trim())"
                    :title="input.trim() ? '清空草稿后可使用建议' : starter.prompt" @click="chooseStarter(starter.prompt)">
                    <WorkspaceIcon :name="starter.icon" />
                    <span>{{ starter.title }}</span>
                    <WorkspaceIcon name="arrow" />
                  </button>
                </div>
              </section>
          </div>
          <ChatSessionTimeline
            ref="timeline"
            v-if="auth.isAuthenticated"
            :conversations="sidebarList"
            :active-conversation-id="activeConversationId"
            :is-authenticated="auth.isAuthenticated"
            @new-chat="newChat"
            @open-conversation="openConversation"
            @conversations-mutated="loadSidebarConversations"
            @deleted-active="onConversationDeletedActive"
          />
        </div>
      </div>
    </div>
  </div>
  <Teleport to="body">
    <div
      v-if="regenModalOpen"
      class="gen-regen-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="gen-regen-title"
      @click.self="closeGenRegenerateModal"
    >
      <div class="gen-regen-panel" @click.stop>
        <h2 id="gen-regen-title" class="gen-regen-title">重新生成</h2>
        <label class="gen-regen-label" for="gen-regen-ta">提示词</label>
        <textarea
          id="gen-regen-ta"
          v-model="regenModalPrompt"
          class="gen-regen-textarea"
          rows="5"
          placeholder="描述画面内容、风格与构图等"
        />
        <div class="gen-regen-actions">
          <button type="button" class="gen-regen-btn gen-regen-btn--ghost" @click="closeGenRegenerateModal">
            取消
          </button>
          <button type="button" class="gen-regen-btn gen-regen-btn--primary" @click="confirmGenRegenerate">
            重新生成
          </button>
        </div>
      </div>
    </div>
  </Teleport>
  <ChatConversationInpaintOverlay
    v-model="inpaintOpen"
    :image-url="inpaintImageUrl"
    :initial-prompt="inpaintInitialPrompt"
    :submitting="inpaintSubmitting"
    @close="closeConvInpaint"
    @submit="onConvInpaintSubmit"
  />
</template>

<style scoped>
.ds-shell, .ds-main, .ds-chat-stage, .ds-chat-stage-row, .ds-chat-stage-main, .ds-chat-stage-fill {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
  min-height: 0;
}
.ds-shell { background: #fff; color: var(--text); }
.ds-topbar {
  position: relative;
  z-index: 20;
  display: flex;
  flex: none;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 58px;
  padding: 0 clamp(16px, 3vw, 38px);
  border-bottom: 1px solid var(--stroke);
  background: white;
}
.ds-topbar-center, .ds-topbar-trailing { display: flex; align-items: center; gap: 10px; }
.ds-topbar-center { min-width: 0; }
.ds-topbar-title { min-width: 0; max-width: 26ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 15px; font-weight: 650; }
.ds-new-session-btn, .ds-history-btn, .ds-profile-trigger { display: inline-flex; align-items: center; justify-content: center; flex: none; gap: 5px; min-height: 32px; border: 1px solid var(--stroke); border-radius: 6px; background: white; color: var(--text); font-size: 12px; cursor: pointer; }
.ds-new-session-btn, .ds-history-btn { padding: 4px 8px; }
.ds-new-session-btn svg, .ds-history-btn svg { width: 16px; height: 16px; }
.ds-new-session-btn:hover, .ds-history-btn:hover, .ds-profile-trigger:hover { background: var(--chat-btn-bg); }
.ds-profile-wrap { position: relative; }
.ds-profile-trigger { border-radius: 20px; padding: 3px 8px 3px 3px; }
.ds-profile-avatar { display: grid; place-items: center; width: 25px; height: 25px; border-radius: 50%; background: var(--accent); color: white; font-weight: 700; }
.ds-profile-avatar svg { width: 15px; height: 15px; }
.ds-chat-stage-row { position: relative; }
.ds-chat-stage-main {
  --chat-gutter: clamp(20px, 4.6vw, 76px);
  --chat-width: 984px;
}
.ds-chat-stage-main--idle {
  display: block;
  overflow: auto;
  padding: clamp(30px, 6.4vh, 74px) var(--chat-gutter) max(30px, env(safe-area-inset-bottom));
}
.ds-chat-stage-main--idle > * { max-width: var(--chat-width); margin-inline: auto; }
.ds-chat-stage-main--idle .ds-composer { margin-top: 22px; }
.ds-chat-stage-main:not(.ds-chat-stage-main--idle) .ds-composer { width: min(100%, calc(var(--chat-width) + 2 * var(--chat-gutter))); margin: 0 auto; padding: 8px var(--chat-gutter) max(18px, env(safe-area-inset-bottom)); }
.ds-composer { flex: none; }
.chat-starters { margin-top: 28px; }
.chat-starters h2 { margin: 0 0 12px; color: var(--text-muted); font-size: 13px; font-weight: 600; }
.chat-starter-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.chat-starter-grid button { display: flex; align-items: center; gap: 10px; min-height: 54px; padding: 10px 14px; border: 1px solid var(--stroke); border-radius: 7px; background: white; color: var(--text); text-align: left; font-size: 14px; cursor: pointer; }
.chat-starter-grid button:hover:enabled { border-color: #b5c4ef; background: #f6f8ff; }
.chat-starter-grid button:disabled { color: var(--text-muted); cursor: default; }
.chat-starter-grid svg { flex: none; width: 18px; color: var(--accent); }
.chat-starter-grid svg:last-child { margin-left: auto; width: 14px; color: var(--text-muted); }
.ds-messages-scroll { overflow-y: auto; min-height: 0; flex: 1; scrollbar-width: thin; }
.ds-messages-inner { max-width: calc(var(--chat-width) + 2 * var(--chat-gutter)); margin: auto; padding: 26px var(--chat-gutter) 18px; }
.ds-flow-list { display: flex; flex-direction: column; gap: 22px; }
.flow-user-row { display: flex; justify-content: flex-end; }
.flow-user-bubble { max-width: min(84%, 640px); padding: 12px 16px; background: var(--chat-user-bubble-bg); border-radius: 11px 11px 2px 11px; }
.flow-userimgs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 7px; }
.flow-userimg { display: block; border-radius: 5px; width: 68px; height: 68px; object-fit: cover; }
.flow-ai-col { max-width: 95%; }
.flow-ai-pill { display: block; margin-bottom: 7px; color: var(--accent); font-size: 12px; font-weight: 650; }
.flow-ai-text, .flow-user-text { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 15px; line-height: 1.75; }
.flow-ai-textcard--pending, .flow-ai-loading { display: flex; align-items: center; gap: 6px; }
.flow-ai-loading-dot { width: 5px; height: 5px; background: var(--accent); border-radius: 50%; animation: think .85s ease-in-out infinite alternate; }
.flow-ai-loading-dot:nth-child(2) { animation-delay: .15s; }
.flow-ai-loading-dot:nth-child(3) { animation-delay: .3s; }
.flow-ai-loading-label { margin-left: 6px; color: var(--text-muted); font-size: 13px; }
@keyframes think { to { opacity: .3; } }
.flowmsg-enter-active { transition: opacity .16s, transform .16s; }
.flowmsg-enter-from { opacity: 0; transform: translateY(5px); }
.ds-hint { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 8px 12px; margin-bottom: 8px; background: var(--accent-dim); border-radius: 6px; color: var(--text); font-size: 13px; }
.ds-hint-dismiss { flex: none; border: none; background: transparent; color: var(--accent); cursor: pointer; }
.ds-err { color: var(--danger); font-size: 14px; }
.gen-regen-backdrop { position: fixed; inset: 0; z-index: 24000; display: grid; place-items: center; padding: 20px; background: var(--chat-backdrop); }
.gen-regen-panel { width: min(100%, 440px); padding: 24px; border-radius: 12px; background: white; box-shadow: var(--chat-panel-shadow); }
.gen-regen-title { margin: 0 0 15px; font-size: 20px; }
.gen-regen-label { display: block; margin-bottom: 7px; font-size: 14px; }
.gen-regen-textarea { width: 100%; min-height: 100px; padding: 10px; border: 1px solid var(--chat-border-strong); border-radius: 6px; resize: vertical; }
.gen-regen-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 14px; }
.gen-regen-btn { padding: 7px 13px; border: 1px solid var(--stroke); border-radius: 6px; color: var(--text); background: white; cursor: pointer; }
.gen-regen-btn--primary { color: white; background: var(--accent); border-color: var(--accent); }

@media (max-width: 760px) {
  .ds-topbar { min-height: 44px; padding-inline: 15px; }
  .ds-topbar-center, .ds-topbar-trailing { gap: 6px; }
  .ds-profile-text, .ds-history-btn span { display: none; }
  .ds-profile-trigger { padding: 3px; }
  .ds-history-btn { width: 32px; }
  .ds-chat-stage-main { --chat-gutter: 16px; }
  .ds-chat-stage-main--idle { padding-top: 22px; }
  .ds-chat-stage-main--idle .ds-composer { margin-top: 14px; }
  .chat-starters { margin-top: 22px; }
}
@media (max-width: 600px) {
  .chat-starter-grid { grid-template-columns: 1fr; gap: 0; border-top: 1px solid var(--stroke); }
  .chat-starter-grid button { min-height: 45px; border: 0; border-bottom: 1px solid var(--stroke); border-radius: 0; padding: 8px 6px; }
}
@media (max-width: 380px) {
  .ds-new-session-btn { width: 32px; }
  .ds-new-session-btn span { display: none; }
}
</style>
