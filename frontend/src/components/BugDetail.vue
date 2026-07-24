<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { useGraphStore } from '@/stores/graph'
import BugInfoPanel from './BugInfoPanel.vue'
import BugTimeline from './BugTimeline.vue'

const store = useGraphStore()
const emit = defineEmits<{ close: [] }>()

type Tab = 'resumen' | 'historia' | 'comentarios'
const tab = ref<Tab>('resumen')

function go(t: Tab) {
  tab.value = t
  if (t === 'comentarios' && store.selectedBug && !store.comments.length) {
    store.loadComments(store.selectedBug.bug_id)
  }
}

// Al cambiar de bug, volver a Resumen
watch(
  () => store.selectedBug?.bug_id,
  () => (tab.value = 'resumen'),
)
// Click en una palabra de la nube del bug → abre Comentarios filtrados
watch(
  () => store.commentFilterWord,
  (w) => {
    if (w) go('comentarios')
  },
)

const filtered = computed(() => {
  const w = store.commentFilterWord?.toLowerCase()
  const list = store.comments
  return w ? list.filter((c) => (c.text || '').toLowerCase().includes(w)) : list
})

function roleLabel(role?: string | null): string | null {
  if (!role || role === 'NONE') return null
  const m: Record<string, string> = {
    MEMBER: 'miembro',
    OWNER: 'owner',
    COLLABORATOR: 'colaborador',
    CONTRIBUTOR: 'contribuidor',
  }
  return m[role] ?? role.toLowerCase()
}
function fmtTime(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  return isNaN(d.getTime())
    ? ''
    : d.toLocaleDateString('es-ES', { day: '2-digit', month: 'short', year: 'numeric' })
}
</script>

<template>
  <section v-if="store.selectedBug" class="detail">
    <div class="d-tabs">
      <button class="d-tab" :class="{ on: tab === 'resumen' }" @click="go('resumen')">Resumen</button>
      <button class="d-tab" :class="{ on: tab === 'historia' }" @click="go('historia')">
        Historia
      </button>
      <button class="d-tab" :class="{ on: tab === 'comentarios' }" @click="go('comentarios')">
        Comentarios
        <span v-if="store.selectedBug.comment_count" class="cc">{{ store.selectedBug.comment_count }}</span>
      </button>
      <button class="d-close" title="Cerrar (Esc)" @click="emit('close')">✕</button>
    </div>

    <div class="d-body">
      <!-- Resumen: la ficha del bug -->
      <BugInfoPanel
        v-show="tab === 'resumen'"
        embedded
        :bug="store.selectedBug"
        :show-comments="tab === 'comentarios'"
        @close="emit('close')"
        @toggle-comments="go('comentarios')"
      />

      <!-- Historia: el issue tale (timeline / bug tossing) -->
      <div v-show="tab === 'historia'" class="pad">
        <BugTimeline />
      </div>

      <!-- Comentarios: hilo de discusión -->
      <div v-show="tab === 'comentarios'" class="pad">
        <div v-if="store.commentFilterWord" class="filter-row">
          filtrado por «{{ store.commentFilterWord }}»
          <button class="fclear" @click="store.commentFilterWord = null">✕</button>
        </div>
        <p v-if="store.commentsLoading" class="muted">Cargando comentarios…</p>
        <p v-else-if="!filtered.length" class="muted">Sin comentarios.</p>
        <div v-else class="clist">
          <div v-for="c in filtered" :key="c.id" class="comment">
            <div class="chead">
              <span class="cauthor">{{ c.creator || 'anónimo' }}</span>
              <span
                v-if="c.role && c.role !== 'NONE'"
                class="rbadge"
                :class="`r-${c.role.toLowerCase()}`"
                >{{ roleLabel(c.role) }}</span
              >
              <span v-if="c.reactions" class="react">♥ {{ c.reactions }}</span>
              <span class="ctime">{{ fmtTime(c.time) }}</span>
            </div>
            <p class="ctext">{{ c.text }}</p>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.detail {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
  background: var(--c-bg2);
  font-family: Inter, system-ui, sans-serif;
}
.d-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 8px 0;
  background: var(--c-panel);
  border-bottom: 1px solid var(--c-line);
  flex-shrink: 0;
}
.d-tab {
  font-size: 12px;
  font-weight: 600;
  padding: 6px 12px;
  border: 1px solid transparent;
  border-bottom: none;
  border-radius: 6px 6px 0 0;
  background: none;
  color: var(--c-mut);
  cursor: pointer;
}
.d-tab:hover {
  color: var(--c-tx2);
}
.d-tab.on {
  color: #c084fc;
  background: var(--c-bg2);
  border-color: var(--c-line);
}
.cc {
  font-size: 9px;
  background: var(--c-line);
  border: 1px solid var(--c-line2);
  border-radius: 999px;
  padding: 0 5px;
  margin-left: 4px;
  color: var(--c-mut);
}
.d-close {
  margin-left: auto;
  background: none;
  border: none;
  color: var(--c-mut);
  font-size: 13px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 6px;
}
.d-close:hover {
  background: #2a1820;
  color: #fca5a5;
}
.d-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
.pad {
  padding: 14px 16px;
}
.muted {
  font-size: 13px;
  color: var(--c-dim);
  font-style: italic;
  margin: 0;
}
.filter-row {
  font-size: 11px;
  color: #a5b4fc;
  margin-bottom: 8px;
}
.fclear {
  background: none;
  border: none;
  color: #a5b4fc;
  cursor: pointer;
}
.clist {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.comment {
  background: var(--c-bg);
  border: 1px solid var(--c-line);
  border-radius: 8px;
  padding: 9px 12px;
}
.chead {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-bottom: 4px;
}
.cauthor {
  font-size: 12px;
  color: #818cf8;
  font-weight: 600;
  word-break: break-all;
}
.rbadge {
  font-size: 8px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  padding: 1px 6px;
  border-radius: 999px;
}
.r-member,
.r-owner {
  color: #34d399;
  background: rgba(52, 211, 153, 0.12);
  border: 1px solid rgba(52, 211, 153, 0.3);
}
.r-collaborator {
  color: #fbbf24;
  background: rgba(251, 191, 36, 0.12);
  border: 1px solid rgba(251, 191, 36, 0.3);
}
.r-contributor {
  color: #60a5fa;
  background: rgba(96, 165, 250, 0.12);
  border: 1px solid rgba(96, 165, 250, 0.3);
}
.react {
  font-size: 10px;
  color: #fb7185;
}
.ctime {
  font-size: 11px;
  color: var(--c-dim);
  margin-left: auto;
}
.ctext {
  margin: 0;
  font-size: 13px;
  color: var(--c-tx2);
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
