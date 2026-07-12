<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import {
  cellsInRect,
  eraseCell,
  roomColor,
  upsertCell,
} from '../../utils/homeDesignCells'

const props = defineProps({
  layout: { type: Object, required: true },
  rooms: { type: Array, default: () => [] },
  tool: { type: String, default: 'select' }, // paint | door | erase | select | pan
  activeRoomId: { type: Number, default: null },
})

const emit = defineEmits(['update:layout', 'select-cells', 'request-paint-room'])

const SCALE = 40
const svgRef = ref(null)
const view = reactive({ x: -2, y: -2, w: 24, h: 16 })
const panDrag = reactive({ active: false, startX: 0, startY: 0, ox: 0, oy: 0 })
const spaceDown = ref(false)
const paintDrag = reactive({ active: false, lastKey: '' })
const selectDrag = reactive({ active: false, x1: null, y1: null, x2: null, y2: null })
const selectedCellKeys = ref(new Set())
const selectedFurnitureIds = ref(new Set())
const contextMenu = reactive({ open: false, x: 0, y: 0 })

const cells = computed(() => (Array.isArray(props.layout?.cells) ? props.layout.cells : []))
const furniture = computed(() =>
  Array.isArray(props.layout?.furniture) ? props.layout.furniture : [],
)
const doors = computed(() => (Array.isArray(props.layout?.doors) ? props.layout.doors : []))
const windows = computed(() => (Array.isArray(props.layout?.windows) ? props.layout.windows : []))
const stairs = computed(() => (Array.isArray(props.layout?.stairs) ? props.layout.stairs : []))
const gridSize = computed(() => Number(props.layout?.gridSize) || 0.5)

function cellKey(x, y) {
  return `${x},${y}`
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
  return { x: loc.x / SCALE, y: loc.y / SCALE }
}

function worldToCell(wx, wy) {
  const g = gridSize.value
  return { x: Math.floor(wx / g), y: Math.floor(wy / g) }
}

function cloneLayout() {
  return {
    gridSize: gridSize.value,
    origin: props.layout?.origin ? { ...props.layout.origin } : { x: 0, y: 0 },
    cells: cells.value.map((c) => ({ ...c })),
    walls: Array.isArray(props.layout?.walls) ? props.layout.walls.map((w) => ({ ...w })) : [],
    doors: doors.value.map((d) => ({ ...d })),
    windows: windows.value.map((w) => ({ ...w })),
    stairs: stairs.value.map((s) => ({ ...s })),
    furniture: furniture.value.map((f) => ({ ...f })),
  }
}

function emitLayout(next) {
  emit('update:layout', next)
}

function emitSelection() {
  const selectedCells = cells.value.filter((c) => selectedCellKeys.value.has(cellKey(c.x, c.y)))
  emit('select-cells', {
    cells: selectedCells,
    furnitureIds: [...selectedFurnitureIds.value],
  })
}

function clearSelection() {
  selectedCellKeys.value = new Set()
  selectedFurnitureIds.value = new Set()
  emitSelection()
}

function closeContextMenu() {
  contextMenu.open = false
}

function paintAtWorld(wx, wy) {
  if (!props.activeRoomId) {
    emit('request-paint-room')
    return
  }
  const { x, y } = worldToCell(wx, wy)
  const key = cellKey(x, y)
  if (paintDrag.lastKey === key) return
  paintDrag.lastKey = key
  const next = cloneLayout()
  next.cells = upsertCell(next.cells, x, y, props.activeRoomId)
  emitLayout(next)
}

function eraseAtWorld(wx, wy) {
  const { x, y } = worldToCell(wx, wy)
  const key = cellKey(x, y)
  if (paintDrag.lastKey === key) return
  paintDrag.lastKey = key
  const next = cloneLayout()
  next.cells = eraseCell(next.cells, x, y)
  emitLayout(next)
}

function toggleDoorAtWorld(wx, wy) {
  const g = gridSize.value
  const { x: cellX, y: cellY } = worldToCell(wx, wy)
  const localX = wx / g - cellX
  const localY = wy / g - cellY
  const [side] = [
    ['left', localX],
    ['right', 1 - localX],
    ['top', localY],
    ['bottom', 1 - localY],
  ].reduce((nearest, current) => (current[1] < nearest[1] ? current : nearest))
  const x = (cellX + (side === 'right' ? 1 : side === 'left' ? 0 : 0.5)) * g
  const y = (cellY + (side === 'bottom' ? 1 : side === 'top' ? 0 : 0.5)) * g
  const id = `door-${x}-${y}-${side}`
  const next = cloneLayout()
  const existing = next.doors.findIndex((door) => door.id === id)
  if (existing >= 0) next.doors.splice(existing, 1)
  else next.doors.push({ id, x, y, side })
  emitLayout(next)
}

function furnitureInWorldRect(x0, y0, x1, y1) {
  const minX = Math.min(x0, x1)
  const maxX = Math.max(x0, x1)
  const minY = Math.min(y0, y1)
  const maxY = Math.max(y0, y1)
  const ids = new Set()
  for (const f of furniture.value) {
    const fx = f.x ?? 0
    const fy = f.y ?? 0
    const fw = f.w ?? 1
    const fh = f.h ?? 1
    if (fx < maxX && fx + fw > minX && fy < maxY && fy + fh > minY) {
      ids.add(f.id)
    }
  }
  return ids
}

function finalizeSelectRect() {
  if (selectDrag.x1 == null || selectDrag.x2 == null) return
  const g = gridSize.value
  const minX = Math.min(selectDrag.x1, selectDrag.x2)
  const maxX = Math.max(selectDrag.x1, selectDrag.x2)
  const minY = Math.min(selectDrag.y1, selectDrag.y2)
  const maxY = Math.max(selectDrag.y1, selectDrag.y2)
  const cMinX = Math.floor(minX / g)
  const cMaxX = Math.floor(maxX / g)
  const cMinY = Math.floor(minY / g)
  const cMaxY = Math.floor(maxY / g)
  const picked = cellsInRect(cells.value, cMinX, cMinY, cMaxX, cMaxY)
  selectedCellKeys.value = new Set(picked.map((c) => cellKey(c.x, c.y)))
  selectedFurnitureIds.value = furnitureInWorldRect(minX, minY, maxX, maxY)
  emitSelection()
}

function deleteSelected() {
  if (!selectedCellKeys.value.size && !selectedFurnitureIds.value.size) return
  const next = cloneLayout()
  next.cells = next.cells.filter((c) => !selectedCellKeys.value.has(cellKey(c.x, c.y)))
  next.furniture = next.furniture.filter((f) => !selectedFurnitureIds.value.has(f.id))
  clearSelection()
  emitLayout(next)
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
  closeContextMenu()
  svgRef.value?.focus({ preventScroll: true })
  const world = clientToWorld(e)
  const tool = spaceDown.value || e.button === 1 || props.tool === 'pan' ? 'pan' : props.tool

  if (e.button === 2) {
    e.preventDefault()
    if (props.tool === 'select') {
      const { x, y } = worldToCell(world.x, world.y)
      const key = cellKey(x, y)
      const hitCell = cells.value.find((c) => cellKey(c.x, c.y) === key)
      const hitFurniture = furniture.value.find((f) => {
        const fx = f.x ?? 0
        const fy = f.y ?? 0
        const fw = f.w ?? 1
        const fh = f.h ?? 1
        return world.x >= fx && world.x < fx + fw && world.y >= fy && world.y < fy + fh
      })
      if (hitCell && !selectedCellKeys.value.has(key)) {
        selectedCellKeys.value = new Set([key])
        selectedFurnitureIds.value = new Set()
        emitSelection()
      } else if (hitFurniture && !selectedFurnitureIds.value.has(hitFurniture.id)) {
        selectedFurnitureIds.value = new Set([hitFurniture.id])
        selectedCellKeys.value = new Set()
        emitSelection()
      } else if (!hitCell && !hitFurniture) {
        // keep existing selection if right-click on empty; menu still opens
      }
      contextMenu.open = true
      contextMenu.x = e.clientX
      contextMenu.y = e.clientY
    }
    return
  }

  if (tool === 'pan') {
    panDrag.active = true
    panDrag.startX = e.clientX
    panDrag.startY = e.clientY
    panDrag.ox = view.x
    panDrag.oy = view.y
    e.currentTarget.setPointerCapture?.(e.pointerId)
    return
  }

  if (tool === 'paint') {
    paintDrag.active = true
    paintDrag.lastKey = ''
    paintAtWorld(world.x, world.y)
    e.currentTarget.setPointerCapture?.(e.pointerId)
    return
  }

  if (tool === 'door') {
    toggleDoorAtWorld(world.x, world.y)
    return
  }

  if (tool === 'erase') {
    paintDrag.active = true
    paintDrag.lastKey = ''
    eraseAtWorld(world.x, world.y)
    e.currentTarget.setPointerCapture?.(e.pointerId)
    return
  }

  if (tool === 'select') {
    selectDrag.active = true
    selectDrag.x1 = world.x
    selectDrag.y1 = world.y
    selectDrag.x2 = world.x
    selectDrag.y2 = world.y
    clearSelection()
    e.currentTarget.setPointerCapture?.(e.pointerId)
  }
}

function onPointerMove(e) {
  if (panDrag.active) {
    const dx = (e.clientX - panDrag.startX) / SCALE
    const dy = (e.clientY - panDrag.startY) / SCALE
    view.x = panDrag.ox - dx
    view.y = panDrag.oy - dy
    return
  }
  const world = clientToWorld(e)
  if (paintDrag.active && props.tool === 'paint') {
    paintAtWorld(world.x, world.y)
    return
  }
  if (paintDrag.active && props.tool === 'erase') {
    eraseAtWorld(world.x, world.y)
    return
  }
  if (selectDrag.active) {
    selectDrag.x2 = world.x
    selectDrag.y2 = world.y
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
    return
  }
  if (paintDrag.active) {
    paintDrag.active = false
    paintDrag.lastKey = ''
    try {
      e.currentTarget.releasePointerCapture?.(e.pointerId)
    } catch {
      /* ignore */
    }
    return
  }
  if (selectDrag.active) {
    selectDrag.active = false
    finalizeSelectRect()
    selectDrag.x1 = selectDrag.y1 = selectDrag.x2 = selectDrag.y2 = null
    try {
      e.currentTarget.releasePointerCapture?.(e.pointerId)
    } catch {
      /* ignore */
    }
  }
}

function onContextMenu(e) {
  e.preventDefault()
}

function isEditableTarget(target) {
  if (!target || !(target instanceof Element)) return false
  return Boolean(
    target.closest(
      'input, textarea, select, [contenteditable=""], [contenteditable="true"]',
    ),
  )
}

function canvasHasFocus() {
  const svg = svgRef.value
  if (!svg) return false
  const active = document.activeElement
  return active === svg || svg.contains(active)
}

function onKeyDown(e) {
  if (e.code === 'Space') spaceDown.value = true
  if (e.key === 'Delete' || e.key === 'Backspace') {
    if (isEditableTarget(e.target) && !canvasHasFocus()) return
    if (selectedCellKeys.value.size || selectedFurnitureIds.value.size) {
      e.preventDefault()
      deleteSelected()
    }
  }
  if (e.key === 'Escape') {
    clearSelection()
    closeContextMenu()
  }
}

function onKeyUp(e) {
  if (e.code === 'Space') spaceDown.value = false
}

function onWrapClick() {
  closeContextMenu()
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

const cellRects = computed(() => {
  const g = gridSize.value
  return cells.value.map((c) => ({
    key: cellKey(c.x, c.y),
    x: c.x * g * SCALE,
    y: c.y * g * SCALE,
    w: g * SCALE,
    h: g * SCALE,
    fill: roomColor(c.roomId),
    selected: selectedCellKeys.value.has(cellKey(c.x, c.y)),
  }))
})

const roomLabels = computed(() => {
  const g = gridSize.value
  const byRoom = new Map()
  for (const c of cells.value) {
    if (!byRoom.has(c.roomId)) byRoom.set(c.roomId, [])
    byRoom.get(c.roomId).push(c)
  }
  const labels = []
  for (const room of props.rooms) {
    const list = byRoom.get(room.id)
    if (!list?.length) continue
    let sx = 0
    let sy = 0
    for (const c of list) {
      sx += (c.x + 0.5) * g
      sy += (c.y + 0.5) * g
    }
    labels.push({
      id: room.id,
      x: (sx / list.length) * SCALE,
      y: (sy / list.length) * SCALE,
      name: room.name,
    })
  }
  return labels
})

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
  <div class="hd-canvas-wrap" @click="onWrapClick">
    <svg
      ref="svgRef"
      class="hd-canvas"
      :class="{ 'is-select-mode': tool === 'select', 'is-edit-mode': tool === 'paint' || tool === 'door' || tool === 'erase' }"
      tabindex="0"
      :viewBox="viewBox"
      role="img"
      aria-label="户型画布"
      @wheel.prevent="onWheel"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointerleave="onPointerUp"
      @contextmenu="onContextMenu"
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

      <g class="hd-cells">
        <rect
          v-for="cr in cellRects"
          :key="cr.key"
          :x="cr.x"
          :y="cr.y"
          :width="cr.w"
          :height="cr.h"
          :fill="cr.fill"
          :class="{ 'is-selected': cr.selected }"
        />
      </g>

      <g class="hd-room-labels">
        <text v-for="lb in roomLabels" :key="'lbl-' + lb.id" :x="lb.x" :y="lb.y" class="hd-room-label">
          {{ lb.name }}
        </text>
      </g>

      <g class="hd-openings">
        <circle
          v-for="d in doors"
          :key="'d-' + (d.id || d.x)"
          :cx="(d.x ?? (d.x1 + d.x2) / 2) * SCALE"
          :cy="(d.y ?? (d.y1 + d.y2) / 2) * SCALE"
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
          :class="{
            'is-selected': selectedFurnitureIds.has(f.id),
            'is-locked': f.locked,
          }"
        />
      </g>

      <rect
        v-if="selectDrag.active && selectDrag.x1 != null"
        :x="Math.min(selectDrag.x1, selectDrag.x2) * SCALE"
        :y="Math.min(selectDrag.y1, selectDrag.y2) * SCALE"
        :width="Math.abs(selectDrag.x2 - selectDrag.x1) * SCALE"
        :height="Math.abs(selectDrag.y2 - selectDrag.y1) * SCALE"
        class="hd-select-rect"
      />
    </svg>

    <div
      v-if="contextMenu.open"
      class="hd-ctx-menu"
      :style="{ left: contextMenu.x + 'px', top: contextMenu.y + 'px' }"
      @click.stop
    >
      <button
        type="button"
        :disabled="!selectedCellKeys.size && !selectedFurnitureIds.size"
        @click="
          deleteSelected();
          closeContextMenu();
        "
      >
        删除
      </button>
    </div>
  </div>
</template>

<style scoped>
.hd-canvas-wrap {
  position: relative;
  flex: 0 0 620px;
  min-height: 620px;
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
  min-height: 280px;
  touch-action: none;
  cursor: default;
}

.hd-canvas.is-edit-mode {
  cursor: crosshair;
}

.hd-canvas-bg {
  fill: #14161c;
}

.hd-grid line {
  stroke: #232733;
  stroke-width: 1;
}

.hd-cells rect {
  stroke: transparent;
  stroke-width: 1;
}

.hd-cells rect.is-selected {
  stroke: var(--hd-accent, #6d5dfc);
  stroke-width: 2;
}

.hd-select-rect {
  fill: color-mix(in srgb, var(--hd-accent, #6d5dfc) 12%, transparent);
  stroke: var(--hd-accent-hover, #a99dff);
  stroke-width: 1;
  stroke-dasharray: 4 3;
  pointer-events: none;
}

.hd-room-label {
  fill: #c9c4ff;
  font-size: 11px;
  text-anchor: middle;
  dominant-baseline: middle;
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

.hd-ctx-menu {
  position: fixed;
  z-index: 50;
  min-width: 88px;
  padding: 4px;
  border-radius: 8px;
  border: 1px solid var(--hd-border, #2a2d36);
  background: #1a1c24;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
}

.hd-ctx-menu button {
  display: block;
  width: 100%;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: #e8ecf5;
  font-size: 13px;
  padding: 6px 10px;
  text-align: left;
  cursor: pointer;
}

.hd-ctx-menu button:hover:not(:disabled) {
  background: color-mix(in srgb, var(--hd-accent, #6d5dfc) 22%, #1a1c24);
}

.hd-ctx-menu button:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
</style>
