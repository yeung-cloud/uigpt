<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'

const props = defineProps({
  layout: { type: Object, required: true },
  rooms: { type: Array, default: () => [] },
  tool: { type: String, default: 'select' }, // select | wall | pan
})

const emit = defineEmits(['update:layout', 'select', 'room-created'])

const SCALE = 40
const svgRef = ref(null)
const view = reactive({ x: -2, y: -2, w: 24, h: 16 })
const draft = reactive({ x1: null, y1: null, x2: null, y2: null })
const selectedId = ref(null)
const panDrag = reactive({ active: false, startX: 0, startY: 0, ox: 0, oy: 0 })
const spaceDown = ref(false)

const walls = computed(() => (Array.isArray(props.layout?.walls) ? props.layout.walls : []))
const furniture = computed(() =>
  Array.isArray(props.layout?.furniture) ? props.layout.furniture : [],
)
const doors = computed(() => (Array.isArray(props.layout?.doors) ? props.layout.doors : []))
const windows = computed(() => (Array.isArray(props.layout?.windows) ? props.layout.windows : []))
const stairs = computed(() => (Array.isArray(props.layout?.stairs) ? props.layout.stairs : []))
const gridSize = computed(() => Number(props.layout?.gridSize) || 0.5)

function snap(v) {
  const g = gridSize.value
  return Math.round(v / g) * g
}

function keyPt(x, y) {
  return `${snap(x).toFixed(2)},${snap(y).toFixed(2)}`
}

function clientToWorld(evt) {
  const svg = svgRef.value
  if (!svg) return { x: 0, y: 0 }
  const pt = svg.createSVGPoint()
  pt.x = evt.clientX
  pt.y = evt.clientY
  const ctm = svg.getScreenCTM()
  if (!ctm) return { x: 0, y: 0 }
  const loc = pt.matrixTransform(ctm.inverse())
  return { x: snap(loc.x / SCALE), y: snap(loc.y / SCALE) }
}

function cloneLayout() {
  return {
    gridSize: gridSize.value,
    walls: walls.value.map((w) => ({ ...w })),
    doors: doors.value.map((d) => ({ ...d })),
    windows: windows.value.map((w) => ({ ...w })),
    stairs: stairs.value.map((s) => ({ ...s })),
    furniture: furniture.value.map((f) => ({ ...f })),
  }
}

function emitLayout(next) {
  emit('update:layout', next)
}

function uid(prefix) {
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`
}

function findClosedPolygon(wallList, seedWall) {
  const adj = new Map()
  function addEdge(a, b, wallId) {
    if (!adj.has(a)) adj.set(a, [])
    adj.get(a).push({ to: b, wallId })
  }
  for (const w of wallList) {
    const a = keyPt(w.x1, w.y1)
    const b = keyPt(w.x2, w.y2)
    addEdge(a, b, w.id)
    addEdge(b, a, w.id)
  }
  const start = keyPt(seedWall.x1, seedWall.y1)
  const goalVia = keyPt(seedWall.x2, seedWall.y2)
  // DFS for simple cycle returning to start through goalVia first hop
  const path = [start, goalVia]
  const used = new Set([seedWall.id])
  function dfs(node) {
    if (path.length > 2 && node === start) return true
    if (path.length > 24) return false
    const edges = adj.get(node) || []
    for (const e of edges) {
      if (used.has(e.wallId)) continue
      if (path.length > 2 && e.to === start) {
        path.push(start)
        return true
      }
      if (path.includes(e.to)) continue
      used.add(e.wallId)
      path.push(e.to)
      if (dfs(e.to)) return true
      path.pop()
      used.delete(e.wallId)
    }
    return false
  }
  if (!dfs(goalVia)) return null
  const points = []
  for (let i = 0; i < path.length - 1; i++) {
    const [x, y] = path[i].split(',').map(Number)
    points.push({ x, y })
  }
  if (points.length < 3) return null
  return points
}

function onWheel(e) {
  e.preventDefault()
  const factor = e.deltaY > 0 ? 1.1 : 0.9
  const cx = view.x + view.w / 2
  const cy = view.y + view.h / 2
  view.w = Math.min(80, Math.max(8, view.w * factor))
  view.h = Math.min(60, Math.max(6, view.h * factor))
  view.x = cx - view.w / 2
  view.y = cy - view.h / 2
}

function onPointerDown(e) {
  const world = clientToWorld(e)
  const tool = spaceDown.value || e.button === 1 || props.tool === 'pan' ? 'pan' : props.tool
  if (tool === 'pan') {
    panDrag.active = true
    panDrag.startX = e.clientX
    panDrag.startY = e.clientY
    panDrag.ox = view.x
    panDrag.oy = view.y
    e.currentTarget.setPointerCapture?.(e.pointerId)
    return
  }
  if (tool === 'wall') {
    if (draft.x1 == null) {
      draft.x1 = world.x
      draft.y1 = world.y
      draft.x2 = world.x
      draft.y2 = world.y
    } else {
      let x2 = world.x
      let y2 = world.y
      if (e.shiftKey) {
        if (Math.abs(x2 - draft.x1) >= Math.abs(y2 - draft.y1)) y2 = draft.y1
        else x2 = draft.x1
      }
      const next = cloneLayout()
      const wall = {
        id: uid('w'),
        x1: draft.x1,
        y1: draft.y1,
        x2,
        y2,
      }
      next.walls.push(wall)
      emitLayout(next)
      const poly = findClosedPolygon(next.walls, wall)
      if (poly) {
        emit('room-created', { polygon: { points: poly }, wallId: wall.id })
      }
      draft.x1 = null
      draft.y1 = null
      draft.x2 = null
      draft.y2 = null
    }
    return
  }
  // select
  selectedId.value = null
  emit('select', null)
}

function onPointerMove(e) {
  if (panDrag.active) {
    const dx = (e.clientX - panDrag.startX) / SCALE
    const dy = (e.clientY - panDrag.startY) / SCALE
    view.x = panDrag.ox - dx
    view.y = panDrag.oy - dy
    return
  }
  if (draft.x1 != null) {
    const world = clientToWorld(e)
    let x2 = world.x
    let y2 = world.y
    if (e.shiftKey) {
      if (Math.abs(x2 - draft.x1) >= Math.abs(y2 - draft.y1)) y2 = draft.y1
      else x2 = draft.x1
    }
    draft.x2 = x2
    draft.y2 = y2
  }
}

function onPointerUp(e) {
  if (panDrag.active) {
    panDrag.active = false
    try {
      e.currentTarget.releasePointerCapture?.(e.pointerId)
    } catch {
      /* ignore */
    }
  }
}

function selectWall(id, e) {
  e.stopPropagation()
  if (props.tool !== 'select') return
  selectedId.value = id
  emit('select', { type: 'wall', id })
}

function selectFurniture(id, e) {
  e.stopPropagation()
  if (props.tool !== 'select') return
  selectedId.value = id
  emit('select', { type: 'furniture', id })
}

function onKeyDown(e) {
  if (e.code === 'Space') spaceDown.value = true
  if ((e.key === 'Delete' || e.key === 'Backspace') && selectedId.value) {
    const next = cloneLayout()
    next.walls = next.walls.filter((w) => w.id !== selectedId.value)
    next.furniture = next.furniture.filter((f) => f.id !== selectedId.value)
    selectedId.value = null
    emitLayout(next)
    emit('select', null)
  }
  if (e.key === 'Escape') {
    draft.x1 = draft.y1 = draft.x2 = draft.y2 = null
  }
}

function onKeyUp(e) {
  if (e.code === 'Space') spaceDown.value = false
}

const viewBox = computed(
  () => `${view.x * SCALE} ${view.y * SCALE} ${view.w * SCALE} ${view.h * SCALE}`,
)

const gridLines = computed(() => {
  const lines = []
  const g = gridSize.value
  const x0 = Math.floor(view.x / g) * g
  const y0 = Math.floor(view.y / g) * g
  for (let x = x0; x <= view.x + view.w + g; x += g) {
    lines.push({
      key: `vx${x}`,
      x1: x * SCALE,
      y1: view.y * SCALE,
      x2: x * SCALE,
      y2: (view.y + view.h) * SCALE,
    })
  }
  for (let y = y0; y <= view.y + view.h + g; y += g) {
    lines.push({
      key: `hy${y}`,
      x1: view.x * SCALE,
      y1: y * SCALE,
      x2: (view.x + view.w) * SCALE,
      y2: y * SCALE,
    })
  }
  return lines
})

watch(
  () => props.layout,
  () => {
    /* keep selection if still present */
  },
)

onMounted(() => {
  window.addEventListener('keydown', onKeyDown)
  window.addEventListener('keyup', onKeyUp)
})
onUnmounted(() => {
  window.removeEventListener('keydown', onKeyDown)
  window.removeEventListener('keyup', onKeyUp)
})
</script>

<template>
  <div class="hd-canvas-wrap">
    <svg
      ref="svgRef"
      class="hd-canvas"
      :viewBox="viewBox"
      role="img"
      aria-label="户型画布"
      @wheel.prevent="onWheel"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointerleave="onPointerUp"
    >
      <rect
        :x="view.x * SCALE"
        :y="view.y * SCALE"
        :width="view.w * SCALE"
        :height="view.h * SCALE"
        class="hd-canvas-bg"
      />
      <g class="hd-grid">
        <line
          v-for="ln in gridLines"
          :key="ln.key"
          :x1="ln.x1"
          :y1="ln.y1"
          :x2="ln.x2"
          :y2="ln.y2"
        />
      </g>

      <g v-for="room in rooms" :key="'room-' + room.id" class="hd-room">
        <polygon
          v-if="room.polygon?.points?.length"
          :points="room.polygon.points.map((p) => `${p.x * SCALE},${p.y * SCALE}`).join(' ')"
        />
        <text
          v-if="room.polygon?.points?.length"
          :x="(room.polygon.points.reduce((s, p) => s + p.x, 0) / room.polygon.points.length) * SCALE"
          :y="(room.polygon.points.reduce((s, p) => s + p.y, 0) / room.polygon.points.length) * SCALE"
          class="hd-room-label"
        >
          {{ room.name }}
        </text>
      </g>

      <g class="hd-walls">
        <line
          v-for="w in walls"
          :key="w.id"
          :x1="w.x1 * SCALE"
          :y1="w.y1 * SCALE"
          :x2="w.x2 * SCALE"
          :y2="w.y2 * SCALE"
          :class="{ 'is-selected': selectedId === w.id }"
          @pointerdown="selectWall(w.id, $event)"
        />
      </g>

      <g class="hd-openings">
        <circle
          v-for="d in doors"
          :key="'d-' + (d.id || d.x)"
          :cx="(d.x ?? ((d.x1 + d.x2) / 2)) * SCALE"
          :cy="(d.y ?? ((d.y1 + d.y2) / 2)) * SCALE"
          r="4"
          class="hd-door"
        />
        <rect
          v-for="w in windows"
          :key="'win-' + (w.id || w.x)"
          :x="((w.x ?? w.x1 ?? 0) - 0.15) * SCALE"
          :y="((w.y ?? w.y1 ?? 0) - 0.08) * SCALE"
          :width="0.3 * SCALE"
          :height="0.16 * SCALE"
          class="hd-window"
        />
        <rect
          v-for="s in stairs"
          :key="'st-' + (s.id || s.x)"
          :x="(s.x ?? 0) * SCALE"
          :y="(s.y ?? 0) * SCALE"
          :width="(s.w ?? 1) * SCALE"
          :height="(s.h ?? 1) * SCALE"
          class="hd-stair"
        />
      </g>

      <g class="hd-furniture">
        <rect
          v-for="f in furniture"
          :key="f.id"
          :x="(f.x ?? 0) * SCALE"
          :y="(f.y ?? 0) * SCALE"
          :width="(f.w ?? 1) * SCALE"
          :height="(f.h ?? 1) * SCALE"
          :class="{ 'is-selected': selectedId === f.id, 'is-locked': f.locked }"
          @pointerdown="selectFurniture(f.id, $event)"
        />
      </g>

      <line
        v-if="draft.x1 != null"
        :x1="draft.x1 * SCALE"
        :y1="draft.y1 * SCALE"
        :x2="draft.x2 * SCALE"
        :y2="draft.y2 * SCALE"
        class="hd-draft-wall"
      />
    </svg>
  </div>
</template>

<style scoped>
.hd-canvas-wrap {
  flex: 1;
  min-height: 0;
  border-radius: 12px;
  border: 1px solid var(--hd-border, #2a2d36);
  overflow: hidden;
  background:
    radial-gradient(1200px 600px at 20% 0%, #2a2540 0%, transparent 55%),
    linear-gradient(180deg, #16181f 0%, #12141a 100%);
}

.hd-canvas {
  width: 100%;
  height: 100%;
  min-height: 420px;
  touch-action: none;
  cursor: crosshair;
}

.hd-canvas-bg {
  fill: #14161c;
}

.hd-grid line {
  stroke: #232733;
  stroke-width: 1;
}

.hd-walls line {
  stroke: #e8ecf5;
  stroke-width: 4;
  stroke-linecap: round;
}

.hd-walls line.is-selected {
  stroke: var(--hd-accent, #6d5dfc);
}

.hd-draft-wall {
  stroke: var(--hd-accent-hover, #a99dff);
  stroke-width: 3;
  stroke-dasharray: 6 4;
}

.hd-room polygon {
  fill: color-mix(in srgb, var(--hd-accent, #6d5dfc) 14%, transparent);
  stroke: color-mix(in srgb, var(--hd-accent, #6d5dfc) 45%, transparent);
  stroke-width: 1;
}

.hd-room-label {
  fill: #c9c4ff;
  font-size: 11px;
  text-anchor: middle;
  pointer-events: none;
}

.hd-door {
  fill: #7dd3c0;
}

.hd-window {
  fill: #6eb6ff;
}

.hd-stair {
  fill: color-mix(in srgb, #f0b429 35%, transparent);
  stroke: #f0b429;
  stroke-width: 1;
}

.hd-furniture rect {
  fill: color-mix(in srgb, #9aa3b2 35%, transparent);
  stroke: #9aa3b2;
  stroke-width: 1;
}

.hd-furniture rect.is-locked {
  stroke: #f0b429;
}

.hd-furniture rect.is-selected {
  stroke: var(--hd-accent, #6d5dfc);
  stroke-width: 2;
}
</style>
