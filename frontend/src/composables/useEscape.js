import { onMounted, onBeforeUnmount } from 'vue'

// Register an Escape-key handler for the lifetime of the calling component.
// The handler should close its top-most open modal and return true; returning
// anything else lets the key fall through to handlers registered earlier
// (e.g. the sidebar beneath a view). Most recently mounted handler runs first.

const stack = []

function onKey(e) {
  if (e.key !== 'Escape' || e.defaultPrevented) return
  for (let i = stack.length - 1; i >= 0; i--) {
    if (stack[i]() === true) { e.preventDefault(); return }
  }
}

export function useEscape(handler) {
  onMounted(() => {
    if (!stack.length) window.addEventListener('keydown', onKey)
    stack.push(handler)
  })
  onBeforeUnmount(() => {
    const i = stack.indexOf(handler)
    if (i !== -1) stack.splice(i, 1)
    if (!stack.length) window.removeEventListener('keydown', onKey)
  })
}
