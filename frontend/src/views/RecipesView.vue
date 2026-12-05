<template>
  <div class="recipes-view">
    <!-- Topbar -->
    <div class="topbar">
      <div class="topbar-left">
        <div class="hh-avatar" :style="{ background: hhColor }">
          {{ (hh.current?.name || '?')[0].toUpperCase() }}
        </div>
        <div class="hh-info">
          <div class="hh-name-row">
            <span class="hh-name">{{ hh.current?.name || $t('recipes.householdFallback') }}</span>
            <Pill v-if="hh.myRole === 'owner'" tone="amber">{{ $t('household.roles.owner') }}</Pill>
            <Pill v-else-if="hh.myRole === 'admin'" tone="accent">{{ $t('household.roles.admin') }}</Pill>
          </div>
          <div class="mono">{{ $t('household.memberCount', { count: memberCount }) }}</div>
        </div>
      </div>
      <button
        v-if="recipes.allItems.length"
        class="random-btn"
        @click="openRandom"
        :title="$t('recipes.random')"
      >
        <AppIcon :d="I.shuffle" :size="14" :sw="2" /> {{ $t('recipes.random') }}
      </button>
      <router-link v-if="hh.current && !isRestricted" to="/recipes/new" class="new-btn">
        <AppIcon :d="I.plus" :size="14" :sw="2.2" /> {{ $t('recipes.newRecipe') }}
      </router-link>
    </div>

    <!-- Selection bar -->
    <Transition name="sel-bar">
      <div v-if="selecting" class="selection-bar">
        <button class="sel-close" @click="exitSelection" :title="$t('global.cancel')">
          <AppIcon :d="I.x" :size="15" />
        </button>
        <span class="sel-count">{{ $t('recipes.selected', { n: selectedIds.size }) }}</span>
        <span class="sel-spacer" />
        <button class="sel-btn" @click="selectAll">{{ $t('recipes.selectAll', { n: filtered.length }) }}</button>
        <button class="sel-delete" :disabled="!selectedIds.size || deleting" @click="deleteSelected">
          <AppIcon :d="I.trash" :size="14" />
          {{ deleting ? $t('recipes.deleting') : $t('global.delete') }}
        </button>
      </div>
    </Transition>

    <!-- Content -->
    <div class="content">
      <!-- Title row -->
      <div class="title-row">
        <div>
          <div class="mono">{{ $t('recipes.title') }} · {{ filtered.length }}{{ activeTab !== 'all' ? ' · ' + $t('recipes.totalCount', { n: recipes.allItems.length }) : '' }}</div>
          <h1 class="page-title">{{ $t('recipes.cookbook') }}</h1>
          <p class="page-sub">{{ $t('recipes.cookbookDesc') }}</p>
        </div>
      </div>

      <!-- Search -->
      <div class="search-bar">
        <AppIcon :d="I.search" :size="15" class="search-icon" />
        <input
          v-model="searchQuery"
          class="search-input"
          type="search"
          :placeholder="$t('recipes.searchPlaceholder')"
          autocomplete="off"
        />
        <button v-if="searchQuery" class="search-clear" @click="searchQuery = ''" :title="$t('global.close')">
          <AppIcon :d="I.x" :size="13" />
        </button>
      </div>

      <!-- Filters -->
      <div class="filter-bar">
        <div class="filter-group">
          <Chip :active="activeTab === 'all'"        @click="activeTab = 'all'">{{ $t('recipes.filterAll') }}</Chip>
          <Chip :active="activeTab === 'households'" @click="activeTab = 'households'">{{ $t('recipes.filterHouseholds') }}</Chip>
          <Chip :active="activeTab === 'mine'"       @click="activeTab = 'mine'">{{ $t('recipes.filterMine') }}</Chip>
          <Chip :active="activeTab === 'favorites'"  @click="activeTab = 'favorites'">
            <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" style="display:inline-block;vertical-align:-1px">
              <path :d="I.heart" :fill="activeTab === 'favorites' ? 'currentColor' : 'none'" />
            </svg>
            {{ $t('recipes.filterFavorites') }}
          </Chip>
        </div>
        <div class="divider" />
        <div class="filter-group tag-group" v-if="allTags.length">
          <AppIcon :d="I.filter" :size="14" class="filter-icon" />
          <div class="mono">{{ $t('recipes.filterTag') }}</div>
          <Chip
            v-for="tag in allTags" :key="tag"
            :active="activeTag === tag"
            @click="activeTag = activeTag === tag ? '' : tag"
          >{{ tag }}</Chip>
        </div>
        <span class="spacer" />
        <div class="sort-toggle" v-if="hasCalories">
          <div class="mono">{{ $t('recipes.sortCalories') }}</div>
          <div class="view-btns">
            <button
              class="view-btn" :class="{ active: sortBy === 'cal-asc' }"
              @click="sortBy = sortBy === 'cal-asc' ? '' : 'cal-asc'"
              :title="$t('recipes.lowestFirst')"
            >↑</button>
            <button
              class="view-btn" :class="{ active: sortBy === 'cal-desc' }"
              @click="sortBy = sortBy === 'cal-desc' ? '' : 'cal-desc'"
              :title="$t('recipes.highestFirst')"
            >↓</button>
          </div>
        </div>
        <div class="view-toggle">
          <div class="mono">{{ $t('recipes.view') }}</div>
          <div class="view-btns">
            <button class="view-btn" :class="{ active: viewMode === 'grid' }" @click="viewMode = 'grid'">
              <AppIcon :d="I.grid" :size="14" />
            </button>
            <button class="view-btn" :class="{ active: viewMode === 'list' }" @click="viewMode = 'list'">
              <AppIcon :d="I.list" :size="14" />
            </button>
          </div>
        </div>
      </div>

      <!-- Loading / Empty -->
      <div v-if="loading" class="empty-state">
        <div class="mono">{{ $t('global.loading') }}</div>
      </div>
      <div v-else-if="!hh.current" class="empty-state">
        <div class="empty-icon">
          <AppIcon :d="I.chef" :size="28" />
        </div>
        <div class="empty-title">{{ $t('recipes.noHousehold') }}</div>
        <p class="empty-sub">{{ $t('recipes.noHouseholdDesc') }}</p>
      </div>
      <div v-else-if="!filtered.length" class="empty-state">
        <div class="empty-icon">
          <AppIcon :d="searchQuery ? I.search : I.chef" :size="28" />
        </div>
        <div class="empty-title">{{ searchQuery ? $t('recipes.noSearchResults') : $t('recipes.noRecipesTitle') }}</div>
        <p class="empty-sub">{{ searchQuery ? $t('recipes.noSearchResultsDesc', { q: searchQuery }) : $t('recipes.noRecipesDesc') }}</p>
        <AppButton v-if="searchQuery" size="sm" @click="searchQuery = ''">{{ $t('recipes.clearSearch') }}</AppButton>
        <router-link v-else-if="!isRestricted" to="/recipes/new">
          <AppButton size="sm">
            <AppIcon :d="I.plus" :size="14" :sw="2.2" /> {{ $t('recipes.newRecipe') }}
          </AppButton>
        </router-link>
      </div>

        <!-- Grid -->
      <div v-else :class="viewMode === 'grid' ? 'recipe-grid' : 'recipe-list'">
        <RecipeCard
          v-for="recipe in filtered"
          :key="recipe.id"
          :recipe="recipe"
          :current-household-id="hh.current?.id"
          :selecting="selecting"
          :selected="selectedIds.has(recipe.id)"
          @open="router.push(`/recipes/${recipe.id}`)"
          @long-press="onLongPress"
          @select-toggle="toggleSelect"
        />
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useToast } from '../composables/useToast'
import { useAuthStore, avatarColor } from '../stores/auth'
import { useHouseholdStore } from '../stores/household'
import { useRecipeStore } from '../stores/recipes'
import Pill from '../components/Pill.vue'
import Chip from '../components/Chip.vue'
import AppIcon from '../components/AppIcon.vue'
import AppButton from '../components/AppButton.vue'
import { I } from '../components/icons.js'
import RecipeCard from '../components/RecipeCard.vue'

const router  = useRouter()
const { t }   = useI18n()
const { toast } = useToast()
const auth    = useAuthStore()
const hh      = useHouseholdStore()
const recipes = useRecipeStore()

const loading    = ref(true)
const activeTab  = ref('all')
const activeTag  = ref('')
const searchQuery = ref('')
const viewMode   = ref('grid')
const sortBy     = ref('')   // '' | 'cal-asc' | 'cal-desc'
const selecting  = ref(false)
const selectedIds = ref(new Set())
const deleting   = ref(false)

const hhColor = computed(() => avatarColor(hh.current?.id || 1))

// Restricted members can't create recipes (backend returns 403)
const isRestricted = computed(() => !!hh.current && hh.myRank <= hh.ROLE_RANK.restricted)

// A malformed tags_json (e.g. from an import) must not break the whole list
function parseTags(r) {
  if (!r.tags_json) return []
  try { const v = JSON.parse(r.tags_json); return Array.isArray(v) ? v : [] } catch { return [] }
}

const memberCount = computed(() => hh.current?.member_count || hh.current?.members?.length || 0)

const myHouseholdIds = computed(() => new Set(hh.households.map(h => h.id)))

const allTags = computed(() => {
  const set = new Set()
  recipes.allItems.forEach(r => {
    const tags = parseTags(r)
    tags.forEach(t => set.add(t))
  })
  return [...set]
})

const hasCalories = computed(() => recipes.allItems.some(r => r.calories != null))

const filtered = computed(() => {
  let list = recipes.allItems
  if (activeTab.value === 'households') {
    list = list.filter(r => myHouseholdIds.value.has(r.household_id))
  } else if (activeTab.value === 'mine') {
    list = list.filter(r => r.created_by === auth.user?.id)
  } else if (activeTab.value === 'favorites') {
    list = list.filter(r => r.is_favorited)
  }
  if (activeTag.value) list = list.filter(r => {
    const tags = parseTags(r)
    return tags.includes(activeTag.value)
  })
  const q = searchQuery.value.trim().toLowerCase()
  if (q) {
    list = list.filter(r => {
      if ((r.name || '').toLowerCase().includes(q)) return true
      if ((r.description || '').toLowerCase().includes(q)) return true
      const tags = parseTags(r)
      if (tags.some(t => t.toLowerCase().includes(q))) return true
      return false
    })
  }
  if (sortBy.value === 'cal-asc') {
    list = [...list].sort((a, b) => (a.calories ?? Infinity) - (b.calories ?? Infinity))
  } else if (sortBy.value === 'cal-desc') {
    list = [...list].sort((a, b) => (b.calories ?? -Infinity) - (a.calories ?? -Infinity))
  }
  return list
})

function onLongPress(recipe) {
  selecting.value = true
  selectedIds.value = new Set([recipe.id])
}

function toggleSelect(id) {
  const s = new Set(selectedIds.value)
  if (s.has(id)) s.delete(id)
  else s.add(id)
  selectedIds.value = s
}

function selectAll() {
  selectedIds.value = new Set(filtered.value.map(r => r.id))
}

function exitSelection() {
  selecting.value = false
  selectedIds.value = new Set()
}

async function deleteSelected() {
  const n = selectedIds.value.size
  if (!n || deleting.value) return
  if (!window.confirm(t('recipes.bulkDeleteConfirm', { n }, n))) return
  deleting.value = true
  try {
    const res = await recipes.bulkRemove([...selectedIds.value])
    const done = res?.deleted?.length ?? n
    toast(t('recipes.bulkDeleted', { n: done }, done))
    // Some may be skipped (e.g. no permission in that household)
    if (done < n) toast(t('recipes.bulkDeletePartial', { n: done, total: n }), { tone: 'error' })
    exitSelection()
  } catch (e) {
    toast(e.message, { tone: 'error' })
  } finally {
    deleting.value = false
  }
}

function openRandom() {
  const pool = recipes.allItems
  if (!pool.length) return
  const pick = pool[Math.floor(Math.random() * pool.length)]
  router.push(`/recipes/${pick.id}`)
}

onMounted(async () => {
  try { await recipes.loadAll() } catch (e) { toast(e.message, { tone: 'error' }) }
  loading.value = false
})
</script>

<style scoped>
.recipes-view { display: flex; flex-direction: column; min-height: 100%; }

.topbar {
  padding: 18px 32px; border-bottom: 1px solid var(--border);
  display: flex; align-items: center; gap: 14px;
}
.topbar-left { display: flex; align-items: center; gap: 12px; flex: 1; }
.hh-avatar {
  width: 30px; height: 30px; border-radius: 8px;
  display: flex; align-items: center; justify-content: center;
  color: #0a0a0f; font-size: 14px; font-weight: 700;
  flex-shrink: 0;
}
.hh-info { flex: 1; min-width: 0; }
.hh-name-row { display: flex; align-items: center; gap: 8px; }
.hh-name { font-size: 16px; font-weight: 600; letter-spacing: -0.2px; }

.random-btn {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 8px 14px; border-radius: 10px;
  background: var(--surface); border: 1px solid var(--border);
  color: var(--text-dim); font-size: 13px; font-weight: 500; cursor: pointer;
  transition: border-color 0.15s, color 0.15s;
}
.random-btn:hover { border-color: var(--border-hi); color: var(--text); }

.new-btn {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 8px 14px; border-radius: 10px;
  background: var(--accent); color: var(--accent-ink);
  font-size: 13px; font-weight: 600; cursor: pointer;
  transition: opacity 0.15s;
  box-shadow: 0 8px 24px -8px rgba(199,155,255,0.5);
}
.new-btn:hover { opacity: 0.88; }

/* Selection bar */
.selection-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 24px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}
.sel-close {
  width: 30px; height: 30px; border-radius: 8px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  color: var(--text-dim); cursor: pointer;
  transition: background 0.15s, color 0.15s;
}
.sel-close:hover { background: var(--surface-hi); color: var(--text); }
.sel-count {
  font-size: 14px; font-weight: 600; color: var(--text);
}
.sel-spacer { flex: 1; }
.sel-btn {
  padding: 6px 14px; border-radius: 8px;
  background: var(--surface-hi); border: 1px solid var(--border);
  color: var(--text-dim); font-size: 13px; font-weight: 500; cursor: pointer;
  transition: color 0.15s, border-color 0.15s;
}
.sel-btn:hover { color: var(--text); border-color: var(--border-hi); }
.sel-delete {
  display: inline-flex; align-items: center; gap: 7px;
  padding: 6px 16px; border-radius: 8px;
  background: var(--danger-bg); border: 1px solid rgba(255,122,122,0.3);
  color: var(--danger); font-size: 13px; font-weight: 600; cursor: pointer;
  transition: opacity 0.15s;
}
.sel-delete:disabled { opacity: 0.4; cursor: default; }
.sel-delete:not(:disabled):hover { opacity: 0.8; }

/* Bar slide-in transition */
.sel-bar-enter-active, .sel-bar-leave-active { transition: all 0.2s ease; }
.sel-bar-enter-from, .sel-bar-leave-to { opacity: 0; transform: translateY(-8px); }

.content { padding: 28px 32px; max-width: 1080px; width: 100%; margin: 0 auto; display: flex; flex-direction: column; gap: 24px; box-sizing: border-box; }
.mono { font-family: var(--font-mono); font-size: 10px; font-weight: 500; letter-spacing: 0.5px; text-transform: uppercase; color: var(--text-mute); }

.title-row { display: flex; align-items: flex-end; justify-content: space-between; }
.page-title { font-size: 32px; font-weight: 600; letter-spacing: -0.8px; line-height: 1.1; margin: 6px 0 0; }
.page-sub { font-size: 13px; color: var(--text-dim); margin: 6px 0 0; max-width: 480px; }

.search-bar {
  display: flex; align-items: center; gap: 10px;
  padding: 0 14px; border-radius: 12px;
  background: var(--surface); border: 1px solid var(--border);
  transition: border-color 0.15s;
}
.search-bar:focus-within { border-color: var(--border-hi); }
.search-icon { color: var(--text-mute); flex-shrink: 0; }
.search-input {
  flex: 1; background: none; border: none; outline: none;
  color: var(--text); font-size: 14px; padding: 11px 0;
  font-family: inherit;
}
.search-input::placeholder { color: var(--text-mute); }
.search-input::-webkit-search-cancel-button { display: none; }
.search-clear {
  display: flex; align-items: center; justify-content: center;
  width: 22px; height: 22px; border-radius: 6px; flex-shrink: 0;
  color: var(--text-mute); cursor: pointer;
  transition: background 0.15s, color 0.15s;
}
.search-clear:hover { background: var(--surface-hi); color: var(--text); }

.filter-bar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.filter-group { display: flex; align-items: center; gap: 6px; }
.tag-group { gap: 6px; }
.filter-icon { color: var(--text-mute); }
.divider { width: 1px; height: 20px; background: var(--border); }
.spacer { flex: 1; }
.sort-toggle { display: flex; align-items: center; gap: 8px; }
.view-toggle { display: flex; align-items: center; gap: 8px; }
.view-btns { display: flex; gap: 2px; padding: 3px; background: var(--surface); border: 1px solid var(--border); border-radius: 8px; }
.view-btn { padding: 4px; border-radius: 5px; color: var(--text-mute); cursor: pointer; transition: all 0.15s; }
.view-btn.active { background: var(--surface-hi); color: var(--accent); }

.recipe-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
.recipe-list { display: flex; flex-direction: column; gap: 10px; }

.empty-state { display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 80px 20px; gap: 12px; text-align: center; }
.empty-icon { width: 56px; height: 56px; border-radius: 16px; background: var(--surface); border: 1px solid var(--border); display: flex; align-items: center; justify-content: center; color: var(--text-dim); }
.empty-title { font-size: 16px; font-weight: 600; }
.empty-sub { font-size: 13px; color: var(--text-dim); max-width: 280px; }

@media (max-width: 960px) { .recipe-grid { grid-template-columns: repeat(2, 1fr); } }
@media (max-width: 768px) {
  .topbar, .content { padding-left: 20px; padding-right: 20px; }
  .recipe-grid { grid-template-columns: 1fr; }
  /* Let the header wrap rather than squeezing a long household name into a
     three-line column beside the action buttons. */
  .topbar { flex-wrap: wrap; row-gap: 10px; }
  .topbar-left { flex-basis: 100%; }
  .hh-name { overflow-wrap: anywhere; }
}
</style>
