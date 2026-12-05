<template>
  <div class="item-row">
    <!-- Checkbox -->
    <button class="item-cb" :class="{ checked: item.checked }" @click="$emit('toggle', item)" :aria-label="item.checked ? $t('shopping.uncheck', { name: item.name }) : $t('shopping.check', { name: item.name })">
      <AppIcon v-if="item.checked" :d="I.check" :size="14" :sw="3" />
    </button>

    <!-- Name + qty — tap to edit inline (Enter saves, Esc cancels) -->
    <div v-if="editing" ref="editBox" class="item-body editing" @focusout="onFocusOut">
      <input
        ref="nameInput"
        v-model="draftName"
        class="edit-input edit-name"
        :aria-label="$t('shopping.itemName')"
        @keydown.enter.prevent="save"
        @keydown.esc.stop.prevent="cancel"
      />
      <input
        v-model="draftQty"
        class="edit-input edit-qty"
        :aria-label="$t('shopping.quantity')"
        :placeholder="$t('shopping.qtyPlaceholder')"
        @keydown.enter.prevent="save"
        @keydown.esc.stop.prevent="cancel"
      />
    </div>
    <button
      v-else
      class="item-body"
      :title="$t('shopping.editHint')"
      @click="startEdit"
    >
      <span class="item-name" :class="{ checked: item.checked }">{{ item.name }}</span>
      <span v-if="item.quantity && item.quantity !== '1'" class="item-qty">
        {{ item.quantity }}{{ /^\d+$/.test(item.quantity) ? '×' : '' }}
      </span>
    </button>

    <!-- Attribution -->
    <div class="item-meta">
      <Avatar
        :name="item.checked ? (item.checked_by_name || '?') : (item.added_by_name || '?')"
        :src="item.checked ? (item.checked_by_profile_image || '') : (item.added_by_profile_image || '')"
        :color="byColor"
        :size="18"
      />
      <span class="item-meta-text">
        {{ item.checked ? $t('shopping.checkedBy', { name: item.checked_by_name || '' }) : $t('shopping.addedBy', { name: item.added_by_name || '' }) }}
      </span>
    </div>

    <span class="item-time">{{ formatTime(item.checked ? item.checked_at : item.created_at) }}</span>

    <!-- Delete -->
    <button class="item-del" @click="$emit('remove', item)" :aria-label="$t('shopping.remove', { name: item.name })">
      <AppIcon :d="I.x" :size="14" />
    </button>
  </div>
</template>

<script setup>
import { computed, ref, nextTick } from 'vue'
import { useI18n } from 'vue-i18n'
import { avatarColor } from '../stores/auth'
import Avatar from './Avatar.vue'
import AppIcon from './AppIcon.vue'
import { I } from './icons.js'

const { t } = useI18n()
const props = defineProps({ item: { type: Object, required: true } })
const emit = defineEmits(['toggle', 'remove', 'rename'])

// ── Inline edit ─────────────────────────────────────────────────────────────
const editing   = ref(false)
const draftName = ref('')
const draftQty  = ref('')
const editBox   = ref(null)
const nameInput = ref(null)

async function startEdit() {
  draftName.value = props.item.name
  draftQty.value  = props.item.quantity && props.item.quantity !== '1' ? props.item.quantity : ''
  editing.value   = true
  await nextTick()
  nameInput.value?.focus()
  nameInput.value?.select()
}

function cancel() { editing.value = false }

function save() {
  if (!editing.value) return
  editing.value = false
  const name     = draftName.value.trim()
  const quantity = draftQty.value.trim() || '1'
  if (!name) return                                   // empty name = cancel
  if (name === props.item.name && quantity === (props.item.quantity || '1')) return
  emit('rename', props.item, { name, quantity })
}

// Clicking outside the editor saves; moving focus between its two inputs doesn't.
function onFocusOut(e) {
  if (editBox.value && e.relatedTarget && editBox.value.contains(e.relatedTarget)) return
  save()
}

const byColor = computed(() =>
  props.item.checked ? avatarColor(props.item.checked_by) : avatarColor(props.item.added_by)
)

function formatTime(ts) {
  if (!ts) return ''
  const d = new Date(ts.endsWith('Z') ? ts : ts + 'Z')
  const diff = Date.now() - d.getTime()
  if (diff < 60000)   return t('shopping.justNow')
  if (diff < 3600000) return t('shopping.minutesAgo', { n: Math.floor(diff / 60000) })
  if (diff < 86400000) return t('shopping.hoursAgo', { n: Math.floor(diff / 3600000) })
  return d.toLocaleDateString(undefined, { day: '2-digit', month: '2-digit' })
}
</script>

<style scoped>
.item-row {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 12px 18px;
}

.item-cb {
  width: 22px; height: 22px; border-radius: 6px; flex-shrink: 0;
  background: transparent;
  border: 1.5px solid var(--border-hi);
  display: flex; align-items: center; justify-content: center;
  cursor: pointer; color: var(--accent-ink);
  transition: background 0.15s, border-color 0.15s;
}
.item-cb.checked { background: var(--accent); border-color: var(--accent); }

.item-body {
  flex: 1; min-width: 0;
  display: flex; align-items: baseline; gap: 10px;
  /* reset <button> look */
  background: none; border: none; padding: 0; margin: 0;
  font: inherit; color: inherit; text-align: left;
  cursor: text;
}
.item-body.editing { align-items: center; gap: 8px; cursor: auto; }
.edit-input {
  min-width: 0;
  background: var(--surface-hi);
  border: 1px solid var(--accent);
  border-radius: 8px;
  padding: 5px 9px;
  color: var(--text);
  font-family: var(--font-sans);
  font-size: 15px;
  outline: none;
}
.edit-name { flex: 1; }
.edit-qty  { width: 76px; flex-shrink: 0; font-family: var(--font-mono); font-size: 12px; }
.item-name {
  font-size: 15px; font-weight: 500; color: var(--text);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.item-name.checked {
  text-decoration: line-through;
  text-decoration-color: var(--text-mute);
  color: var(--text-mute);
}
.item-qty {
  font-family: var(--font-mono); font-size: 11px; color: var(--text-dim);
  padding: 2px 7px; border-radius: 6px; background: var(--surface-hi);
  flex-shrink: 0;
}

.item-meta {
  display: flex; align-items: center; gap: 8px; flex-shrink: 0;
}
.item-meta-text { font-size: 12px; color: var(--text-dim); white-space: nowrap; }

.item-time {
  font-family: var(--font-mono); font-size: 10px; font-weight: 500;
  letter-spacing: 0.5px; text-transform: uppercase; color: var(--text-mute);
  flex-shrink: 0;
}

.item-del {
  width: 28px; height: 28px; border-radius: 6px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  color: var(--text-mute); opacity: 0;
  cursor: pointer; transition: opacity 0.15s, background 0.15s, color 0.15s;
}
.item-row:hover .item-del,
.item-del:focus-visible { opacity: 1; }
/* Touch devices have no hover — keep the delete button visible */
@media (hover: none) {
  .item-del { opacity: 0.7; }
}
.item-del:hover { background: var(--danger-bg); color: var(--danger); opacity: 1; }

@media (max-width: 600px) {
  .item-meta { display: none; }
  .item-del { opacity: 0.6; }
}
</style>
