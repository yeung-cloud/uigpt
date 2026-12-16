<script setup>
import { computed } from 'vue'
import { FAST_FREEFORM_MODEL_FAMILIES, labelForFastFreeformFamily } from '../../constants/fastFreeformModels'

const model = defineModel({ type: String, required: true })
defineProps({ disabled: Boolean })
const currentLabel = computed(() => labelForFastFreeformFamily(model.value))
</script>

<template>
  <label class="model-select">
    <span aria-hidden="true">{{ currentLabel }}</span>
    <svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="m4 6 4 4 4-4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
    </svg>
    <select v-model="model" :disabled="disabled" aria-label="模型系列">
      <option v-for="family in FAST_FREEFORM_MODEL_FAMILIES" :key="family.id" :value="family.id">
        {{ family.label }} · {{ family.hint }}
      </option>
    </select>
  </label>
</template>

<style scoped>
.model-select { position: relative; min-height: 32px; display: inline-flex; align-items: center; gap: 6px; padding: 2px 9px; border: 1px solid var(--stroke); border-radius: 6px; color: var(--text); font-size: 13px; font-weight: 600; }
.model-select:hover { background: var(--chat-btn-bg); }
.model-select:focus-within { outline: 2px solid var(--accent); outline-offset: 2px; }
.model-select select { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: pointer; }
</style>
