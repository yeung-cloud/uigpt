<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({
  job: { type: Object, default: null },
  /** 项目全部生成项（含历史编辑） */
  historyItems: { type: Array, default: () => [] },
  rooms: { type: Array, default: () => [] },
  selectedItemId: { type: [Number, String], default: null },
  editing: { type: Boolean, default: false },
})

const emit = defineEmits([
  'cancel',
  'select-current',
  'select-item',
  'strict-edit',
  'download',
  'download-item',
])

const editPrompt = ref('')

watch(
  () => props.selectedItemId,
  () => {
    editPrompt.value = ''
  },
)

const statusLabel = computed(() => {
  const s = props.job?.status
  if (!s) return '暂无进行中任务'
  const map = {
    QUEUED: '排队中',
    RUNNING: '生成中',
    COMPLETED: '已完成',
    SUCCEEDED: '已完成',
    FAILED: '失败',
    CANCELLED: '已取消',
  }
  return map[s] || s
})

const canCancel = computed(() => {
  const items = Array.isArray(props.job?.items) ? props.job.items : []
  return items.some((i) => i.status === 'QUEUED')
})

const jobItems = computed(() => (Array.isArray(props.job?.items) ? props.job.items : []))

/** 成功图历史：优先 historyItems，否则当前任务成功项 */
const galleryItems = computed(() => {
  const hist = Array.isArray(props.historyItems) ? props.historyItems : []
  const source = hist.length ? hist : jobItems.value
  return source.filter((i) => i.status === 'SUCCEEDED' && i.imageUrl)
})

const selectedItem = computed(
  () =>
    galleryItems.value.find((i) => i.id === props.selectedItemId) ||
    jobItems.value.find((i) => i.id === props.selectedItemId) ||
    null,
)

function roomName(roomId) {
  if (roomId == null) return '鸟瞰'
  const r = props.rooms.find((x) => x.id === roomId)
  return r?.name || `房间 ${roomId}`
}

function itemStatusZh(s) {
  const map = {
    QUEUED: '排队',
    RUNNING: '进行中',
    SUCCEEDED: '成功',
    COMPLETED: '完成',
    FAILED: '失败',
    CANCELLED: '取消',
    REFUNDED: '已退款',
  }
  return map[s] || s || '—'
}

function submitStrictEdit() {
  const text = editPrompt.value.trim()
  if (!text || !props.selectedItemId) return
  emit('strict-edit', { itemId: props.selectedItemId, prompt: text })
}
</script>

<template>
  <section class="hd-results">
    <header class="hd-results-head">
      <div>
        <h2>生成结果</h2>
        <p class="hd-muted">任务状态：{{ statusLabel }}</p>
      </div>
      <div class="hd-results-actions">
        <button type="button" class="hd-btn" :disabled="!canCancel" @click="emit('cancel')">
          取消未开始项
        </button>
        <button type="button" class="hd-btn" :disabled="!galleryItems.length" @click="emit('download')">
          下载 ZIP
        </button>
      </div>
    </header>

    <div v-if="jobItems.length" class="hd-job-strip">
      <article v-for="item in jobItems" :key="'job-' + item.id" class="hd-status-chip">
        <strong>{{ roomName(item.roomId) }}</strong>
        <span>{{ itemStatusZh(item.status) }} · {{ item.pointsCost }} 积分</span>
        <span v-if="item.errorMessage" class="hd-err">{{ item.errorMessage }}</span>
      </article>
    </div>

    <p v-if="!galleryItems.length && !job" class="hd-muted">
      提交生成后将在此轮询展示各房间效果图；成功图可点选后做严格保真编辑。
    </p>

    <div v-if="galleryItems.length" class="hd-result-grid">
      <article
        v-for="item in galleryItems"
        :key="item.id"
        class="hd-card"
        :class="{
          selected: selectedItemId === item.id,
          current: item.selectedCurrent,
        }"
        role="button"
        tabindex="0"
        :aria-label="`选择 ${roomName(item.roomId)} 生成图`"
        @click="emit('select-item', item.id)"
        @keydown.enter="emit('select-item', item.id)"
      >
        <div class="hd-card-meta">
          <strong>{{ roomName(item.roomId) }}</strong>
          <span>{{ item.selectedCurrent ? '当前采用' : '历史' }}</span>
        </div>
        <div class="hd-card-preview">
          <img :src="item.imageUrl" alt="" />
        </div>
        <div class="hd-card-actions" @click.stop>
          <button
            type="button"
            class="hd-btn small"
            :disabled="item.selectedCurrent"
            @click="emit('select-current', item.id)"
          >
            设为当前
          </button>
          <button type="button" class="hd-btn small ghost" @click="emit('download-item', item)">
            下载
          </button>
        </div>
      </article>
    </div>

    <div v-if="selectedItem" class="hd-edit-bar">
      <p class="hd-edit-hint">
        正在严格保真编辑：{{ roomName(selectedItem.roomId) }}（不反写房间配置，需手动设为当前采用）
      </p>
      <div class="hd-edit-row">
        <input
          v-model="editPrompt"
          type="text"
          maxlength="2000"
          placeholder="只写要改的细节，例如：把窗帘改成米色亚麻"
          :disabled="editing"
          @keydown.enter.prevent="submitStrictEdit"
        />
        <button
          type="button"
          class="hd-btn primary"
          :disabled="editing || !editPrompt.trim()"
          @click="submitStrictEdit"
        >
          {{ editing ? '编辑中…' : '严格保真编辑' }}
        </button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.hd-results {
  margin-top: 12px;
  padding: 14px;
  border-radius: 14px;
  border: 1px solid var(--hd-border, #2a2d36);
  background: #16181f;
}

.hd-results-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 12px;
}

.hd-results-head h2 {
  margin: 0;
  font-size: 15px;
  color: #e8ecf5;
}

.hd-muted {
  margin: 4px 0 0;
  font-size: 12px;
  color: #8b93a7;
}

.hd-results-actions {
  display: flex;
  gap: 8px;
}

.hd-job-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}

.hd-status-chip {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid #2a2d36;
  background: #12141a;
  font-size: 12px;
  color: #9aa3b2;
  min-width: 120px;
}

.hd-status-chip strong {
  color: #e8ecf5;
  font-size: 13px;
}

.hd-err {
  color: #f07178;
}

.hd-result-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 12px;
}

.hd-card {
  border-radius: 12px;
  border: 1px solid #2a2d36;
  background: #12141a;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  cursor: pointer;
  outline: none;
}

.hd-card:focus-visible {
  box-shadow: 0 0 0 2px var(--hd-accent, #6d5dfc);
}

.hd-card.selected {
  border-color: var(--hd-accent, #6d5dfc);
}

.hd-card.current {
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--hd-accent, #6d5dfc) 55%, transparent);
}

.hd-card-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 12px;
  color: #9aa3b2;
}

.hd-card-meta strong {
  color: #e8ecf5;
  font-size: 13px;
}

.hd-card-preview {
  aspect-ratio: 4 / 3;
  border-radius: 10px;
  overflow: hidden;
  background: #0e1015;
}

.hd-card-preview img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.hd-card-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.hd-edit-bar {
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid #2a2d36;
}

.hd-edit-hint {
  margin: 0 0 8px;
  font-size: 12px;
  color: var(--hd-accent-hover, #a99dff);
}

.hd-edit-row {
  display: flex;
  gap: 8px;
}

.hd-edit-row input {
  flex: 1;
  border-radius: 10px;
  border: 1px solid #2a2d36;
  background: #12141a;
  color: #e8ecf5;
  padding: 10px 12px;
  font-size: 13px;
}

.hd-edit-row input:focus-visible {
  outline: 2px solid var(--hd-accent, #6d5dfc);
  outline-offset: 1px;
}

.hd-btn {
  border-radius: 10px;
  border: 1px solid #2a2d36;
  background: #1e2130;
  color: #e8ecf5;
  font-size: 13px;
  padding: 8px 12px;
  cursor: pointer;
}

.hd-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.hd-btn.small {
  font-size: 12px;
  padding: 5px 8px;
}

.hd-btn.ghost {
  background: transparent;
}

.hd-btn.primary {
  background: var(--hd-accent, #6d5dfc);
  border-color: transparent;
  white-space: nowrap;
}

.hd-btn.primary:hover:not(:disabled) {
  background: var(--hd-accent-hover, #a99dff);
  color: #12141a;
}

@media (max-width: 640px) {
  .hd-edit-row {
    flex-direction: column;
  }
}
</style>
