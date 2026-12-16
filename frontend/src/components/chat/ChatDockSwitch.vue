<script setup>
/**
 * 输入栏工具条：深度推理等二元开关（胶囊轨道 + 滑块）。
 */
const props = defineProps({
  modelValue: { type: Boolean, required: true },
  disabled: { type: Boolean, default: false },
  label: { type: String, default: '' },
})

const emit = defineEmits(['update:modelValue'])

function handleToggle() {
  if (props.disabled) return
  emit('update:modelValue', !props.modelValue)
}
</script>

<template>
  <button
    type="button"
    class="dock-switch"
    role="switch"
    :aria-checked="modelValue"
    :aria-label="label || undefined"
    :disabled="disabled"
    @click="handleToggle"
  >
    <span class="dock-switch-track" aria-hidden="true">
      <span class="dock-switch-thumb" />
    </span>
    <span v-if="label" class="dock-switch-label">{{ label }}</span>
  </button>
</template>

<style scoped>
.dock-switch { display: inline-flex; align-items: center; gap: 6px; min-height: 32px; padding: 2px; border: 0; background: transparent; color: var(--text-muted); font-size: 12px; cursor: pointer; }
.dock-switch:disabled { opacity: .55; }
.dock-switch-track { display: flex; align-items: center; width: 27px; height: 16px; padding: 2px; border-radius: 12px; background: #7e8591; }
.dock-switch-thumb { width: 12px; height: 12px; border-radius: 50%; background: white; transition: transform .15s; }
.dock-switch[aria-checked='true'] { color: var(--accent); }
.dock-switch[aria-checked='true'] .dock-switch-track { background: var(--accent); }
.dock-switch[aria-checked='true'] .dock-switch-thumb { transform: translateX(11px); }
</style>
