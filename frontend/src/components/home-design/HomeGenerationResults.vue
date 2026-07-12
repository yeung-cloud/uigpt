<script setup>
import { computed } from 'vue'

const props = defineProps({
  job: { type: Object, default: null },
  rooms: { type: Array, default: () => [] },
  selectedItemId: { type: [Number, String], default: null },
})

const emit = defineEmits(['cancel', 'select-current', 'strict-edit', 'download'])

const statusLabel = computed(() => {
  const s = props.job?.status
  if (!s) return '暂无任务'
  const map = {
    QUEUED: '排队中',
    RUNNING: '生成中',
    COMPLETED: '已完成',
    FAILED: '失败',
    CANCELLED: '已取消',
  }
  return map[s] || s
})

const canCancel = computed(() => {
  const s = props.job?.status
  return s === 'QUEUED' || s === 'RUNNING'
})

const items = computed(() => (Array.isArray(props.job?.items) ? props.job.items : []))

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
    FAILED: '失败',
    CANCELLED: '取消',
    REFUNDED: '已退款',
  }
  return map[s] || s || '—'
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
        <button
          type="button"
          class="hd-btn"
          :disabled="!canCancel"
          @click="emit('cancel')"
        >
          取消任务
        </button>
        <button type="button" class="hd-btn" :disabled="!job" @click="emit('download')">
          下载 ZIP
        </button>
      </div>
    </header>

    <p v-if="!job" class="hd-muted">提交生成后将在此轮询展示各房间效果图。</p>

    <div v-else class="hd-result-grid">
      <article
        v-for="item in items"
        :key="item.id"
        class="hd-card"
        :class="{ selected: selectedItemId === item.id || item.selectedCurrent }"
      >
        <div class="hd-card-meta">
          <strong>{{ roomName(item.roomId) }}</strong>
          <span>{{ itemStatusZh(item.status) }} · {{ item.pointsCost }} 积分</span>
        </div>
        <div class="hd-card-preview">
          <img v-if="item.imageUrl" :src="item.imageUrl" alt="" />
          <div v-else class="hd-card-empty">
            {{ item.errorMessage || '等待出图…' }}
          </div>
        </div>
        <div class="hd-card-actions">
          <button
            type="button"
            class="hd-btn small"
            :disabled="!item.imageUrl"
            @click="emit('select-current', item.id)"
          >
            设为当前
          </button>
          <button
            type="button"
            class="hd-btn small ghost"
            :disabled="!item.imageUrl"
            @click="emit('strict-edit', item)"
          >
            严格保真编辑
          </button>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped>
.hd-results {
  margin-top: 12px;
  padding: 14px;
  border-radius: 12px;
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

.hd-result-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 12px;
}

.hd-card {
  border-radius: 10px;
  border: 1px solid #2a2d36;
  background: #12141a;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.hd-card.selected {
  border-color: var(--hd-accent, #6d5dfc);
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
  border-radius: 8px;
  overflow: hidden;
  background: #0e1015;
}

.hd-card-preview img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.hd-card-empty {
  height: 100%;
  display: grid;
  place-items: center;
  padding: 8px;
  text-align: center;
  font-size: 12px;
  color: #8b93a7;
}

.hd-card-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.hd-btn {
  border-radius: 8px;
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
</style>
