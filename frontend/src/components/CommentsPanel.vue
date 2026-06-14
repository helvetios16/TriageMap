<script setup lang="ts">
import { computed } from 'vue'
import type { BugComment } from '@/api'
import { useGraphStore } from '@/stores/graph'

const store = useGraphStore()

const props = defineProps<{
  comments: BugComment[]
  bugId: number
  loading: boolean
}>()
const emit = defineEmits<{ close: [] }>()

function formatDate(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return isNaN(d.getTime())
    ? iso
    : d.toLocaleDateString('es-ES', {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
}

function shortCreator(email: string | null | undefined): string {
  if (!email) return 'Anónimo'
  return email.split('@')[0] ?? email
}

function hasHoveredWord(
  text: string | null | undefined,
  hovered: { word: string; color: string } | null,
): boolean {
  if (!text || !hovered || !hovered.word) return false
  return text.toLowerCase().includes(hovered.word.toLowerCase())
}

function highlightText(
  text: string | null | undefined,
  hovered: { word: string; color: string } | null,
): string {
  if (!text) return ''
  if (!hovered || !hovered.word) {
    return escapeHtml(text)
  }

  const word = hovered.word
  const color = hovered.color

  const escapedWord = word.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&')
  const regex = new RegExp(`(${escapedWord})`, 'gi')
  return escapeHtml(text).replace(
    regex,
    `<span style="color: ${color}; font-weight: bold; text-shadow: 0 0 8px ${color}80; transition: all 0.2s;">$1</span>`,
  )
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;')
}

const filteredComments = computed(() => {
  if (!store.commentFilterWord) return props.comments
  const filter = store.commentFilterWord.toLowerCase()
  return props.comments.filter((c) => c.text && c.text.toLowerCase().includes(filter))
})
</script>

<template>
  <div class="card">
    <div class="card-header">
      <div class="title">
        <svg
          width="12"
          height="12"
          viewBox="0 0 24 24"
          fill="none"
          stroke="#6366f1"
          stroke-width="2.5"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
        </svg>
        <span>Comentarios</span>
        <span v-if="!loading" class="count-badge">{{ filteredComments.length }}</span>
        <span v-else class="spinner" />
      </div>
      <button class="close-btn" @click="emit('close')" title="Cerrar">✕</button>
    </div>

    <div class="divider" />

    <!-- Filter bar -->
    <div v-if="store.commentFilterWord" class="filter-bar">
      <span class="filter-label">Filtro:</span>
      <span class="filter-badge">
        {{ store.commentFilterWord }}
        <button class="clear-filter" @click="store.commentFilterWord = null" title="Limpiar filtro">
          ✕
        </button>
      </span>
    </div>

    <div v-if="loading" class="empty">Cargando comentarios…</div>
    <div v-else-if="!filteredComments.length" class="empty">
      {{
        store.commentFilterWord
          ? 'No hay comentarios con esta palabra'
          : 'Sin comentarios disponibles'
      }}
    </div>

    <div v-else class="comment-list">
      <div
        v-for="c in filteredComments"
        :key="c.id"
        class="comment"
        :class="{ 'comment-highlighted': hasHoveredWord(c.text, store.hoveredWord) }"
        :style="
          hasHoveredWord(c.text, store.hoveredWord)
            ? {
                borderLeftColor: store.hoveredWord?.color,
                background: store.hoveredWord?.color
                  ?.replace('hsl', 'hsla')
                  .replace(')', ', 0.07)'),
                boxShadow: `inset 4px 0 12px -4px ${store.hoveredWord?.color?.replace('hsl', 'hsla').replace(')', ', 0.15)')}`,
              }
            : {}
        "
      >
        <div class="comment-header">
          <span class="author">{{ shortCreator(c.creator) }}</span>
          <span class="date">{{ formatDate(c.time) }}</span>
        </div>
        <p class="comment-text" v-html="highlightText(c.text, store.hoveredWord)"></p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.card {
  position: fixed;
  top: 64px;
  right: 372px;
  width: 360px;
  max-height: calc(100vh - 120px);
  background: #161b22;
  border: 1px solid #30363d;
  border-radius: 12px;
  box-shadow: 0 8px 40px rgba(0, 0, 0, 0.55);
  display: flex;
  flex-direction: column;
  gap: 0;
  z-index: 50;
  font-family: Inter, system-ui, sans-serif;
  overflow: hidden;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px;
  flex-shrink: 0;
}

.title {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 11px;
  font-weight: 600;
  color: #e2e8f0;
  text-transform: uppercase;
  letter-spacing: 0.4px;
}

.count-badge {
  background: #21262d;
  border: 1px solid #30363d;
  color: #8b949e;
  font-size: 10px;
  font-weight: 700;
  border-radius: 999px;
  padding: 1px 7px;
}

.spinner {
  display: inline-block;
  width: 11px;
  height: 11px;
  border: 2px solid #6366f1;
  border-top-color: transparent;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.close-btn {
  background: none;
  border: none;
  color: #8b949e;
  font-size: 14px;
  cursor: pointer;
  padding: 3px 7px;
  border-radius: 4px;
  transition:
    background 0.15s,
    color 0.15s;
  line-height: 1;
}
.close-btn:hover {
  background: #21262d;
  color: #e2e8f0;
}

.divider {
  height: 1px;
  background: #21262d;
  flex-shrink: 0;
}

.filter-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  background: #0d1117;
  border-bottom: 1px solid #21262d;
  flex-shrink: 0;
  animation: slideDown 0.2s cubic-bezier(0.25, 0.8, 0.25, 1);
}

@keyframes slideDown {
  from {
    transform: translateY(-8px);
    opacity: 0;
  }
  to {
    transform: translateY(0);
    opacity: 1;
  }
}

.filter-label {
  font-size: 11px;
  color: #8b949e;
}

.filter-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: rgba(99, 102, 241, 0.12);
  border: 1px solid rgba(99, 102, 241, 0.25);
  color: #818cf8;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
}

.clear-filter {
  background: none;
  border: none;
  color: #818cf8;
  cursor: pointer;
  padding: 0 2px;
  font-size: 11px;
  font-weight: bold;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  width: 14px;
  height: 14px;
  transition:
    background 0.15s,
    color 0.15s;
}

.clear-filter:hover {
  background: rgba(99, 102, 241, 0.2);
  color: #e0e7ff;
}

.empty {
  padding: 20px 16px;
  font-size: 12px;
  color: #4a5568;
  font-style: italic;
}

.comment-list {
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  padding: 8px 0;
}

.comment {
  padding: 10px 16px;
  border-bottom: 1px solid #21262d;
  border-left: 3px solid transparent;
  display: flex;
  flex-direction: column;
  gap: 5px;
  transition: all 0.25s cubic-bezier(0.25, 0.8, 0.25, 1);
}
.comment:last-child {
  border-bottom: none;
}

.comment-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.author {
  font-size: 11px;
  font-weight: 600;
  color: #6366f1;
}

.date {
  font-size: 10px;
  color: #4a5568;
  white-space: nowrap;
}

.comment-text {
  font-size: 12px;
  color: #c9d1d9;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
  margin: 0;
}
</style>
