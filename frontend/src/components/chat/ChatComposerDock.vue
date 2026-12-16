<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import ChatDockSwitch from './ChatDockSwitch.vue'
import ChatFastFreeformModelSelect from './ChatFastFreeformModelSelect.vue'
import { INSUFFICIENT_POINTS_TOOLTIP_ZH } from '../../constants/pointCosts'

const props = defineProps({
  sending: Boolean,
  inputPlaceholder: { type: String, default: '输入你的问题…' },
  maxChars: { type: Number, default: 6000 },
  isStreaming: Boolean,
  showFastFreeformModelPicker: Boolean,
  insufficientPointsForSend: Boolean,
})

const emit = defineEmits(['send', 'keydown', 'stop'])
const input = defineModel({ type: String, required: true })
const attachments = defineModel('attachments', { type: Array, default: () => [] })
const fastFreeformModelId = defineModel('fastFreeformModelId', { type: String, required: true })
const freeformDeepReasoning = defineModel('freeformDeepReasoning', { type: Boolean, required: true })
const textarea = ref(null)
const fileInput = ref(null)
const dragDepth = ref(0)
const sendDisabled = computed(() =>
  !props.isStreaming && (props.sending || !input.value.trim() || props.insufficientPointsForSend),
)

function fitText() {
  const el = textarea.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.min(el.scrollHeight, 146) + 'px'
}

function addFiles(files) {
  if (props.sending) return
  const previews = Array.from(files || []).filter((file) => file.type.startsWith('image/'))
    .map((file) => ({ name: file.name, url: URL.createObjectURL(file) }))
  attachments.value = [...attachments.value, ...previews]
}

function removeFile(index) {
  const url = attachments.value[index]?.url
  if (url?.startsWith('blob:')) URL.revokeObjectURL(url)
  attachments.value = attachments.value.filter((_, i) => i !== index)
}

function onPick(event) {
  addFiles(event.target.files)
  event.target.value = ''
}

function onDrop(event) {
  dragDepth.value = 0
  addFiles(event.dataTransfer?.files)
}

watch(input, () => nextTick(fitText))
onMounted(fitText)
defineExpose({ focus: () => textarea.value?.focus() })
</script>

<template>
  <div class="dock" :class="{ 'dock--drop': dragDepth > 0 }"
    @dragenter.prevent="dragDepth++" @dragleave.prevent="dragDepth = Math.max(0, dragDepth - 1)"
    @dragover.prevent @drop.prevent="onDrop">
    <input ref="fileInput" type="file" accept="image/*" hidden multiple @change="onPick" />
    <ul v-if="attachments.length" class="dock-attachments" aria-label="已添加的参考图">
      <li v-for="(attachment, index) in attachments" :key="attachment.url">
        <img :src="attachment.url" :alt="attachment.name" width="54" height="54" />
        <button type="button" :disabled="sending" :aria-label="'移除图片 ' + attachment.name" @click="removeFile(index)">×</button>
      </li>
    </ul>
    <textarea ref="textarea" v-model="input" aria-label="对话内容" :placeholder="inputPlaceholder"
      :disabled="sending" :maxlength="maxChars" rows="2" @keydown="emit('keydown', $event)" />
    <div class="dock-toolbar">
      <button type="button" class="dock-attach" :disabled="sending" aria-label="上传参考图"
        :title="showFastFreeformModelPicker ? '上传参考图' : '上传参考图，登录后可识图'" @click="fileInput?.click()">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path d="m20.5 11.5-8.8 8.8a5.5 5.5 0 0 1-7.8-7.8l9-9a3.7 3.7 0 0 1 5.2 5.2l-9.2 9.2a1.8 1.8 0 0 1-2.5-2.6L15 6.7" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>
        <span>参考图</span>
      </button>
      <ChatFastFreeformModelSelect v-if="showFastFreeformModelPicker" v-model="fastFreeformModelId" :disabled="sending" />
      <ChatDockSwitch v-if="showFastFreeformModelPicker" v-model="freeformDeepReasoning" label="深度推理" :disabled="sending" />
      <span class="dock-spacer" />
      <span v-if="input.length" class="dock-counter" :class="{ 'dock-counter--limit': input.length >= maxChars }">
        {{ input.length }} / {{ maxChars }}
      </span>
      <button type="button" class="dock-send" :disabled="sendDisabled"
        :aria-label="isStreaming ? '停止生成' : '发送'"
        :title="insufficientPointsForSend && !isStreaming ? INSUFFICIENT_POINTS_TOOLTIP_ZH : undefined"
        @click="isStreaming ? emit('stop') : emit('send')">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <rect v-if="isStreaming" x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />
          <path v-else d="M12 19V5m-6 6 6-6 6 6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
    </div>
    <div v-if="insufficientPointsForSend" class="dock-warning" role="status">{{ INSUFFICIENT_POINTS_TOOLTIP_ZH }}</div>
  </div>
</template>

<style scoped>
.dock { padding: 15px 16px 12px; border: 1px solid #bdc2cd; border-radius: 12px; background: white; transition: border-color .15s; }
.dock:focus-within, .dock--drop { border-color: var(--accent); box-shadow: 0 0 0 2px #edf1ff; }
.dock--drop { background: var(--accent-dim); }
.dock textarea { display: block; width: 100%; min-height: 58px; padding: 0 2px; border: 0; background: transparent; color: var(--text); outline: 0; resize: none; font-size: 16px; line-height: 1.55; }
.dock textarea::placeholder { color: var(--text-muted); }
.dock-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.dock-attach, .dock-send { display: inline-flex; justify-content: center; align-items: center; flex: none; cursor: pointer; }
.dock-attach { gap: 5px; min-height: 32px; padding: 3px 9px; border: 1px solid var(--stroke); border-radius: 6px; background: white; color: var(--text); font-size: 13px; }
.dock-attach:hover { background: var(--chat-btn-bg); }
.dock-spacer { flex: 1; }
.dock-send { width: 38px; height: 38px; border: 0; border-radius: 8px; background: var(--accent); color: white; }
.dock-send:hover:enabled { background: #002377; }
.dock-send:disabled { color: #616d87; background: #e1e6f1; cursor: default; }
.dock-counter { color: var(--text-muted); font-size: 11px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.dock-counter--limit, .dock-warning { color: var(--danger); }
.dock-warning { margin: 6px 0 0; font-size: 12px; }
.dock-attachments { display: flex; flex-wrap: wrap; gap: 12px; margin: 0 0 12px; padding: 0; list-style: none; }
.dock-attachments li { position: relative; }
.dock-attachments img { display: block; height: 54px; object-fit: cover; border: 1px solid var(--stroke); border-radius: 5px; }
.dock-attachments button { position: absolute; top: -6px; right: -6px; display: grid; place-items: center; padding: 0; width: 20px; height: 20px; border: 0; border-radius: 50%; background: #303743; color: white; cursor: pointer; }
@media (max-width: 600px) {
  .dock { padding: 12px 10px 10px; }
  .dock-toolbar { gap: 5px; }
  .dock-counter { display: none; }
  .dock-attach { padding-inline: 7px; }
  .dock-send { width: 34px; height: 34px; }
}
@media (max-width: 365px) {
  .dock-attach span { display: none; }
}
</style>
