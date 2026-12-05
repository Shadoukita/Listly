import { ref } from 'vue'
import { i18n } from '../plugins/i18n'

// One app-wide toast, rendered by <ToastHost> in App.vue.
//
//   toast(msg)                      — plain message
//   toast(msg, { tone: 'error' })   — red dot instead of accent
//   toastUndo(msg, { commit, revert })
//       Deferred action: the caller has already applied the change locally
//       (e.g. hidden the row). `commit` runs when the toast expires; Undo calls
//       `revert` instead. If commit fails, `revert` runs and the error is shown.
//
// Showing a new toast while an undo is pending commits the pending one right
// away (the Gmail model), so an action is never silently dropped.

export const toastState = ref(null)   // { id, message, tone, actionLabel, onAction }

let seq     = 0
let timer   = null
const pending = new Set()             // deferred entries not yet committed/reverted

function _show(entry, duration, onExpire) {
  clearTimeout(timer)
  toastState.value = entry
  timer = setTimeout(() => {
    if (toastState.value?.id === entry.id) toastState.value = null
    onExpire?.()
  }, duration)
}

async function _commit(entry) {
  if (entry.done) return
  entry.done = true
  pending.delete(entry)
  try {
    await entry.commit()
  } catch (e) {
    try { entry.revert?.() } catch (_) {}
    toast(e?.message || i18n.global.t('global.error'), { tone: 'error' })
  }
}

/** Commit every pending deferred action now (e.g. before the page unloads). */
export function flushPending() {
  for (const entry of [...pending]) _commit(entry)
}

export function dismissToast() {
  clearTimeout(timer)
  toastState.value = null
}

export function toast(message, { tone = 'info', duration, actionLabel, onAction } = {}) {
  if (!message) return
  flushPending()
  const id = ++seq
  _show(
    { id, message, tone, actionLabel, onAction },
    duration ?? (tone === 'error' ? 4500 : 2800),
  )
}

export function toastUndo(message, { commit, revert, undoLabel, duration = 5000 }) {
  flushPending()
  const id = ++seq
  const entry = { id, commit, revert, done: false }
  pending.add(entry)
  _show(
    {
      id, message, tone: 'info',
      actionLabel: undoLabel || i18n.global.t('global.undo'),
      onAction: () => {
        if (entry.done) return
        entry.done = true
        pending.delete(entry)
        try { revert?.() } catch (_) {}
        dismissToast()
      },
    },
    duration,
    () => _commit(entry),
  )
}

export function useToast() {
  return { toast, toastUndo, dismissToast, flushPending }
}

// Closing the tab mid-undo window should still apply the deletion.
if (typeof window !== 'undefined') {
  window.addEventListener('pagehide', flushPending)
}
