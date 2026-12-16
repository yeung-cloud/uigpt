<script setup>
import { computed, reactive, watch } from 'vue'

const props = defineProps({
  project: { type: Object, default: null },
  floor: { type: Object, default: null },
  rooms: { type: Array, default: () => [] },
  activeRoomId: { type: Number, default: null },
  cellSelection: { type: Object, default: null },
  proposal: { type: Object, default: null },
  proposing: { type: Boolean, default: false },
  applying: { type: Boolean, default: false },
  saveState: { type: String, default: 'idle' }, // idle | saving | saved | error
})

const emit = defineEmits([
  'update:project-fields',
  'update:room',
  'update:active-room-id',
  'create-room',
  'propose-layout',
  'apply-layout',
  'dismiss-proposal',
  'submit-generation',
])

const house = reactive({
  area: '',
  style: '',
  notes: '',
})

const globalCfg = reactive({
  consistency: true,
  material: '',
  curtain: '',
  lighting: '',
})

const roomDraft = reactive({
  id: null,
  name: '',
  roomType: '',
  specialRequirements: '',
  style: '',
  material: '',
  curtain: '',
  lighting: '',
})

const openSections = reactive({
  house: true,
  room: true,
  style: true,
  proposal: true,
  generate: true,
})

watch(
  () => props.project,
  (p) => {
    const hi = p?.houseInfo || {}
    house.area = hi.area ?? ''
    house.style = hi.style ?? ''
    house.notes = hi.notes ?? ''
    const g = p?.globalConfig || {}
    globalCfg.consistency = g.consistency !== false
    globalCfg.material = g.material ?? ''
    globalCfg.curtain = g.curtain ?? ''
    globalCfg.lighting = g.lighting ?? ''
  },
  { immediate: true },
)

watch(
  () => props.activeRoomId,
  (id) => {
    if (id == null) {
      roomDraft.id = null
      return
    }
    const r = props.rooms.find((x) => x.id === id)
    if (r) fillRoom(r)
  },
  { immediate: true },
)

watch(
  () => props.rooms,
  (list) => {
    if (!roomDraft.id) return
    const r = list.find((x) => x.id === roomDraft.id)
    if (!r) {
      roomDraft.id = null
      return
    }
    fillRoom(r)
  },
  { deep: true },
)

function fillRoom(r) {
  const cfg = r.config || {}
  roomDraft.id = r.id
  roomDraft.name = r.name || ''
  roomDraft.roomType = r.roomType || ''
  roomDraft.specialRequirements = r.specialRequirements || ''
  roomDraft.style = cfg.style ?? ''
  roomDraft.material = cfg.material ?? ''
  roomDraft.curtain = cfg.curtain ?? ''
  roomDraft.lighting = cfg.lighting ?? ''
}

function selectRoom(id) {
  const r = props.rooms.find((x) => x.id === id)
  if (r) fillRoom(r)
  emit('update:active-room-id', id)
}

const activeRoomName = computed(() => {
  if (!props.activeRoomId) return ''
  const r = props.rooms.find((x) => x.id === props.activeRoomId)
  return r?.name || `房间 ${props.activeRoomId}`
})

const selectionLabel = computed(() => {
  const sel = props.cellSelection
  if (!sel) return '未选中图元'
  const nCells = sel.cells?.length ?? 0
  const nFurn = sel.furnitureIds?.length ?? 0
  if (!nCells && !nFurn) return '未选中图元'
  const parts = []
  if (nCells) parts.push(`${nCells} 格`)
  if (nFurn) parts.push(`${nFurn} 件家具`)
  return `已选 ${parts.join('、')}`
})

const proposalText = computed(() => {
  const ex = props.proposal?.explanation
  if (!ex) return ''
  if (typeof ex === 'string') return ex
  if (ex.summary) return String(ex.summary)
  if (ex.text) return String(ex.text)
  try {
    return JSON.stringify(ex, null, 2)
  } catch {
    return String(ex)
  }
})

const proposalDiffKeys = computed(() => {
  const patch = props.proposal?.layoutPatch
  if (!patch || typeof patch !== 'object') return []
  return Object.keys(patch).filter((k) => patch[k] != null)
})

function emitProjectFields() {
  emit('update:project-fields', {
    houseInfo: {
      area: house.area,
      style: house.style,
      notes: house.notes,
    },
    globalConfig: {
      consistency: globalCfg.consistency,
      material: globalCfg.material,
      curtain: globalCfg.curtain,
      lighting: globalCfg.lighting,
    },
  })
}

function emitRoom() {
  if (!roomDraft.id) return
  emit('update:room', {
    id: roomDraft.id,
    name: roomDraft.name,
    roomType: roomDraft.roomType,
    specialRequirements: roomDraft.specialRequirements,
    config: {
      style: roomDraft.style,
      material: roomDraft.material,
      curtain: roomDraft.curtain,
      lighting: roomDraft.lighting,
    },
  })
}

function toggle(key) {
  openSections[key] = !openSections[key]
}
</script>

<template>
  <aside class="hd-inspector">
    <header class="hd-inspector-head">
      <h2>属性与提案</h2>
      <span class="hd-save" :data-state="saveState">
        {{
          saveState === 'saving'
            ? '保存中…'
            : saveState === 'saved'
              ? '已自动保存'
              : saveState === 'error'
                ? '保存失败'
                : '就绪'
        }}
      </span>
    </header>

    <p class="hd-muted">{{ selectionLabel }}</p>
    <p v-if="activeRoomId && activeRoomName" class="hd-paint-hint">正在涂：{{ activeRoomName }}</p>

    <section class="hd-sec">
      <button type="button" class="hd-sec-title" @click="toggle('house')">
        房屋信息 {{ openSections.house ? '▾' : '▸' }}
      </button>
      <div v-show="openSections.house" class="hd-sec-body">
        <label>
          面积
          <input v-model="house.area" type="text" placeholder="如 120㎡" @change="emitProjectFields" />
        </label>
        <label>
          整体风格
          <input v-model="house.style" type="text" placeholder="现代简约" @change="emitProjectFields" />
        </label>
        <label>
          备注
          <textarea v-model="house.notes" rows="2" @change="emitProjectFields" />
        </label>
        <label class="hd-check">
          <input v-model="globalCfg.consistency" type="checkbox" @change="emitProjectFields" />
          全局风格一致性
        </label>
      </div>
    </section>

    <section class="hd-sec">
      <button type="button" class="hd-sec-title" @click="toggle('room')">
        房间 {{ openSections.room ? '▾' : '▸' }}
      </button>
      <div v-show="openSections.room" class="hd-sec-body">
        <div class="hd-room-chips">
          <button
            v-for="r in rooms"
            :key="r.id"
            type="button"
            class="hd-chip"
            :class="{ active: activeRoomId === r.id }"
            @click="selectRoom(r.id)"
          >
            {{ r.name || `房间 ${r.id}` }}
          </button>
          <button
            type="button"
            class="hd-chip hd-chip-add"
            :disabled="!floor"
            @click="emit('create-room')"
          >
            新建房间
          </button>
        </div>
        <template v-if="roomDraft.id">
          <label>
            名称
            <input v-model="roomDraft.name" type="text" @change="emitRoom" />
          </label>
          <label>
            类型
            <input v-model="roomDraft.roomType" type="text" placeholder="客厅/卧室" @change="emitRoom" />
          </label>
          <label>
            特殊要求
            <textarea v-model="roomDraft.specialRequirements" rows="2" @change="emitRoom" />
          </label>
        </template>
        <p v-else class="hd-muted">在上方选择房间后，用「涂房间」工具在格子上着色。</p>
      </div>
    </section>

    <section class="hd-sec">
      <button type="button" class="hd-sec-title" @click="toggle('style')">
        风格 / 材质 / 窗帘 / 灯光 {{ openSections.style ? '▾' : '▸' }}
      </button>
      <div v-show="openSections.style" class="hd-sec-body">
        <p class="hd-muted">全局</p>
        <label>
          材质
          <input v-model="globalCfg.material" type="text" @change="emitProjectFields" />
        </label>
        <label>
          窗帘
          <input v-model="globalCfg.curtain" type="text" @change="emitProjectFields" />
        </label>
        <label>
          灯光
          <input v-model="globalCfg.lighting" type="text" @change="emitProjectFields" />
        </label>
        <template v-if="roomDraft.id">
          <p class="hd-muted">当前房间覆盖</p>
          <label>
            风格
            <input v-model="roomDraft.style" type="text" @change="emitRoom" />
          </label>
          <label>
            材质
            <input v-model="roomDraft.material" type="text" @change="emitRoom" />
          </label>
          <label>
            窗帘
            <input v-model="roomDraft.curtain" type="text" @change="emitRoom" />
          </label>
          <label>
            灯光
            <input v-model="roomDraft.lighting" type="text" @change="emitRoom" />
          </label>
        </template>
      </div>
    </section>

    <section class="hd-sec">
      <button type="button" class="hd-sec-title" @click="toggle('proposal')">
        AI 布局提案 {{ openSections.proposal ? '▾' : '▸' }}
      </button>
      <div v-show="openSections.proposal" class="hd-sec-body">
        <button
          type="button"
          class="hd-btn"
          :disabled="!project || proposing"
          @click="emit('propose-layout')"
        >
          {{ proposing ? '生成中…' : '请求 AI 提案' }}
        </button>
        <template v-if="proposal">
          <pre class="hd-proposal-text">{{ proposalText || '（无文字说明）' }}</pre>
          <p class="hd-muted">将更新字段：{{ proposalDiffKeys.join('、') || '无' }}</p>
          <div class="hd-btn-row">
            <button
              type="button"
              class="hd-btn primary"
              :disabled="applying"
              @click="emit('apply-layout')"
            >
              {{ applying ? '应用中…' : '应用 AI 布局' }}
            </button>
            <button type="button" class="hd-btn ghost" @click="emit('dismiss-proposal')">忽略</button>
          </div>
        </template>
      </div>
    </section>

    <section class="hd-sec">
      <button type="button" class="hd-sec-title" @click="toggle('generate')">
        效果图生成 {{ openSections.generate ? '▾' : '▸' }}
      </button>
      <div v-show="openSections.generate" class="hd-sec-body">
        <button
          type="button"
          class="hd-btn primary"
          :disabled="!project || !rooms.length"
          @click="emit('submit-generation')"
        >
          提交生成任务
        </button>
        <p class="hd-muted">按房间出图；详情见下方结果区。</p>
      </div>
    </section>
  </aside>
</template>

<style scoped>
.hd-inspector {
  width: 320px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px;
  border-radius: 12px;
  border: 1px solid var(--hd-border, var(--stroke));
  background: var(--bg-panel);
  overflow: auto;
  max-height: 100%;
}

.hd-inspector-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.hd-inspector-head h2 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--text);
}

.hd-save {
  font-size: 11px;
  color: var(--text-muted);
}

.hd-save[data-state='saved'] {
  color: #0d7862;
}

.hd-save[data-state='error'] {
  color: var(--danger);
}

.hd-save[data-state='saving'] {
  color: var(--hd-accent-hover, #173780);
}

.hd-muted {
  margin: 0;
  font-size: 12px;
  color: var(--text-muted);
}

.hd-paint-hint {
  margin: 0;
  font-size: 12px;
  color: var(--hd-accent-hover, #173780);
}

.hd-sec {
  border-top: 1px solid var(--stroke);
  padding-top: 8px;
}

.hd-sec-title {
  width: 100%;
  text-align: left;
  background: none;
  border: none;
  color: #1b3987;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  padding: 4px 0;
}

.hd-sec-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 6px;
}

.hd-sec-body label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: #606d7c;
}

.hd-sec-body input[type='text'],
.hd-sec-body textarea {
  border-radius: 8px;
  border: 1px solid var(--stroke);
  background: var(--bg-panel);
  color: var(--text);
  padding: 7px 9px;
  font-size: 13px;
}

.hd-check {
  flex-direction: row !important;
  align-items: center;
  gap: 8px !important;
}

.hd-room-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.hd-chip {
  border-radius: 8px;
  border: 1px solid var(--stroke);
  background: var(--bg-panel);
  color: var(--text);
  font-size: 12px;
  padding: 4px 8px;
  cursor: pointer;
}

.hd-chip.active {
  border-color: var(--hd-accent, var(--accent));
  color: var(--text);
  background: color-mix(in srgb, var(--hd-accent, var(--accent)) 22%, var(--bg-panel));
}

.hd-chip-add {
  border-style: dashed;
  color: var(--hd-accent-hover, #173780);
}

.hd-chip-add:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.hd-btn {
  border-radius: 8px;
  border: 1px solid var(--stroke);
  background: var(--bg-panel);
  color: var(--text);
  font-size: 13px;
  padding: 8px 12px;
  cursor: pointer;
}

.hd-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.hd-btn.primary {
  color: white;
  background: var(--hd-accent, var(--accent));
  border-color: transparent;
}

.hd-btn.primary:hover:not(:disabled) {
  background: var(--hd-accent-hover, #173780);
  color: white;
}

.hd-btn.ghost {
  background: transparent;
}

.hd-btn-row {
  display: flex;
  gap: 8px;
}

.hd-proposal-text {
  margin: 0;
  max-height: 140px;
  overflow: auto;
  padding: 8px;
  border-radius: 8px;
  background: var(--bg-panel);
  color: var(--text);
  font-size: 11px;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
