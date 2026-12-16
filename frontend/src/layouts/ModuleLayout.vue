<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { useKnowledgeImportStore } from '../stores/knowledgeImport'
import ChatProfileDrawer from '../components/chat/ChatProfileDrawer.vue'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import SiteMailBell from '../components/site-mail/SiteMailBell.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const kbImport = useKnowledgeImportStore()

const kbImportBannerVisible = computed(() => kbImport.busy || Boolean(kbImport.flashMessage?.trim()))

const ROUTE_TITLE_FALLBACK = {
  history: '历史会话',
  works: '我的作品',
  'studio-works': '作品库',
  knowledge: '知识库',
  'home-design': 'AI 全屋设计',
  prompts: '提示词',
  'skill-plaza': '技能广场',
  'admin-site-mail': '站内信',
}

const navOpen = ref(false)
const menuToggle = ref(null)
const closeMenuButton = ref(null)
const profileOpen = ref(false)

function openNavigation() {
  navOpen.value = true
  nextTick(() => closeMenuButton.value?.focus())
}

function closeNavigation() {
  navOpen.value = false
  nextTick(() => menuToggle.value?.focus())
}
const profileWrapRef = ref(null)

/** 已登录时轮询刷新 /api/me（积分等） */
const ME_POLL_MS = 25_000
let mePollTimer = null

const pointsFormatted = computed(() => {
  const n = Math.trunc(Number(auth.points) || 0)
  return new Intl.NumberFormat('zh-CN').format(Number.isFinite(n) ? n : 0)
})

function clearMePoll() {
  if (mePollTimer != null) {
    clearInterval(mePollTimer)
    mePollTimer = null
  }
}

function scheduleMePoll() {
  clearMePoll()
  if (!auth.isAuthenticated) return
  mePollTimer = window.setInterval(() => {
    void auth.refreshMe()
  }, ME_POLL_MS)
}

function refreshMeIfAuthed() {
  if (auth.isAuthenticated) void auth.refreshMe()
}

const showModuleTopbar = computed(
  () => route.name !== 'chat' && route.name !== 'image-gen' && route.name !== 'home-design',
)

const moduleTopTitle = computed(() => {
  const hit = sections.value.flatMap((section) => section.links).find((it) => isActive(it.to))
  if (hit) return hit.label
  const name = route.name != null ? String(route.name) : ''
  if (name && ROUTE_TITLE_FALLBACK[name]) return ROUTE_TITLE_FALLBACK[name]
  return '功能模块'
})

let mobileLayout
function syncNavigationLayout() {
  if (!mobileLayout.matches) navOpen.value = false
}

onMounted(() => {
  mobileLayout = window.matchMedia('(max-width: 760px)')
  mobileLayout.addEventListener('change', syncNavigationLayout)
  refreshMeIfAuthed()
  scheduleMePoll()
  document.addEventListener('click', onDocClick)
  document.addEventListener('keydown', onDocKeydown)
  window.addEventListener('focus', refreshMeIfAuthed)
  document.addEventListener('visibilitychange', onVisibilityRefresh)
})

onUnmounted(() => {
  mobileLayout?.removeEventListener('change', syncNavigationLayout)
  clearMePoll()
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onDocKeydown)
  window.removeEventListener('focus', refreshMeIfAuthed)
  document.removeEventListener('visibilitychange', onVisibilityRefresh)
})

function onVisibilityRefresh() {
  if (document.visibilityState === 'visible') refreshMeIfAuthed()
}

const sections = computed(() => {
  const creation = [
    { to: '/chat', label: '多模态对话', icon: 'chat' },
    { to: '/image-gen', label: '图片创作', icon: 'image' },
    { to: '/video-gen', label: '视频创作', icon: 'video' },
  ]
  const groups = [{ label: '创作工具', links: creation }]
  if (auth.isAuthenticated) {
    creation.push({ to: '/home-design', label: 'AI 全屋设计', icon: 'house' })
    groups.push({ label: '资源', links: [
      { to: '/studio-works', label: '作品库', icon: 'gallery' },
      { to: '/knowledge', label: '知识库', icon: 'book' },
      { to: '/prompts', label: '提示词', icon: 'prompt' },
      { to: '/skill-plaza', label: '技能广场', icon: 'skills' },
    ] })
  }
  if (auth.isAdmin) {
    groups.push({ label: '管理', links: [
      { to: '/admin/users', label: '用户管理', icon: 'user' },
      { to: '/admin/site-mail', label: '站内信', icon: 'mail' },
    ] })
  }
  return groups
})

function isActive(to) {
  return route.path === to || route.path.startsWith(`${to}/`)
}

function toggleProfile(e) {
  e.stopPropagation()
  profileOpen.value = !profileOpen.value
}

function openConversation(id) {
  router.push({ path: '/chat', query: { conversation: String(id) } })
}

async function logout() {
  profileOpen.value = false
  await auth.logout()
  void router.push('/login')
}

function onDocClick(e) {
  if (!(e.target instanceof Node)) return
  if (
    e.target.closest?.('.pp-shell') ||
    e.target.closest?.('.pp-modal-shell') ||
    e.target.closest?.('.sb-modal-backdrop') ||
    e.target.closest?.('.srl-modal-backdrop') ||
    e.target.closest?.('.sb-ctx-menu') ||
    e.target.closest?.('.srl-ctx') ||
    e.target.closest?.('.delconv-shell') ||
    e.target.closest?.('.prm-modal-backdrop') ||
    e.target.closest?.('.prm-del-shell') ||
    e.target.closest?.('.spl-modal-backdrop') ||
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

function onDocKeydown(e) {
  if (e.key !== 'Escape') return
  if (navOpen.value) closeNavigation()
  profileOpen.value = false
}

watch(
  () => route.name,
  (n) => {
    if (n === 'chat') profileOpen.value = false
  },
)

watch(
  () => route.fullPath,
  () => {
    navOpen.value = false
    refreshMeIfAuthed()
  },
)

watch(
  () => auth.isAuthenticated,
  (ok) => {
    if (ok) {
      void auth.refreshMe()
      scheduleMePoll()
    } else {
      clearMePoll()
    }
  },
)
</script>

<template>
  <div class="mod-shell">
    <button v-if="navOpen" class="mod-nav-backdrop" aria-label="关闭导航" tabindex="-1" @click="closeNavigation" />
    <aside id="workspace-navigation" class="mod-rail" :class="{ 'mod-rail--open': navOpen }" aria-label="主导航">
      <div class="mod-brand">
        <RouterLink to="/chat" class="mod-brand-link" @click="navOpen = false">
          <img src="/favicon.svg" alt="" width="34" height="34" />
          <span>UIGPT</span>
        </RouterLink>
        <button ref="closeMenuButton" class="mod-close-nav" type="button" aria-label="关闭导航" @click="closeNavigation">
          <WorkspaceIcon name="close" />
        </button>
      </div>
      <nav class="mod-nav">
        <section v-for="section in sections" :key="section.label">
          <h2>{{ section.label }}</h2>
          <RouterLink
            v-for="item in section.links" :key="item.to" :to="item.to" class="mod-nav-item"
            :class="{ 'mod-nav-item--active': isActive(item.to) }" @click="navOpen = false"
          >
            <WorkspaceIcon :name="item.icon" /><span>{{ item.label }}</span>
          </RouterLink>
        </section>
      </nav>
      <div class="mod-rail-foot">
        <div v-if="auth.isAuthenticated" class="mod-balance">
          <span>可用积分</span><strong>{{ pointsFormatted }}</strong>
        </div>
        <RouterLink v-else to="/login" class="mod-login-link">
          <WorkspaceIcon name="user" /><span>登录账号</span><WorkspaceIcon name="arrow" />
        </RouterLink>
      </div>
    </aside>
    <main class="mod-main" :inert="navOpen || undefined">
      <div class="mod-mobile-bar">
        <button ref="menuToggle" class="mod-menu-toggle" type="button" aria-controls="workspace-navigation"
          :aria-expanded="navOpen" aria-label="打开导航" @click="openNavigation"><WorkspaceIcon name="menu" /></button>
        <RouterLink to="/chat" class="mod-brand-link"><img src="/favicon.svg" alt="" width="26" height="26" /><span>UIGPT</span></RouterLink>
      </div>
      <header v-if="showModuleTopbar" class="mod-topbar">
        <span class="mod-topbar-title">{{ moduleTopTitle }}</span>
        <div class="mod-topbar-trailing">
          <SiteMailBell />
          <div ref="profileWrapRef" class="mod-profile-wrap">
            <button
              type="button"
              class="mod-profile-trigger"
              aria-haspopup="menu"
              :aria-expanded="profileOpen"
              aria-label="个人中心"
              @click="toggleProfile"
            >
              <span class="mod-profile-avatar">{{ auth.isAuthenticated ? auth.username.slice(0, 1).toUpperCase() : '?' }}</span>
              <span class="mod-profile-text">个人中心</span>
            </button>
            <ChatProfileDrawer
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
      <div class="mod-main-body">
        <div
          v-if="kbImportBannerVisible"
          class="mod-kb-import-banner"
          role="status"
          :aria-busy="kbImport.busy"
        >
          {{ kbImport.flashMessage }}
        </div>
        <RouterView />
      </div>
    </main>
  </div>
</template>

<style scoped>
.mod-shell {
  display: flex;
  width: 100%;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  background: var(--bg-panel);
}
.mod-rail {
  width: 208px;
  display: flex;
  flex-direction: column;
  flex: none;
  border-right: 1px solid var(--stroke);
  background: var(--chat-sidebar-bg);
}
.mod-brand { min-height: 78px; padding: 0 24px; display: flex; align-items: center; justify-content: space-between; }
.mod-brand-link { display: inline-flex; align-items: center; gap: 9px; text-decoration: none; color: var(--text); }
.mod-brand-link span { font-size: 25px; font-weight: 750; letter-spacing: -.075em; }
.mod-nav { min-height: 0; flex: 1; overflow: auto; padding: 4px 14px 16px; }
.mod-nav section { margin: 18px 0 26px; }
.mod-nav h2 { padding: 0 12px; margin: 0 0 8px; font-size: 12px; font-weight: 600; color: var(--text-muted); }
.mod-nav-item, .mod-login-link {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 43px;
  margin: 2px 0;
  padding: 8px 12px;
  border-radius: 7px;
  color: #3f4550;
  font-size: 14px;
  text-decoration: none;
  transition: color .15s, background .15s;
}
.mod-nav-item:hover, .mod-login-link:hover { background: var(--chat-btn-bg-hover); }
.mod-nav-item--active, .mod-nav-item--active:hover { background: #e4eaff; color: var(--accent); font-weight: 700; }
.mod-rail-foot { border-top: 1px solid var(--stroke); margin: 0 15px; padding: 12px 0 max(12px, env(safe-area-inset-bottom)); }
.mod-login-link svg:last-child { margin-left: auto; width: 16px; }
.mod-balance { display: flex; justify-content: space-between; align-items: baseline; padding: 8px; font-size: 13px; color: var(--text-muted); }
.mod-balance strong { color: var(--text); font-size: 17px; font-variant-numeric: tabular-nums; }
.mod-main, .mod-main-body { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; }
.mod-main { overflow: hidden; }
.mod-main-body { overflow: auto; }
.mod-topbar {
  min-height: 58px;
  position: relative;
  z-index: 20;
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 0 clamp(16px, 3vw, 38px);
  background: var(--bg-panel);
  border-bottom: 1px solid var(--stroke);
}
.mod-topbar-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 15px; font-weight: 650; }
.mod-topbar-trailing, .mod-profile-trigger { display: flex; align-items: center; gap: 8px; }
.mod-profile-wrap { position: relative; }
.mod-profile-trigger { padding: 4px 9px 4px 4px; border: 1px solid var(--stroke); border-radius: 20px; background: white; color: var(--text); font-size: 12px; cursor: pointer; }
.mod-profile-trigger:hover { background: var(--chat-btn-bg); }
.mod-profile-avatar { display: grid; place-items: center; width: 25px; height: 25px; border-radius: 50%; background: var(--accent); color: white; font-weight: 650; }
.mod-kb-import-banner { flex: none; padding: 9px 16px; font-size: 13px; color: var(--accent); background: var(--accent-dim); }
.mod-mobile-bar, .mod-nav-backdrop, .mod-close-nav { display: none; }

@media (max-width: 1000px) and (min-width: 761px) {
  .mod-rail { width: 166px; }
  .mod-brand { padding: 0 16px; }
  .mod-nav { padding-inline: 8px; }
}

@media (max-width: 760px) {
  .mod-rail { display: none; }
  .mod-rail--open {
    position: fixed;
    z-index: 1100;
    inset: 0 auto 0 0;
    width: min(276px, 86vw);
    display: flex;
    box-shadow: var(--chat-drawer-shadow);
  }
  .mod-nav-backdrop { display: block; position: fixed; z-index: 1099; inset: 0; width: 100%; height: 100%; border: 0; background: var(--chat-backdrop); }
  .mod-mobile-bar {
    display: flex;
    align-items: center;
    min-height: calc(46px + env(safe-area-inset-top, 0px));
    flex: none;
    gap: 7px;
    padding: env(safe-area-inset-top, 0px) 12px 0;
    border-bottom: 1px solid var(--stroke);
  }
  .mod-mobile-bar .mod-brand-link { gap: 7px; }
  .mod-mobile-bar .mod-brand-link span { font-size: 20px; }
  .mod-close-nav, .mod-menu-toggle { display: grid; place-items: center; width: 36px; height: 36px; border: 0; border-radius: 6px; background: transparent; color: var(--text); cursor: pointer; }
  .mod-close-nav:hover, .mod-menu-toggle:hover { background: var(--chat-btn-bg-hover); }
  .mod-topbar { min-height: 44px; padding: 0 16px; }
  .mod-profile-text { display: none; }
  .mod-profile-trigger { padding: 3px; }
}
</style>
