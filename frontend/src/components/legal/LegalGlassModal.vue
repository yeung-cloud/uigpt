<script setup>
import { computed, ref, watch } from 'vue'
import { LEGAL_DOCUMENTS } from '../../content/legalDocuments'

const props = defineProps({
  open: { type: Boolean, default: false },
  kind: { type: String, default: null },
})
const emit = defineEmits(['update:open'])
const dialog = ref(null)
const doc = computed(() => props.kind === 'privacy' ? LEGAL_DOCUMENTS.privacy : LEGAL_DOCUMENTS.terms)

watch([() => props.open, dialog], ([open, element]) => {
  if (!element) return
  if (open && !element.open) element.showModal()
  if (!open && element.open) element.close()
}, { flush: 'post' })
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="legal-dialog" :aria-label="doc.title" @close="emit('update:open', false)" @click.self="dialog.close()">
      <div class="legal-panel">
        <header class="legal-head">
          <h2>{{ doc.title }}</h2>
          <button type="button" autofocus @click="dialog.close()">关闭</button>
        </header>
        <div class="legal-body" tabindex="0">
          <p v-for="(paragraph, index) in doc.sections" :key="index">{{ paragraph }}</p>
        </div>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.legal-dialog {
  box-sizing: border-box;
  width: min(530px, calc(100% - 32px));
  max-height: min(80dvh, 650px);
  padding: 0;
  margin: auto;
  overflow: hidden;
  background: #fff;
  color: #202632;
  border: 1px solid #bac3d2;
  border-radius: 9px;
}
.legal-dialog::backdrop { background: rgb(22 33 57 / 46%); }
.legal-panel { display: flex; flex-direction: column; max-height: min(calc(80dvh - 2px), 648px); }
.legal-head {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 16px 20px; border-bottom: 1px solid #d9dfe7;
}
.legal-head h2 { margin: 0; font-size: 20px; line-height: 1.4; color: #1b2029; }
.legal-head button { border: 0; border-radius: 4px; padding: 6px 8px; background: transparent; color: #002fa7; font: inherit; cursor: pointer; }
.legal-body { overflow: auto; padding: 6px 20px 14px; font-size: 14px; line-height: 1.75; color: #424c5e; }
.legal-dialog :focus-visible { outline: 2px solid #002fa7; outline-offset: -2px; }
</style>
