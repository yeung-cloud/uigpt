<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  addHomeFloor,
  applyHomeLayout,
  cancelHomeGeneration,
  createHomeRoom,
  createHomeProject,
  deleteHomeFloor,
  downloadHomeProjectZipUrl,
  getHomeGenerationJob,
  getLatestActiveHomeGenerationJob,
  getHomeProject,
  listHomeGenerationItems,
  listHomeProjects,
  patchHomeFloor,
  patchHomeProject,
  patchHomeRoom,
  proposeHomeLayout,
  selectHomeGenerationItem,
  strictEditHomeGenerationItem,
  submitHomeGeneration,
} from '../api/homeDesign'
import { getAxiosErrorMessage } from '../utils/httpError'
import { cellsToRoomPolygons } from '../utils/homeDesignCells'
import HomeFloorPlanCanvas from '../components/home-design/HomeFloorPlanCanvas.vue'
import HomeDesignInspector from '../components/home-design/HomeDesignInspector.vue'
import HomeGenerationResults from '../components/home-design/HomeGenerationResults.vue'

const EMPTY_LAYOUT = () => ({
  gridSize: 0.5,
  origin: { x: 0, y: 0 },
  cells: [],
  walls: [],
  doors: [],
  windows: [],
  stairs: [],
  furniture: [],
})

const loading = ref(false)
const error = ref('')
const toast = ref('')
/** @type {import('vue').Ref<'list' | 'workspace'>} */
const viewMode = ref('list')

/** @type {import('vue').Ref<Array<{ id: number, name: string }>>} */
const projects = ref([])
/** @type {import('vue').Ref<object|null>} */
const project = ref(null)
const activeFloorId = ref(null)
const tool = ref('select') // paint | door | erase | select | pan
const activeRoomId = ref(null)
const cellSelection = ref(null)
const saveState = ref('idle')
const layoutLocal = ref(EMPTY_LAYOUT())
const dirtyRoomIds = ref(new Set())

const proposal = ref(null)
const proposing = ref(false)
const applying = ref(false)

/** @type {import('vue').Ref<object|null>} */
const generationJob = ref(null)
/** @type {import('vue').Ref<object[]>} */
const historyItems = ref([])
const selectedItemId = ref(null)
const strictEditing = ref(false)

const createOpen = ref(false)
const createName = ref('')
const createSaving = ref(false)

const POLL_MS = 1500

let saveTimer = null
let pollTimer = null
let suppressLayoutWatch = false

const floors = computed(() => project.value?.floors || [])
const activeFloor = computed(
  () => floors.value.find((f) => f.id === activeFloorId.value) || floors.value[0] || null,
)
const floorRooms = computed(() => {
  if (!project.value || !activeFloor.value) return []
  return (project.value.rooms || []).filter((r) => r.floorId === activeFloor.value.id)
})

function showToast(msg) {
  toast.value = msg
  setTimeout(() => {
    if (toast.value === msg) toast.value = ''
  }, 2800)
}

async function refreshProjectList() {
  const { data } = await listHomeProjects()
  projects.value = Array.isArray(data) ? data : []
}

async function loadProject(id) {
  loading.value = true
  error.value = ''
  try {
    const { data } = await getHomeProject(id)
    applyProjectPayload(data)
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '加载项目失败')
  } finally {
    loading.value = false
  }
}

function backToList() {
  stopPolling()
  project.value = null
  generationJob.value = null
  historyItems.value = []
  proposal.value = null
  selectedItemId.value = null
  viewMode.value = 'list'
  void refreshProjectList()
}

function formatUpdatedAt(value) {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function applyProjectPayload(data) {
  suppressLayoutWatch = true
  project.value = data
  viewMode.value = 'workspace'
  const floor = data.floors?.[0]
  activeFloorId.value = floor?.id ?? null
  layoutLocal.value = normalizeLayout(floor?.layout)
  proposal.value = null
  generationJob.value = null
  stopPolling()
  void refreshHistory(data.id)
  void restoreActiveGeneration(data.id)
  queueMicrotask(() => {
    suppressLayoutWatch = false
  })
}

async function refreshHistory(projectId) {
  const id = projectId ?? project.value?.id
  if (!id) return
  try {
    const { data } = await listHomeGenerationItems(id)
    historyItems.value = Array.isArray(data) ? data : []
  } catch {
    /* ignore */
  }
}

async function restoreActiveGeneration(projectId) {
  try {
    const { data } = await getLatestActiveHomeGenerationJob(projectId)
    if (!data?.id || project.value?.id !== projectId) return
    generationJob.value = data
    startPolling(data.id)
  } catch {
    /* 没有运行中的任务时后端返回 204；不影响画布加载。 */
  }
}

function normalizeLayout(raw) {
  const base = EMPTY_LAYOUT()
  if (!raw || typeof raw !== 'object') return base
  return {
    gridSize: Number(raw.gridSize) || 0.5,
    origin:
      raw.origin && typeof raw.origin === 'object'
        ? { x: Number(raw.origin.x) || 0, y: Number(raw.origin.y) || 0 }
        : { x: 0, y: 0 },
    cells: Array.isArray(raw.cells) ? raw.cells.map((c) => ({ ...c })) : [],
    walls: Array.isArray(raw.walls) ? raw.walls.map((w) => ({ ...w })) : [],
    doors: Array.isArray(raw.doors) ? raw.doors.map((d) => ({ ...d })) : [],
    windows: Array.isArray(raw.windows) ? raw.windows.map((w) => ({ ...w })) : [],
    stairs: Array.isArray(raw.stairs) ? raw.stairs.map((s) => ({ ...s })) : [],
    furniture: Array.isArray(raw.furniture) ? raw.furniture.map((f) => ({ ...f })) : [],
  }
}

function markDirtyRoomIdsFromCells(oldCells, newCells) {
  const ids = new Set()
  for (const c of oldCells || []) ids.add(c.roomId)
  for (const c of newCells || []) ids.add(c.roomId)
  for (const id of ids) dirtyRoomIds.value.add(id)
}

async function syncRoomPolygons() {
  if (!project.value || dirtyRoomIds.value.size === 0) return
  const polygons = cellsToRoomPolygons(
    layoutLocal.value.cells,
    layoutLocal.value.gridSize,
  )
  const ids = [...dirtyRoomIds.value]
  for (const roomId of ids) {
    const polygon = polygons.get(roomId) || { points: [] }
    try {
      const { data } = await patchHomeRoom(project.value.id, roomId, { polygon })
      project.value = data
      dirtyRoomIds.value.delete(roomId)
    } catch (e) {
      saveState.value = 'error'
      error.value = getAxiosErrorMessage(e, '同步房间轮廓失败')
      return
    }
  }
}

function scheduleFloorSave() {
  if (!project.value || !activeFloor.value || suppressLayoutWatch) return
  saveState.value = 'saving'
  clearTimeout(saveTimer)
  saveTimer = setTimeout(() => {
    void persistFloorLayout()
  }, 500)
}

async function persistFloorLayout() {
  if (!project.value || !activeFloor.value) return
  try {
    const { data } = await patchHomeFloor(project.value.id, activeFloor.value.id, {
      layout: layoutLocal.value,
    })
    suppressLayoutWatch = true
    project.value = data
    const floor = data.floors?.find((f) => f.id === activeFloorId.value)
    if (floor) layoutLocal.value = normalizeLayout(floor.layout)
    saveState.value = 'saved'
    await syncRoomPolygons()
    queueMicrotask(() => {
      suppressLayoutWatch = false
    })
  } catch (e) {
    saveState.value = 'error'
    error.value = getAxiosErrorMessage(e, '自动保存失败')
  }
}

watch(layoutLocal, () => scheduleFloorSave(), { deep: true })

watch(activeFloorId, (id) => {
  if (!project.value || !id) return
  const floor = project.value.floors?.find((f) => f.id === id)
  if (!floor) return
  suppressLayoutWatch = true
  layoutLocal.value = normalizeLayout(floor.layout)
  activeRoomId.value = null
  cellSelection.value = null
  queueMicrotask(() => {
    suppressLayoutWatch = false
  })
})

function onLayoutUpdate(next) {
  markDirtyRoomIdsFromCells(layoutLocal.value.cells, next.cells)
  layoutLocal.value = next
}

function onSelectCells(payload) {
  cellSelection.value = payload
}

function onRequestPaintRoom() {
  showToast('请先在右栏选择要涂色的房间')
}

function onActiveRoomChange(id) {
  activeRoomId.value = id
}

async function onProjectFields(fields) {
  if (!project.value) return
  try {
    const { data } = await patchHomeProject(project.value.id, {
      houseInfo: fields.houseInfo,
      globalConfig: fields.globalConfig,
    })
    project.value = data
    saveState.value = 'saved'
  } catch (e) {
    saveState.value = 'error'
    error.value = getAxiosErrorMessage(e, '保存项目信息失败')
  }
}

async function onRoomUpdate(payload) {
  if (!project.value) return
  try {
    const { data } = await patchHomeRoom(project.value.id, payload.id, {
      name: payload.name,
      roomType: payload.roomType,
      specialRequirements: payload.specialRequirements,
      config: payload.config,
    })
    project.value = data
    saveState.value = 'saved'
  } catch (e) {
    saveState.value = 'error'
    error.value = getAxiosErrorMessage(e, '保存房间失败')
  }
}

async function onPropose() {
  if (!project.value) return
  proposing.value = true
  error.value = ''
  try {
    const { data } = await proposeHomeLayout(project.value.id)
    proposal.value = data
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '获取 AI 提案失败')
  } finally {
    proposing.value = false
  }
}

async function onApplyProposal() {
  if (!project.value || !proposal.value?.layoutPatch) return
  applying.value = true
  error.value = ''
  try {
    const { data } = await applyHomeLayout(project.value.id, proposal.value.layoutPatch)
    applyProjectPayload(data)
    proposal.value = null
    showToast('已应用 AI 布局')
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '应用提案失败')
  } finally {
    applying.value = false
  }
}

async function onSubmitGeneration() {
  if (!project.value) return
  error.value = ''
  try {
    const paintedRoomIds = new Set(
      layoutLocal.value.cells.map((cell) => Number(cell.roomId)).filter(Number.isFinite),
    )
    const roomIds = floorRooms.value.filter((room) => paintedRoomIds.has(room.id)).map((room) => room.id)
    if (roomIds.length === 0) {
      error.value = '请先在画布上涂出至少一个房间轮廓再生成'
      return
    }
    const { data } = await submitHomeGeneration(project.value.id, {
      roomIds,
      includeBirdsEye: true,
      birdsEyeView: 'top',
      imageSize: '1K',
      aspectRatio: '16:9',
    })
    generationJob.value = data
    startPolling(data.id)
    await refreshHistory()
    showToast('已提交生成任务')
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '提交生成失败')
  }
}

function startPolling(jobId) {
  stopPolling()
  const tick = async () => {
    if (!project.value) return
    try {
      const { data } = await getHomeGenerationJob(project.value.id, jobId)
      generationJob.value = data
      await refreshHistory()
      const done =
        data.status === 'COMPLETED' ||
        data.status === 'SUCCEEDED' ||
        data.status === 'FAILED' ||
        data.status === 'CANCELLED'
      if (done) stopPolling()
    } catch {
      /* keep polling briefly */
    }
  }
  void tick()
  pollTimer = setInterval(tick, POLL_MS)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

async function onCancelJob() {
  if (!project.value || !generationJob.value) return
  try {
    const { data } = await cancelHomeGeneration(project.value.id, generationJob.value.id)
    generationJob.value = data
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '取消失败')
  }
}

async function onSelectItem(itemId) {
  if (!project.value) return
  try {
    const { data } = await selectHomeGenerationItem(project.value.id, itemId)
    generationJob.value = data
    selectedItemId.value = itemId
    const { data: detail } = await getHomeProject(project.value.id)
    project.value = detail
    await refreshHistory()
    showToast('已设为当前版本')
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '设置当前版本失败')
  }
}

function onPickHistoryItem(itemId) {
  selectedItemId.value = itemId
}

async function onStrictEdit({ itemId, prompt }) {
  if (!project.value || !itemId || !prompt) return
  strictEditing.value = true
  error.value = ''
  try {
    const { data } = await strictEditHomeGenerationItem(project.value.id, itemId, {
      prompt,
      imageSize: '2K',
      aspectRatio: '16:9',
    })
    await refreshHistory()
    selectedItemId.value = data.id
    showToast('已仅替换选中的图片；其余图片保持不变，可确认后设为当前采用')
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '严格保真编辑失败')
  } finally {
    strictEditing.value = false
  }
}

function onDownloadZip() {
  if (!project.value) return
  window.open(downloadHomeProjectZipUrl(project.value.id), '_blank')
}

function onDownloadItem(item) {
  if (!item?.imageUrl) return
  window.open(item.imageUrl, '_blank')
}

async function onCreateProject() {
  const name = createName.value.trim()
  if (!name) return
  createSaving.value = true
  error.value = ''
  try {
    const { data } = await createHomeProject({ name })
    createOpen.value = false
    createName.value = ''
    await refreshProjectList()
    applyProjectPayload(data)
    showToast('项目已创建')
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '创建失败')
  } finally {
    createSaving.value = false
  }
}

async function onAddFloor() {
  if (!project.value) return
  try {
    const n = floors.value.length + 1
    const { data } = await addHomeFloor(project.value.id, { name: `${n}F` })
    project.value = data
    const last = data.floors?.[data.floors.length - 1]
    if (last) activeFloorId.value = last.id
    showToast('已添加楼层')
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '添加楼层失败')
  }
}

async function onDeleteFloor(floor) {
  if (!project.value || floors.value.length <= 1) return
  const label = floor.name || `F${floor.sortOrder}`
  if (!window.confirm(`确定删除楼层「${label}」？该层全部房间与户型数据将一并删除。`)) return
  const wasActive = activeFloorId.value === floor.id
  clearTimeout(saveTimer)
  saveTimer = null
  suppressLayoutWatch = true
  try {
    const { data } = await deleteHomeFloor(project.value.id, floor.id)
    project.value = data
    if (wasActive) {
      const next = [...(data.floors || [])].sort((a, b) => a.sortOrder - b.sortOrder)[0]
      activeFloorId.value = next?.id ?? null
      const floorLayout = next?.layout
      layoutLocal.value = normalizeLayout(floorLayout)
    }
    activeRoomId.value = null
    cellSelection.value = null
    dirtyRoomIds.value.clear()
    showToast('楼层已删除')
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '删除楼层失败')
  } finally {
    queueMicrotask(() => {
      suppressLayoutWatch = false
    })
  }
}

async function onCreateRoom() {
  if (!project.value || !activeFloor.value) return
  const existingIds = new Set(floorRooms.value.map((r) => r.id))
  const n = floorRooms.value.length + 1
  try {
    const { data } = await createHomeRoom(project.value.id, activeFloor.value.id, {
      name: `房间 ${n}`,
    })
    project.value = data
    const created = (data.rooms || []).find(
      (r) => r.floorId === activeFloor.value.id && !existingIds.has(r.id),
    )
    activeRoomId.value = created?.id ?? null
    showToast('房间已创建')
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '创建房间失败')
  }
}

onMounted(async () => {
  loading.value = true
  try {
    await refreshProjectList()
  } catch (e) {
    error.value = getAxiosErrorMessage(e, '加载失败')
  } finally {
    loading.value = false
  }
})

onUnmounted(() => {
  clearTimeout(saveTimer)
  stopPolling()
})
</script>

<template>
  <div class="hd-page">
    <header class="hd-top">
      <div class="hd-brand">
        <p class="hd-eyebrow">uigpt</p>
        <h1>AI 全屋设计</h1>
        <p class="hd-sub">绘制户型 · AI 布局提案 · 按房间生成效果图</p>
      </div>
      <div class="hd-top-actions">
        <button
          v-if="project"
          type="button"
          class="hd-btn ghost"
          @click="backToList"
        >
          ← 项目列表
        </button>
        <select
          v-if="project && projects.length"
          class="hd-select"
          :value="project?.id ?? ''"
          @change="loadProject(Number($event.target.value))"
        >
          <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.name }}</option>
        </select>
        <button type="button" class="hd-btn" @click="createOpen = true">新建项目</button>
      </div>
    </header>

    <p v-if="error" class="hd-banner err">{{ error }}</p>
    <p v-if="toast" class="hd-banner ok">{{ toast }}</p>
    <p v-if="loading && !project" class="hd-muted">加载中…</p>

    <div v-if="!project && !loading && !projects.length" class="hd-empty">
      <p>还没有全屋项目。创建一个开始绘制户型。</p>
      <button type="button" class="hd-btn primary" @click="createOpen = true">新建项目</button>
    </div>

    <div v-else-if="!project && !loading && projects.length" class="hd-list">
      <ul class="hd-project-list">
        <li v-for="p in projects" :key="p.id" class="hd-project-row">
          <div class="hd-project-meta">
            <p class="hd-project-name">{{ p.name }}</p>
            <p class="hd-project-updated">更新于 {{ formatUpdatedAt(p.updatedAt) }}</p>
          </div>
          <button type="button" class="hd-btn primary" @click="loadProject(p.id)">打开</button>
        </li>
      </ul>
    </div>

    <div v-else-if="project" class="hd-workspace">
      <div class="hd-main">
        <div class="hd-toolbar">
          <div class="hd-tools">
            <button
              type="button"
              class="hd-tool"
              :class="{ active: tool === 'paint' }"
              @click="tool = 'paint'"
            >
              涂房间
            </button>
            <button
              type="button"
              class="hd-tool"
              :class="{ active: tool === 'door' }"
              @click="tool = 'door'"
            >
              涂大门
            </button>
            <button
              type="button"
              class="hd-tool"
              :class="{ active: tool === 'erase' }"
              @click="tool = 'erase'"
            >
              橡皮擦
            </button>
            <button
              type="button"
              class="hd-tool"
              :class="{ active: tool === 'select' }"
              @click="tool = 'select'"
            >
              选择
            </button>
            <button
              type="button"
              class="hd-tool"
              :class="{ active: tool === 'pan' }"
              @click="tool = 'pan'"
            >
              平移
            </button>
          </div>
          <div class="hd-floors">
            <div v-for="f in floors" :key="f.id" class="hd-floor-tab">
              <button
                type="button"
                class="hd-tool"
                :class="{ active: activeFloorId === f.id }"
                @click="activeFloorId = f.id"
              >
                {{ f.name || `F${f.sortOrder}` }}
              </button>
              <button
                type="button"
                class="hd-floor-del"
                :disabled="floors.length <= 1"
                :title="floors.length <= 1 ? '至少保留一层' : '删除楼层'"
                @click.stop="onDeleteFloor(f)"
              >
                ×
              </button>
            </div>
            <button type="button" class="hd-tool" @click="onAddFloor">+ 楼层</button>
          </div>
          <p class="hd-hint">滚轮缩放 · 空格/中键平移 · 框选后 Delete 或右键删除</p>
        </div>

        <HomeFloorPlanCanvas
          :layout="layoutLocal"
          :rooms="floorRooms"
          :tool="tool"
          :active-room-id="activeRoomId"
          @update:layout="onLayoutUpdate"
          @select-cells="onSelectCells"
          @request-paint-room="onRequestPaintRoom"
        />

        <HomeGenerationResults
          :job="generationJob"
          :history-items="historyItems"
          :rooms="project.rooms || []"
          :selected-item-id="selectedItemId"
          :editing="strictEditing"
          @cancel="onCancelJob"
          @select-current="onSelectItem"
          @select-item="onPickHistoryItem"
          @strict-edit="onStrictEdit"
          @download="onDownloadZip"
          @download-item="onDownloadItem"
        />
      </div>

      <HomeDesignInspector
        :project="project"
        :floor="activeFloor"
        :rooms="floorRooms"
        :active-room-id="activeRoomId"
        :cell-selection="cellSelection"
        :proposal="proposal"
        :proposing="proposing"
        :applying="applying"
        :save-state="saveState"
        @update:project-fields="onProjectFields"
        @update:room="onRoomUpdate"
        @update:active-room-id="onActiveRoomChange"
        @create-room="onCreateRoom"
        @propose-layout="onPropose"
        @apply-layout="onApplyProposal"
        @dismiss-proposal="proposal = null"
        @submit-generation="onSubmitGeneration"
      />
    </div>

    <div v-if="createOpen" class="hd-modal" @click.self="createOpen = false">
      <div class="hd-dialog" role="dialog" aria-modal="true">
        <h3>新建全屋项目</h3>
        <label>
          项目名称
          <input v-model="createName" type="text" maxlength="128" placeholder="例如：南山三居" />
        </label>
        <div class="hd-dialog-actions">
          <button type="button" class="hd-btn ghost" @click="createOpen = false">取消</button>
          <button
            type="button"
            class="hd-btn primary"
            :disabled="createSaving || !createName.trim()"
            @click="onCreateProject"
          >
            {{ createSaving ? '创建中…' : '创建' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.hd-page {
  --hd-accent: #6d5dfc;
  --hd-accent-hover: #a99dff;
  --hd-border: #2a2d36;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px 18px 20px;
  color: #e8ecf5;
  background:
    radial-gradient(900px 420px at 10% -10%, #2a2548 0%, transparent 55%),
    linear-gradient(165deg, #12141a 0%, #0e1015 48%, #14161f 100%);
  overflow: auto;
  font-family: 'Segoe UI', 'PingFang SC', 'Noto Sans SC', sans-serif;
}

.hd-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  gap: 16px;
  flex-wrap: wrap;
}

.hd-eyebrow {
  margin: 0;
  font-size: 12px;
  letter-spacing: 0.18em;
  text-transform: uppercase;
  color: var(--hd-accent-hover);
}

.hd-brand h1 {
  margin: 4px 0;
  font-size: clamp(1.6rem, 2.4vw, 2.1rem);
  font-weight: 700;
  letter-spacing: -0.02em;
}

.hd-sub {
  margin: 0;
  color: #8b93a7;
  font-size: 13px;
}

.hd-top-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.hd-select,
.hd-page input[type='text'] {
  border-radius: 8px;
  border: 1px solid var(--hd-border);
  background: #12141a;
  color: #e8ecf5;
  padding: 8px 10px;
  font-size: 13px;
}

.hd-workspace {
  flex: 0 0 auto;
  min-height: auto;
  display: flex;
  gap: 14px;
  align-items: flex-start;
}

.hd-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.hd-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.hd-tools,
.hd-floors {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.hd-floor-tab {
  display: inline-flex;
  align-items: stretch;
}

.hd-floor-del {
  margin-left: -1px;
  border-radius: 0 8px 8px 0;
  border: 1px solid var(--hd-border);
  border-left: none;
  background: #1a1c24;
  color: #8b93a7;
  font-size: 14px;
  line-height: 1;
  padding: 0 7px;
  cursor: pointer;
}

.hd-floor-tab .hd-tool {
  border-radius: 8px 0 0 8px;
}

.hd-floor-del:hover:not(:disabled) {
  color: #ffb4b8;
  background: color-mix(in srgb, #f07178 14%, #1a1c24);
}

.hd-floor-del:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.hd-tool {
  border-radius: 8px;
  border: 1px solid var(--hd-border);
  background: #1a1c24;
  color: #c5cad6;
  font-size: 12px;
  padding: 6px 10px;
  cursor: pointer;
}

.hd-tool.active {
  border-color: var(--hd-accent);
  color: #fff;
  background: color-mix(in srgb, var(--hd-accent) 28%, #1a1c24);
}

.hd-hint {
  margin: 0;
  font-size: 11px;
  color: #6b7280;
}

.hd-btn {
  border-radius: 8px;
  border: 1px solid var(--hd-border);
  background: #1e2130;
  color: #e8ecf5;
  font-size: 13px;
  padding: 8px 12px;
  cursor: pointer;
}

.hd-btn.primary {
  background: var(--hd-accent);
  border-color: transparent;
}

.hd-btn.primary:hover:not(:disabled) {
  background: var(--hd-accent-hover);
  color: #12141a;
}

.hd-btn.ghost {
  background: transparent;
}

.hd-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.hd-banner {
  margin: 0;
  padding: 8px 12px;
  border-radius: 8px;
  font-size: 13px;
}

.hd-banner.err {
  background: color-mix(in srgb, #f07178 18%, #12141a);
  color: #ffb4b8;
}

.hd-banner.ok {
  background: color-mix(in srgb, #7dd3c0 16%, #12141a);
  color: #b8f0e4;
}

.hd-muted {
  color: #8b93a7;
  font-size: 13px;
}

.hd-empty {
  margin-top: 48px;
  text-align: center;
  color: #9aa3b2;
}

.hd-list {
  flex: 1;
  min-height: 0;
}

.hd-project-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.hd-project-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 16px;
  border-radius: 10px;
  border: 1px solid var(--hd-border);
  background: #1a1c24;
}

.hd-project-meta {
  min-width: 0;
}

.hd-project-name {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: #e8ecf5;
}

.hd-project-updated {
  margin: 4px 0 0;
  font-size: 12px;
  color: #8b93a7;
}

.hd-modal {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.55);
  display: grid;
  place-items: center;
  z-index: 40;
}

.hd-dialog {
  width: min(400px, 92vw);
  padding: 20px;
  border-radius: 12px;
  border: 1px solid var(--hd-border);
  background: #1a1c24;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.hd-dialog h3 {
  margin: 0;
}

.hd-dialog label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 12px;
  color: #9aa3b2;
}

.hd-dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

@media (max-width: 960px) {
  .hd-workspace {
    flex-direction: column;
  }

  .hd-workspace :deep(.hd-inspector) {
    width: 100%;
    max-height: none;
  }
}
</style>
