<template>
  <Teleport to="body">
    <Transition name="toast">
      <div
        v-if="toastState"
        :key="toastState.id"
        class="toast"
        :class="'tone-' + toastState.tone"
        role="status"
        aria-live="polite"
      >
        <span class="toast-dot" />
        <span class="toast-msg">{{ toastState.message }}</span>
        <button
          v-if="toastState.actionLabel"
          class="toast-action"
          @click="toastState.onAction?.()"
        >{{ toastState.actionLabel }}</button>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup>
import { toastState } from '../composables/useToast'
</script>

<style scoped>
.toast {
  position: fixed;
  left: 50%; bottom: 28px;
  transform: translateX(-50%);
  z-index: 1000;
  display: flex; align-items: center; gap: 10px;
  max-width: calc(100vw - 32px);
  padding: 9px 10px 9px 16px;
  background: var(--surface-hi);
  border: 1px solid var(--border-hi);
  border-radius: 12px;
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.45);
  font-size: 13px; font-weight: 500; color: var(--text);
}
.toast-dot {
  width: 8px; height: 8px; border-radius: 50%;
  background: var(--accent); flex-shrink: 0;
}
.tone-error .toast-dot { background: var(--danger); }
.toast-msg { min-width: 0; overflow-wrap: anywhere; padding-right: 6px; }
.toast-action {
  flex-shrink: 0;
  padding: 5px 10px; border-radius: 8px;
  font-size: 12px; font-weight: 600; font-family: var(--font-sans);
  color: var(--accent); background: var(--accent-dim);
  cursor: pointer; transition: filter 0.15s;
}
.toast-action:hover { filter: brightness(1.15); }

.toast-enter-active, .toast-leave-active { transition: opacity 0.2s, transform 0.2s; }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translateX(-50%) translateY(8px); }

@media (max-width: 600px) {
  .toast { bottom: 16px; }
}
</style>
