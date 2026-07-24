<script setup lang="ts">
import { ref, watch } from 'vue'
import { useGraphStore } from '@/stores/graph'
import BugInfoPanel from './BugInfoPanel.vue'
import BugTimeline from './BugTimeline.vue'

const store = useGraphStore()
const emit = defineEmits<{ close: [] }>()

const commentsOpen = ref(false)

function toggleComments() {
  commentsOpen.value = !commentsOpen.value
  if (commentsOpen.value && store.selectedBug && !store.comments?.length) {
    store.loadComments(store.selectedBug.bug_id)
  }
}

function closeComments() {
  commentsOpen.value = false
  store.commentFilterWord = null
}

// Al cambiar de bug, replegar comentarios
watch(
  () => store.selectedBug?.bug_id,
  () => {
    commentsOpen.value = false
  },
)

// Click en una palabra de la nube del bug → filtra y abre el modal de comentarios
watch(
  () => store.commentFilterWord,
  (w) => {
    if (w) {
      commentsOpen.value = true
      if (store.selectedBug && !store.comments?.length) store.loadComments(store.selectedBug.bug_id)
    }
  },
)

function roleLabel(role: string): string {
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

const filteredComments = () => {
  const list = store.comments || []
  const w = store.commentFilterWord?.toLowerCase()
  return w ? list.filter((c) => (c.text || '').toLowerCase().includes(w)) : list
}
</script>

<template>
  <aside v-if="store.selectedBug" class="inspector">
    <div class="inspector-inner">
      <!-- Info del bug (único contenido del panel derecho) -->
      <BugInfoPanel
        embedded
        :bug="store.selectedBug"
        :show-comments="commentsOpen"
        @close="emit('close')"
        @toggle-comments="toggleComments"
      />

      <!-- Issue tale: narrativa del ciclo de vida (apertura → tossing → cierre) -->
      <BugTimeline />
    </div>

    <!-- Comentarios en modal centrado -->
    <Teleport to="body">
      <Transition name="modal">
        <div
          v-if="commentsOpen && store.selectedBug"
          class="modal-overlay"
          @click.self="closeComments"
        >
          <div class="modal">
            <header class="modal-head">
              <div class="modal-title">
                <svg
                  width="14"
                  height="14"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="#818cf8"
                  stroke-width="2.4"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                </svg>
                <h3>Comentarios · Bug #{{ store.selectedBug.bug_id }}</h3>
                <span v-if="store.commentFilterWord" class="filter-pill">
                  filtrado por «{{ store.commentFilterWord }}»
                  <button class="filter-clear" @click="store.commentFilterWord = null">✕</button>
                </span>
              </div>
              <button class="modal-close" @click="closeComments" title="Cerrar">✕</button>
            </header>

            <div class="modal-body">
              <p v-if="store.commentsLoading" class="muted">Cargando comentarios…</p>
              <p v-else-if="!filteredComments().length" class="muted">Sin comentarios.</p>
              <div v-else class="comment-list">
                <div v-for="c in filteredComments()" :key="c.id" class="comment">
                  <div class="comment-head">
                    <span class="comment-author">{{ c.creator || 'anónimo' }}</span>
                    <span
                      v-if="c.role && c.role !== 'NONE'"
                      class="role-badge"
                      :class="`role-${c.role.toLowerCase()}`"
                      >{{ roleLabel(c.role) }}</span
                    >
                    <span v-if="c.reactions" class="reactions" title="reacciones">♥ {{ c.reactions }}</span>
                    <span class="comment-time">{{ fmtTime(c.time) }}</span>
                  </div>
                  <p class="comment-text">{{ c.text }}</p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>
  </aside>
</template>

<style scoped>
/* Panel lateral derecho: solo la info del bug */
.inspector {
  height: 100%;
  background: var(--c-panel);
  border-left: 1px solid var(--c-line2);
  overflow-y: auto;
  flex-shrink: 0;
  font-family: Inter, system-ui, sans-serif;
}

.inspector-inner {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 18px 18px 28px;
}

/* ── Modal de comentarios ─────────────────────────────────────────────── */
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(1, 4, 9, 0.7);
  backdrop-filter: blur(2px);
  display: grid;
  place-items: center;
  z-index: 200;
  font-family: Inter, system-ui, sans-serif;
}

.modal {
  width: min(680px, 92vw);
  max-height: 78vh;
  background: var(--c-panel);
  border: 1px solid var(--c-line2);
  border-radius: 14px;
  box-shadow: 0 24px 70px rgba(0, 0, 0, 0.6);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--c-line);
  flex-shrink: 0;
}
.modal-title {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}
.modal-title h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--c-tx);
  white-space: nowrap;
}
.filter-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: #a5b4fc;
  background: rgba(99, 102, 241, 0.12);
  border: 1px solid rgba(99, 102, 241, 0.4);
  border-radius: 999px;
  padding: 2px 6px 2px 10px;
}
.filter-clear {
  background: none;
  border: none;
  color: #a5b4fc;
  cursor: pointer;
  font-size: 10px;
  line-height: 1;
  padding: 2px;
}
.filter-clear:hover {
  color: #fff;
}

.modal-close {
  background: none;
  border: none;
  color: var(--c-mut);
  font-size: 16px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 6px;
  line-height: 1;
  flex-shrink: 0;
  transition:
    background 0.15s,
    color 0.15s;
}
.modal-close:hover {
  background: var(--c-line);
  color: var(--c-tx);
}

.modal-body {
  padding: 16px 18px 20px;
  overflow-y: auto;
}

.comment-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.comment {
  background: var(--c-bg);
  border: 1px solid var(--c-line);
  border-radius: 10px;
  padding: 10px 14px;
}
.comment-head {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-bottom: 5px;
}
.comment-author {
  font-size: 12px;
  color: #818cf8;
  font-weight: 600;
  word-break: break-all;
}
.role-badge {
  font-size: 8px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  padding: 1px 6px;
  border-radius: 999px;
  flex-shrink: 0;
}
.role-member,
.role-owner {
  color: #34d399;
  background: rgba(52, 211, 153, 0.12);
  border: 1px solid rgba(52, 211, 153, 0.3);
}
.role-collaborator {
  color: #fbbf24;
  background: rgba(251, 191, 36, 0.12);
  border: 1px solid rgba(251, 191, 36, 0.3);
}
.role-contributor {
  color: #60a5fa;
  background: rgba(96, 165, 250, 0.12);
  border: 1px solid rgba(96, 165, 250, 0.3);
}
.reactions {
  font-size: 10px;
  color: #fb7185;
  flex-shrink: 0;
}
.comment-time {
  font-size: 11px;
  color: var(--c-dim);
  flex-shrink: 0;
  margin-left: auto;
}
.comment-text {
  margin: 0;
  font-size: 13px;
  color: var(--c-tx2);
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}
.muted {
  font-size: 13px;
  color: var(--c-dim);
  font-style: italic;
  margin: 0;
}

.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.2s ease;
}
.modal-enter-active .modal,
.modal-leave-active .modal {
  transition:
    transform 0.2s cubic-bezier(0.25, 0.8, 0.25, 1),
    opacity 0.2s ease;
}
.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}
.modal-enter-from .modal,
.modal-leave-to .modal {
  transform: translateY(12px) scale(0.98);
  opacity: 0;
}
</style>
